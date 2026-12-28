"""One queue in front of the deployment's own model server.

The customer site's server (the model server) answers one request at a time (`--parallel 1`,
`the model server's watchdog`), and every worker step, the
worker's lanes and a person's question in "Hỏi DW" all reach it from two
processes (API and worker) with nothing deciding the order: a person waited
behind whatever the lanes had sent first. This module decides who goes next:

- **Priority**: a person waiting on a screen (`INTERACTIVE`) before mail being
  read (`INTAKE`) before work nobody waits on (`BACKGROUND`). A process sets
  its default; a worker lane sets its own for the calls it makes
  (`model_priority`).
- **The same prompt next**: the server keeps what it read last and reads only
  what is new (the model server's docs, "After the first message, the model server keeps the
  conversation and reads only what is new"). A prompt's system part is fixed
  per prompt version (`PromptRegistry`), so among the waiters of the top
  priority, one whose system part is the one the server just read goes first,
  unless the oldest waiter of that priority has waited `AFFINITY_LIMIT_MS`.
  That is the prompt cache: the order of calls is what lets the server reuse
  its KV cache.

What holds the queue across processes is an adapter
(`dw_agent_runtime.adapters.model_slots`); this module only chooses.
"""

from __future__ import annotations

import enum
from collections.abc import Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Final, Protocol


class ModelPriority(enum.IntEnum):
    """Lower goes first."""

    INTERACTIVE = 0
    INTAKE = 1
    BACKGROUND = 2


# The priority of the calls the current task makes; None: the process's own.
model_priority: ContextVar[ModelPriority | None] = ContextVar("model_priority", default=None)

# How long the oldest waiter of a priority may be passed over for one whose
# prompt the server holds already.
AFFINITY_LIMIT_MS: Final = 20_000


@dataclass(frozen=True, slots=True)
class Waiter:
    token: str
    priority: ModelPriority
    # A digest of the request's system part: equal digests share a prefix.
    prefix: str
    since_ms: int


def next_holder(waiters: Sequence[Waiter], last_prefix: str | None, now_ms: int) -> Waiter | None:
    """Who is handed the next free slot: the top priority's waiters, the one
    whose prefix the server read last first (the oldest such), unless the
    oldest of that priority has waited past `AFFINITY_LIMIT_MS`; else the
    oldest. None with no waiter."""
    if not waiters:
        return None
    top = min(w.priority for w in waiters)
    same = sorted((w for w in waiters if w.priority == top), key=lambda w: (w.since_ms, w.token))
    oldest = same[0]
    if now_ms - oldest.since_ms >= AFFINITY_LIMIT_MS:
        return oldest
    return next((w for w in same if w.prefix == last_prefix), oldest)


class ModelSlotLease(Protocol):
    async def release(self) -> None: ...


class ModelSlotsPort(Protocol):
    """The slots of one model server, shared by every process calling it."""

    async def acquire(
        self, *, priority: ModelPriority, prefix: str, max_wait_seconds: float
    ) -> ModelSlotLease:
        """A slot, once it is this caller's turn (`next_holder`). Raises
        `SlotWaitTimeoutError` after ``max_wait_seconds``."""
        ...


class SlotWaitTimeoutError(Exception):
    """No slot within the wait a caller allows."""
