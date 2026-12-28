"""What the provider reported for the calls one step made, for whoever keeps
that step's record (Khoa, 2026-12-11: «Hoạt động» shows each model call's
input, output and reasoning tokens, the model that answered, and so on).

The gateway hands every call's usage to its `UsageRecorderPort`. A door that
keeps its own record of a step (a second worker: a context's step runner)
opens a collection around the step, and `UsageTap`, one of the gateway's
recorders, adds each call made inside it: one per provider answer, a retry
or a fallback route included. Outside a collection it does nothing, so the
API and the worker wire it once and every other caller is unaffected.

Common code: any context's door may collect, and nothing here knows one.
Numbers and code-made names only (provider, model): never the provider's
text.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from dw_agent_runtime.contracts import RunContext
from dw_agent_runtime.model.gateway import ModelUsage
from dw_agent_runtime.ports import ModelRequest

_collected: ContextVar[list[ModelUsage] | None] = ContextVar("model_usage_tap", default=None)


@contextmanager
def collecting() -> Iterator[list[ModelUsage]]:
    """One step's collection; each call's usage the gateway records inside
    it, in order. A collection opened inside another is its own."""
    usages: list[ModelUsage] = []
    token = _collected.set(usages)
    try:
        yield usages
    finally:
        _collected.reset(token)


class UsageTap:
    """Implements `UsageRecorderPort`: each call's usage into the open
    collection; nothing outside one."""

    async def record(
        self, run_context: RunContext, request: ModelRequest, usage: ModelUsage
    ) -> None:
        usages = _collected.get()
        if usages is not None:
            usages.append(usage)
