"""`ValueScorerPort` over a decision model's System One endpoint (llama.cpp's
``POST /v1/systemone``; Nemotron 3.5 Decision).

The request is a ``state`` and named ``questions``; a yes/no question
(``noul``) is answered with the probability of yes. The state is the passage
of the reading model's inputs a value stands in (`model.decision.passages`):
the same untrusted text the reading model saw, no instruction of ours inside
it, and short, since the model reads it once per question. The questions of
one passage go together, in chunks.

A request that fails is asked once more, and after that nothing further is
asked: the values answered so far keep their scores and the others have none,
never an exception. A value without a confidence goes to a person, which is
what a reading did before.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from time import perf_counter

import httpx

from dw_agent_runtime.model.decision import (
    asked,
    leaf_values,
    neighbours_of,
    passage_of,
    passages,
    question,
)

_LOG = logging.getLogger("dw_agent_runtime.model")


@dataclass(frozen=True)
class SystemOneValueScorer:
    """Implements `ValueScorerPort` over HTTP."""

    base_url: str
    api_key: str
    # Which decision model, where the server serves several (LM Studio); a
    # llama.cpp server with one loaded ignores it.
    model: str
    # A state of 12k tokens read on the customer site's CPU takes well over a minute
    # (every limit to 16k); past this the reading has no
    # score and waits for a person.
    timeout_seconds: float = 300.0
    # Questions per request. The server answers them one after another, about
    # a second each (the staging server, 2026-12-23): 32 of a PO sheet ran past its
    # proxy's wait and came back 504.
    chunk: int = 8
    transport: httpx.AsyncBaseTransport | None = None

    async def score(
        self, task: str, inputs: Mapping[str, str], answer: Mapping[str, object]
    ) -> Mapping[str, float] | None:
        values = leaf_values(answer)
        texts = passages(inputs)
        by_passage: dict[int, list[str]] = {}
        for path, value in values.items():
            where = passage_of(value, texts) if asked(value) else None
            if where is not None:
                by_passage.setdefault(where, []).append(path)
        if not by_passage:
            return None
        scores: dict[str, float] = {}
        started = perf_counter()
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                for where, paths in by_passage.items():
                    for start in range(0, len(paths), self.chunk):
                        part = paths[start : start + self.chunk]
                        ask = (client, task, texts[where], part, values)
                        answered = await self._ask(*ask) or await self._ask(*ask)
                        if answered is None:
                            return scores or None
                        scores.update(answered)
        except httpx.HTTPError as exc:
            # The kind only: a message can quote the request.
            _LOG.warning("decision model unavailable for %s: %s", task, type(exc).__name__)
            return scores or None
        _LOG.info(
            "decision model scored %s: %d of %d values in %d passages, %.1f s",
            task,
            len(scores),
            len(values),
            len(by_passage),
            perf_counter() - started,
        )
        return scores

    async def _ask(
        self,
        client: httpx.AsyncClient,
        task: str,
        state: str,
        paths: list[str],
        values: Mapping[str, object],
    ) -> dict[str, float] | None:
        names = {f"v{index}": path for index, path in enumerate(paths)}
        response = await client.post(
            f"{self.base_url.rstrip('/')}/systemone",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": self.model,
                "state": state,
                "questions": {
                    name: {
                        "type": "noul",
                        "instructions": question(
                            task, path, values[path], neighbours_of(path, values)
                        ),
                    }
                    for name, path in names.items()
                },
            },
        )
        if response.status_code != 200:
            _LOG.warning("decision model answered %d for %s", response.status_code, task)
            return None
        try:
            answers = response.json()["answers"]
            scores = {path: float(answers[name]["noul"]) for name, path in names.items()}
        except (ValueError, KeyError, TypeError):
            _LOG.warning("decision model answer for %s is not one per question", task)
            return None
        if any(not 0.0 <= score <= 1.0 for score in scores.values()):
            _LOG.warning("decision model answer for %s is not a probability", task)
            return None
        return scores
