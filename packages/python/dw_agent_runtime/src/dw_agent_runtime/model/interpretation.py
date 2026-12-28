"""The one-call door to a model a context reads and writes through.

A model may turn a sender's words into a typed reading, or code's facts into prose;
code verifies what it returns, resolves every identifier and decides.

`InterpretationPort` is the narrowest thing a context asks of a model:
"interpret these inputs into this schema", under a versioned prompt,
attributed to the run that asked (`RunContext`: tenant, worker, release), with
no tool offered.
The composition root satisfies it with the platform's gateway
(`dw_agent_runtime.adapters.model_interpretation`). A model that is down, too
slow or answers outside the schema is `ModelUnavailableError`, which a step
turns into "not understood" for a person. A budget or quota refusal is not that
error: it stops the run, and is reported as a stop.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from pydantic import BaseModel

from dw_agent_runtime.contracts import RunContext
from dw_agent_runtime.model.images import ModelImage
from dw_agent_runtime.model.scoring import Scored
from dw_kernel.errors import InfrastructureError


@dataclass(frozen=True, slots=True)
class PromptRef:
    """A versioned prompt in ``configs/prompts``, pinned by the release manifest."""

    prompt_id: str
    version: str

    def __str__(self) -> str:
        return f"{self.prompt_id}@{self.version}"


def estimated_tokens(text: str) -> int:
    """An upper estimate of the tokens ``text`` costs a local model: a wide
    character (CJK, kana) or any other non-ASCII letter as one token, ASCII
    as one per three characters. Generous on purpose: a step that sends less
    than it could costs one more call; one that sends more than fits is
    refused by the server."""
    wide = sum(1 for char in text if not char.isascii())
    return wide + (len(text) - wide + 2) // 3


def cut_to_tokens(text: str, room: int) -> str:
    """``text`` whole when `estimated_tokens` says it fits in ``room``, else
    its first whole lines that do (empty when not even the first does): for a
    step that needs only a message's first lines, such as its kind, and sends
    the rest nowhere rather than have the server refuse it.

    Never inside a line: a cut there makes the end of the cut look like the
    end of a word, so "1500" would read as "15". What a step verifies a value
    against is the text it was given whole, never this cut; a step whose
    values matter refuses a text that does not fit instead."""
    if estimated_tokens(text) <= room:
        return text
    kept: list[str] = []
    used = 0
    for line in text.splitlines(keepends=True):
        # A sum of per-line estimates is never below the estimate of the
        # joined lines: the cut fits whatever the rounding.
        used += estimated_tokens(line)
        if used > room:
            break
        kept.append(line)
    return "".join(kept)


class ModelUnavailableError(Exception):
    """No usable answer: the model is down or timed out, its output did not
    validate against the schema, or no model is configured for the profile.
    The step degrades to a person; it never guesses.

    ``transient``: the server did not answer in time or was busy (the gateway
    raised `InfrastructureError`, its queue's wait included), which asking
    again later can cure; an answer that did not validate is not.
    ``invalid``: the model answered and the answer did not validate, which
    a step may ask once more for; no model, or a refusal of code's, is
    neither."""

    def __init__(self, reason: str = "", *, transient: bool = False, invalid: bool = False) -> None:
        super().__init__(reason)
        self.transient = transient
        self.invalid = invalid


class ModelBusyError(InfrastructureError):
    """The model server did not answer in time: a job that reads a mail is
    retried later, by its queue, instead of the mail being left to a person
    as unreadable (38 mails reprocessed at once on a server
    serving one request at a time all came back "Không đọc được file")."""


def retry_when_busy(error: ModelUnavailableError) -> None:
    """Raise `ModelBusyError` where ``error`` is transient: a step that
    decides a mail's fate calls this before it settles on "unavailable", so
    a busy server is waited for, never taken as an unreadable file."""
    if error.transient:
        raise ModelBusyError(
            "model server busy or slow", details={"reason_code": "model_busy"}
        ) from error


class InterpretationPort(Protocol):
    """Interpret ``inputs`` into ``schema`` under ``prompt``, for ``run``.

    ``inputs`` are untrusted: the prompt registry contains each one in an
    escaped block. The answer is validated into ``schema`` before it is
    returned. Raises `ModelUnavailableError` when there is no usable answer;
    a budget or quota refusal propagates as itself.
    """

    @property
    def model_profile(self) -> str:
        """The profile every call runs on: what a reading is stamped with."""
        ...

    @property
    def route(self) -> str:
        """The profile's route every call runs on."""
        ...

    @property
    def max_input_tokens(self) -> int:
        """The most input one call on the route is sent, as the route declares
        it (`ModelRoute.max_input_tokens`). A step cuts or splits what it sends
        under this: an input the server refuses as too long is not retried
        into success, it only costs the retries."""
        ...

    async def interpret[OutputT: BaseModel](
        self,
        prompt: PromptRef,
        inputs: Mapping[str, str],
        schema: type[OutputT],
        *,
        run: RunContext,
        max_output_tokens: int,
    ) -> OutputT: ...


class ImageInterpretationPort(Protocol):
    """`InterpretationPort.interpret` with ``images`` sent beside the prompt
    (a scanned page). The images are untrusted
    input like ``inputs``; the prompt says that what they show is data. Raises
    `ModelUnavailableError` when there is no usable answer, a profile that
    declares no route able to see an image included (`ModelProfile.vision`):
    no text-only model is asked about a page it was never shown."""

    @property
    def model_profile(self) -> str:
        """The profile every call runs on: what a reading is stamped with."""
        ...

    async def interpret_image[OutputT: BaseModel](
        self,
        prompt: PromptRef,
        inputs: Mapping[str, str],
        images: Sequence[ModelImage],
        schema: type[OutputT],
        *,
        run: RunContext,
        max_output_tokens: int,
    ) -> OutputT: ...


@runtime_checkable
class ScoredInterpretationPort(Protocol):
    """`InterpretationPort.interpret`, with how sure the model was of each
    value it wrote (`dw_agent_runtime.model.scoring`): from the call's token
    probabilities where the route's server returns them, None otherwise.
    A step that may apply its result by itself asks this;
    no confidence means nothing applies itself."""

    async def interpret_scored[OutputT: BaseModel](
        self,
        prompt: PromptRef,
        inputs: Mapping[str, str],
        schema: type[OutputT],
        *,
        run: RunContext,
        max_output_tokens: int,
    ) -> Scored[OutputT]: ...


@runtime_checkable
class StreamingInterpretationPort(Protocol):
    """`InterpretationPort`'s answer as the model writes it: the text of one
    string ``field`` of ``schema``, in pieces. Ends once the whole answer has
    validated, or raises `ModelUnavailableError`, so what was shown is only
    final when the stream ended without one. Unchecked: a caller releases it
    through `dw_agent_runtime.model.streaming.released`.
    """

    def stream_field(
        self,
        prompt: PromptRef,
        inputs: Mapping[str, str],
        schema: type[BaseModel],
        field: str,
        *,
        run: RunContext,
        max_output_tokens: int,
    ) -> AsyncGenerator[str, None]: ...
