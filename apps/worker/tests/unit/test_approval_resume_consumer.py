"""The `approval_resume` lane: which decided runs it takes up, and what it does
with one it cannot. The taking up itself, on PostgreSQL and against the API at
the same moment, is `dw_agent_runtime`'s `test_stranded_runs.py`."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

import pytest

from dw_agent_runtime.approval_flow import DecidedRun
from dw_worker.consumers.approval_resume import (
    APPROVAL_RESUME_LANE,
    BATCH,
    PUT_OFF_SECONDS,
    build_approval_resume_consumer,
)
from dw_worker.consumers.scope_failures import ScopesFailedError

pytestmark = pytest.mark.unit


def _run(n: int, graph: str = "1.0.0") -> DecidedRun:
    return DecidedRun(
        run_id=uuid.UUID(int=n),
        tenant_id=uuid.UUID(int=100 + n),
        workspace_id=uuid.UUID(int=200 + n),
        worker_id="dwa",
        worker_version="1.0.0",
        graph_version=graph,
    )


@dataclass
class Runs:
    waiting: list[DecidedRun]
    asked: list[int] = field(default_factory=list)
    put_off: list[tuple[DecidedRun, float]] = field(default_factory=list)

    async def due(self, limit: int) -> Sequence[DecidedRun]:
        self.asked.append(limit)
        return self.waiting[:limit]

    async def postpone(self, run: DecidedRun, seconds: float) -> None:
        self.put_off.append((run, seconds))


@dataclass
class Flow:
    refuses: frozenset[uuid.UUID] = frozenset()
    resumed: list[tuple[DecidedRun, str]] = field(default_factory=list)

    async def resume_decided(self, run: DecidedRun, *, lane: str) -> bool:
        if run.run_id in self.refuses:
            raise RuntimeError("no database")
        self.resumed.append((run, lane))
        return True

    def hosts(self, *, worker_id: str, worker_version: str, graph_version: str) -> bool:
        return graph_version == "1.0.0"


async def test_each_due_run_is_resumed_in_the_lanes_name() -> None:
    runs, flow = Runs([_run(1), _run(2)]), Flow()
    await build_approval_resume_consumer(runs, flow, flow)()
    assert flow.resumed == [(_run(1), APPROVAL_RESUME_LANE), (_run(2), APPROVAL_RESUME_LANE)]
    assert runs.asked == [BATCH] and runs.put_off == []


async def test_a_run_whose_graph_is_retired_is_put_off_and_never_resumed() -> None:
    runs, flow = Runs([_run(1, graph="0.9.0"), _run(2)]), Flow()
    await build_approval_resume_consumer(runs, flow, flow)()
    assert [run for run, _ in flow.resumed] == [_run(2)]
    assert runs.put_off == [(_run(1, graph="0.9.0"), PUT_OFF_SECONDS)]


async def test_one_that_fails_is_put_off_the_rest_still_run_and_the_tick_is_not_clean() -> None:
    runs, flow = Runs([_run(1), _run(2)]), Flow(refuses=frozenset({_run(1).run_id}))
    with pytest.raises(ScopesFailedError):
        await build_approval_resume_consumer(runs, flow, flow)()
    assert [run for run, _ in flow.resumed] == [_run(2)]
    assert runs.put_off == [(_run(1), PUT_OFF_SECONDS)]
