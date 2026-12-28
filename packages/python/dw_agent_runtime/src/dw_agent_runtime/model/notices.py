"""The model steps asked during one request, and how each answered, for the
person who made it (Khoa, 2026-12-10: a model error pops up on the screen;
2026-12-11: so does a model that answered).

A model step with a rule-based fallback never stops the flow when the model
is down; until then that fallback was silent, and a person read a
rules-reading as if the model had made it. A step's door records each call
it sent to the model here, `ok` or the error's class (a second worker:
a context's step runner); a step the door did not send (not
yet measured, or turned off) is the rules by design and is not recorded. The
API's `ModelNoticeMiddleware` opens one collection per request and answers
with what it holds, in a header the web turns into a notice. A process that
opens no collection (the worker's lanes, which have no person waiting)
records nothing. Common code: any context's door may record, and nothing
here knows one.

Only the step id and the result (`ok` or the error's class name) are kept:
both are code-made ASCII, never the provider's text, which may echo what the
model was sent.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Final

# The result of a call the model answered and its door accepted.
OK: Final = "ok"


@dataclass(frozen=True, slots=True)
class ModelNotice:
    step: str
    # `OK`, or the class of the error the step fell back to its rules on.
    result: str

    @property
    def ok(self) -> bool:
        return self.result == OK


_collected: ContextVar[list[ModelNotice] | None] = ContextVar("model_notices", default=None)


@contextmanager
def collecting() -> Iterator[list[ModelNotice]]:
    """One request's collection; what `record` adds inside it, in order."""
    notices: list[ModelNotice] = []
    token = _collected.set(notices)
    try:
        yield notices
    finally:
        _collected.reset(token)


def record(step: str, result: str | None) -> None:
    """A step sent to the model: `OK`, or the error it fell back on (None
    reads as `unknown`, never as `OK`); nothing outside a collection."""
    notices = _collected.get()
    if notices is None:
        return
    notice = ModelNotice(step=step, result=result or "unknown")
    if notice not in notices:
        notices.append(notice)
