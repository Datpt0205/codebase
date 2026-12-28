"""Integration: what a process that died leaves behind is taken up again.

Two shapes, on PostgreSQL, because both guards are SQL:

- a decision recorded whose run never resumed, or whose resume died half way:
  `SqlDecidedRuns` finds it, `resume_decided` finishes it, once, whoever else
  is resuming it at that moment;
- a run left `running` by a process that is gone: `SqlAbandonedRuns` settles
  it, and never one that is alive or waiting for a person.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest
import sqlalchemy as sa
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from runtime_harness import TENANT_A, TENANT_B, WORKSPACE_A, WORKSPACE_B, RuntimeUrls
from runtime_harness import make_run_context as run_context
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from dw_agent_runtime.adapters.checkpoint import SqlAlchemyCheckpointSaver
from dw_agent_runtime.adapters.langgraph_runner import LangGraphWorkflowRunner
from dw_agent_runtime.adapters.run_store import RunRecord, RunStatus, SqlWorkerRunStore
from dw_agent_runtime.adapters.stranded_runs import SqlAbandonedRuns, SqlDecidedRuns
from dw_agent_runtime.approval_flow import ApproveAndResumeService, DecidedRun
from dw_agent_runtime.autonomy import AutonomyApprovalPolicy
from dw_agent_runtime.contracts import RunContext
from dw_agent_runtime.model.budget import RunBudgetLedger
from dw_agent_runtime.model.run_policy import RESUME_MAX_ATTEMPTS
from dw_agent_runtime.ports import RunNotWaitingError, WorkflowRunnerPort
from dw_agent_runtime.registry import GraphRegistry, WorkerRegistry
from dw_agent_runtime.testing.demo_graph import DEMO_WORKER_YAML, DemoState
from dw_kernel.errors import NotFoundError
from dw_kernel.ports import SystemClock, Uuid4Generator
from dw_platform.adapters.persistence.uow import SqlPlatformUnitOfWorkFactory
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.domain.audit import system_actor

pytestmark = pytest.mark.integration

LANE = "approval_resume"
REASONS = {"price:1": "khách quen"}


class _UnmeteredPlan:
    def runs_per_day(self, plan_id: str) -> int | None:
        return None

    def spend_usd_per_day(self, plan_id: str) -> Decimal | None:
        return None


class Effects:
    """What the graph did, across every process of a test: the side effect a
    decision must have exactly once."""

    def __init__(self) -> None:
        self.applied: list[dict[str, Any]] = []
        # Awaited after the decision reached the node, before it is applied.
        self.before: Callable[[], Any] | None = None

    def graph(self, pauses: int = 1) -> StateGraph:  # type: ignore[type-arg]
        def review(n: int) -> Any:
            async def node(state: DemoState) -> DemoState:
                answer = interrupt(
                    {"approval_type": "demo.dispatch", "reason": f"lần {n}", "makers": []}
                )
                if self.before is not None:
                    await self.before()
                self.applied.append({"pause": n, **answer})
                return {"approved": bool(answer["approved"])}

            return node

        graph: StateGraph = StateGraph(DemoState)  # type: ignore[type-arg]
        names = [f"review_{n}" for n in range(1, pauses + 1)]
        for n, name in enumerate(names, 1):
            graph.add_node(name, review(n))
        for source, target in zip([START, *names], [*names, END], strict=True):
            graph.add_edge(source, target)
        return graph


class NeverResumes:
    """The runner of a process that dies between the commit and the resume."""

    def __init__(self, real: LangGraphWorkflowRunner) -> None:
        self.real = real
        self.payloads: list[dict[str, Any]] = []
        self.contexts: list[RunContext] = []

    def hosts(self, **named: str) -> bool:
        return self.real.hosts(**named)

    async def resume(
        self, *, run_context: RunContext, run_id: uuid.UUID, resume_payload: dict[str, Any]
    ) -> None:
        self.payloads.append(resume_payload)
        self.contexts.append(run_context)


class Process:
    """One process: its own engine, runner and approval flow."""

    def __init__(self, urls: RuntimeUrls, config: Path, graph: Callable[[], Any]) -> None:
        self.engine = create_async_engine(urls.app, poolclass=NullPool)
        self.sessions = async_sessionmaker(self.engine, class_=AsyncSession, expire_on_commit=False)
        graphs = GraphRegistry()
        graphs.register("demo_approval", "1.0.0", graph)
        workers = WorkerRegistry(graph_registry=graphs)
        workers.load_file(config)
        self.uow_factory = SqlPlatformUnitOfWorkFactory(self.sessions)
        self.store = SqlWorkerRunStore(self.sessions, stale_run_after_seconds=900)
        self.runner = LangGraphWorkflowRunner(
            worker_registry=workers,
            graph_registry=graphs,
            checkpoint_saver=SqlAlchemyCheckpointSaver(self.sessions),
            run_store=self.store,
            uow_factory=self.uow_factory,
            clock=SystemClock(),
            id_generator=Uuid4Generator(),
            allowance=_UnmeteredPlan(),
            budget=RunBudgetLedger(),
            approval_policy=AutonomyApprovalPolicy(),
        )
        self.flow = self.flow_over(self.runner)
        self.due = SqlDecidedRuns(self.sessions, grace_seconds=0)
        self.abandoned = SqlAbandonedRuns(
            self.sessions, SystemClock(), Uuid4Generator(), lane="reaper"
        )

    def flow_over(self, runner: object) -> ApproveAndResumeService:
        return ApproveAndResumeService(
            uow_factory=self.uow_factory,
            runner=cast(WorkflowRunnerPort, runner),
            run_store=self.store,
            clock=SystemClock(),
            id_generator=Uuid4Generator(),
        )

    async def due_run(self, run_id: uuid.UUID) -> DecidedRun | None:
        return next((r for r in await self.due.due(1000) if r.run_id == run_id), None)


@pytest.fixture
def effects() -> Effects:
    return Effects()


@pytest.fixture
async def processes(
    urls: RuntimeUrls, tmp_path: Path, effects: Effects
) -> AsyncIterator[Callable[..., Process]]:
    config = tmp_path / "demo_approval.yaml"
    config.write_text(DEMO_WORKER_YAML, encoding="utf-8")
    started: list[Process] = []

    def start(pauses: int = 1) -> Process:
        started.append(Process(urls, config, lambda: effects.graph(pauses)))
        return started[-1]

    yield start
    for process in started:
        await process.engine.dispose()


async def _sql(urls: RuntimeUrls, statement: str, **values: object) -> list[Any]:
    """As the migrator, which row security does not narrow."""
    engine = create_async_engine(urls.migrator, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            result = await conn.execute(sa.text(statement), values)
            return list(result.all()) if result.returns_rows else []
    finally:
        await engine.dispose()


async def _aged(urls: RuntimeUrls, run_id: uuid.UUID, minutes: int = 60) -> None:
    await _sql(
        urls,
        "UPDATE platform.worker_runs SET updated_at = now() - make_interval(mins => :m)"
        " WHERE id = :r",
        m=minutes,
        r=run_id,
    )


async def _due_now(urls: RuntimeUrls, run_id: uuid.UUID) -> None:
    await _sql(urls, "UPDATE platform.worker_runs SET resume_after = NULL WHERE id = :r", r=run_id)


def _long_ago() -> datetime:
    return datetime.now(UTC) - timedelta(minutes=15)


async def _paused(process: Process, tenant: uuid.UUID = TENANT_A) -> tuple[RunContext, RunRecord]:
    workspace = WORKSPACE_A if tenant == TENANT_A else WORKSPACE_B
    context = run_context(tenant=tenant, workspace=workspace)
    await process.runner.start(run_context=context, input_payload={"subject": "x"})
    record = await process.store.get(context, context.run_id)
    assert record.status is RunStatus.WAITING_APPROVAL
    return context, record


def _decider(context: RunContext) -> AccessContext:
    return AccessContext(
        tenant_id=context.tenant_id,
        workspace_id=context.workspace_id,
        principal_id=uuid.uuid4(),
        roles=frozenset({"approver"}),
        scopes=frozenset({"approvals.decide"}),
        plan_id="professional",
    )


async def _decide(
    flow: ApproveAndResumeService, context: RunContext, record: RunRecord
) -> AccessContext:
    decider = _decider(context)
    assert record.approval_request_id is not None
    await flow.decide(
        approval_id=record.approval_request_id,
        approve=True,
        comment="đồng ý",
        context=decider,
        authorization=ScopeAuthorizationService(),
        reasons=REASONS,
        subject_version=7,
        approved_action_ids=["a1"],
    )
    return decider


async def _stranded(process: Process, tenant: uuid.UUID = TENANT_A) -> tuple[RunContext, RunRecord]:
    context, record = await _paused(process, tenant)
    await _decide(process.flow_over(NeverResumes(process.runner)), context, record)
    return context, record


async def _status(process: Process, context: RunContext) -> RunStatus:
    return (await process.store.get(context, context.run_id)).status


# ---- a decision whose run never resumed ----------------------------------------------


async def test_a_decision_whose_process_died_is_applied_by_the_lane(
    processes: Callable[..., Process], effects: Effects, urls: RuntimeUrls
) -> None:
    api = processes()
    context, record = await _paused(api)
    dying = NeverResumes(api.runner)
    decider = await _decide(api.flow_over(dying), context, record)
    assert await _status(api, context) is RunStatus.WAITING_APPROVAL
    assert effects.applied == []

    worker = processes()
    found = await worker.due_run(context.run_id)
    assert found is not None
    assert await worker.flow.resume_decided(found, lane=LANE) is True

    assert await _status(worker, context) is RunStatus.COMPLETED
    # The same answer the dead process was about to give, reasons included,
    # and the decider's name on it, not the lane's.
    assert effects.applied == [{"pause": 1, **dying.payloads[0]}]
    assert dying.payloads[0]["decided_by"] == str(decider.principal_id)
    assert dying.payloads[0]["reasons"] == REASONS
    assert dying.payloads[0]["subject_version"] == 7
    assert dying.payloads[0]["approved_action_ids"] == ["a1"]
    assert await worker.due_run(context.run_id) is None
    trail = await _sql(
        urls,
        "SELECT actor_id, tenant_id, details FROM platform.audit_events"
        " WHERE run_id = :r AND action = 'run.resume_recovered'",
        r=context.run_id,
    )
    assert [(row.actor_id, row.tenant_id) for row in trail] == [
        (system_actor(LANE).value, TENANT_A)
    ]
    assert trail[0].details["outcome"] == "resumed"
    assert trail[0].details["actor"] == f"system:{LANE}"


async def test_the_lane_resumes_with_the_requesters_authority_as_decide_does(
    processes: Callable[..., Process],
) -> None:
    api = processes()
    context, record = await _paused(api)
    dying = NeverResumes(api.runner)
    await _decide(api.flow_over(dying), context, record)

    found = await api.due_run(context.run_id)
    assert found is not None
    lane = NeverResumes(api.runner)
    await api.flow_over(lane).resume_decided(found, lane=LANE)

    assert lane.contexts == dying.contexts
    assert lane.payloads == dying.payloads
    assert lane.contexts[0].actor_id == context.actor_id


async def test_one_decision_resumed_from_everywhere_at_once_is_applied_once(
    processes: Callable[..., Process], effects: Effects, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The API's own resume and several workers' lanes, together: the claim
    lets one through, and the others learn it is taken. All five have read
    the run as waiting before any of them claims it, so no earlier check
    stands in for the claim."""
    context, _ = await _stranded(processes())
    together = asyncio.Barrier(5)
    claim = SqlWorkerRunStore.claim_resume

    async def claim_together(
        store: SqlWorkerRunStore, run: RunContext, run_id: uuid.UUID
    ) -> int | None:
        async with asyncio.timeout(20):
            await together.wait()
        return await claim(store, run, run_id)

    monkeypatch.setattr(SqlWorkerRunStore, "claim_resume", claim_together)
    effects.before = lambda: asyncio.sleep(0.3)  # hold the winner inside its node
    lanes = [processes() for _ in range(4)]
    found = await lanes[0].due_run(context.run_id)
    assert found is not None
    api = processes()

    async def as_the_api() -> bool:
        try:
            await api.runner.resume(
                run_context=context, run_id=context.run_id, resume_payload={"approved": True}
            )
        except RunNotWaitingError:
            return False
        return True

    took = await asyncio.gather(
        as_the_api(), *(p.flow.resume_decided(found, lane=LANE) for p in lanes)
    )

    assert sum(took) == 1
    assert len(effects.applied) == 1
    assert await _status(api, context) is RunStatus.COMPLETED


async def test_a_decider_whose_run_the_lane_took_first_is_not_told_it_failed(
    processes: Callable[..., Process], effects: Effects
) -> None:
    api = processes()
    context, record = await _paused(api)

    class Beaten(NeverResumes):
        async def resume(self, **call: Any) -> None:
            await self.real.resume(**call)  # the lane, a moment earlier
            await self.real.resume(**call)

    await _decide(api.flow_over(Beaten(api.runner)), context, record)

    assert len(effects.applied) == 1
    assert await _status(api, context) is RunStatus.COMPLETED


async def test_only_a_recorded_decision_past_its_grace_is_due(
    processes: Callable[..., Process], urls: RuntimeUrls
) -> None:
    process = processes()
    pending, _ = await _paused(process)
    assert await process.due_run(pending.run_id) is None, "nobody decided it"

    cancelled, record = await _paused(process)
    await _sql(
        urls,
        "UPDATE platform.approval_requests SET status = 'cancelled' WHERE id = :a",
        a=record.approval_request_id,
    )
    assert await process.due_run(cancelled.run_id) is None, "withdrawn, not decided"

    fresh, record = await _stranded(process)
    patient = SqlDecidedRuns(process.sessions)
    assert fresh.run_id not in {r.run_id for r in await patient.due(1000)}, "within the grace"
    assert await process.due_run(fresh.run_id) is not None

    # A decision made before the input was recorded is never guessed at.
    await _sql(
        urls,
        "UPDATE platform.approval_decisions SET resume_input = NULL WHERE request_id = :a",
        a=record.approval_request_id,
    )
    assert await process.due_run(fresh.run_id) is None


async def test_another_tenant_can_neither_resume_nor_put_off_the_run(
    processes: Callable[..., Process], effects: Effects
) -> None:
    process = processes()
    context, _ = await _stranded(process)
    found = await process.due_run(context.run_id)
    assert found is not None and found.tenant_id == TENANT_A
    for tenant, workspace in ((TENANT_B, WORKSPACE_A), (TENANT_A, uuid.uuid4())):
        foreign = DecidedRun(
            found.run_id,
            tenant,
            workspace,
            found.worker_id,
            found.worker_version,
            found.graph_version,
        )
        with pytest.raises(NotFoundError):
            await process.flow.resume_decided(foreign, lane=LANE)
        await process.due.postpone(foreign, 3600)
        # Nor may a claim in another scope take it.
        claimed = await process.store.claim_resume(
            run_context(tenant=tenant, workspace=workspace, run_id=found.run_id), found.run_id
        )
        assert claimed is None

    assert effects.applied == []
    assert await process.due_run(context.run_id) == found


async def test_a_run_put_off_is_asked_about_later(processes: Callable[..., Process]) -> None:
    process = processes()
    context, _ = await _stranded(process)
    found = await process.due_run(context.run_id)
    assert found is not None
    await process.due.postpone(found, 3600)
    assert await process.due_run(context.run_id) is None


# ---- a resume that died half way ---------------------------------------------------------


async def test_a_resume_cut_off_by_a_shutdown_waits_and_is_finished_once(
    processes: Callable[..., Process], effects: Effects, urls: RuntimeUrls
) -> None:
    api = processes()
    context, record = await _paused(api)
    reached = asyncio.Event()

    async def hold() -> None:
        reached.set()
        await asyncio.sleep(60)

    effects.before = hold
    deciding = asyncio.create_task(_decide(api.flow, context, record))
    await asyncio.wait_for(reached.wait(), 20)
    deciding.cancel()
    with pytest.raises(asyncio.CancelledError):
        await deciding

    assert await _status(api, context) is RunStatus.WAITING_APPROVAL
    assert await api.due_run(context.run_id) is None, "backed off, not at once"
    await _due_now(urls, context.run_id)
    effects.before = None
    worker = processes()
    found = await worker.due_run(context.run_id)
    assert found is not None
    assert await worker.flow.resume_decided(found, lane=LANE)
    assert await _status(worker, context) is RunStatus.COMPLETED
    assert [done["comment"] for done in effects.applied] == ["đồng ý"]


async def _killed(process: Process, context: RunContext, record: RunRecord, step: str) -> None:
    """A SIGKILL at ``step``: nothing after it runs, the hand-back included."""

    class KilledError(BaseException):
        pass

    async def die(*_: Any, **__: Any) -> None:
        raise KilledError

    setattr(process.runner, step, die)
    try:
        with pytest.raises(KilledError):
            await _decide(process.flow, context, record)
    finally:
        delattr(process.runner, step)
    assert await _status(process, context) is RunStatus.RUNNING


async def test_a_process_killed_after_applying_does_not_apply_again(
    processes: Callable[..., Process], effects: Effects, urls: RuntimeUrls
) -> None:
    api = processes()
    context, record = await _paused(api)
    await _killed(api, context, record, "_handle_outcome")
    assert len(effects.applied) == 1

    worker = processes()
    await _aged(urls, context.run_id)
    assert context.run_id in await worker.abandoned.reap_stale(older_than=_long_ago())
    assert await _status(worker, context) is RunStatus.WAITING_APPROVAL
    found = await worker.due_run(context.run_id)
    assert found is not None
    assert await worker.flow.resume_decided(found, lane=LANE)

    assert await _status(worker, context) is RunStatus.COMPLETED
    assert len(effects.applied) == 1


async def test_a_decision_never_answers_the_pause_after_it(
    processes: Callable[..., Process], effects: Effects, urls: RuntimeUrls
) -> None:
    """Killed once the run stood at its second pause, before that was
    recorded: the first decision must not approve it."""
    api = processes(2)
    context, record = await _paused(api)
    await _killed(api, context, record, "_handle_outcome")

    worker = processes(2)
    await _aged(urls, context.run_id)
    await worker.abandoned.reap_stale(older_than=_long_ago())
    found = await worker.due_run(context.run_id)
    assert found is not None
    await worker.flow.resume_decided(found, lane=LANE)

    after = await worker.store.get(context, context.run_id)
    assert [done["pause"] for done in effects.applied] == [1]
    assert after.status is RunStatus.WAITING_APPROVAL
    assert after.approval_request_id not in (None, record.approval_request_id)
    assert await worker.due_run(context.run_id) is None, "a person decides the second"


async def test_a_resume_that_never_finishes_is_given_up(
    processes: Callable[..., Process], urls: RuntimeUrls
) -> None:
    process = processes()
    context, _ = await _stranded(process)
    for attempt in range(1, RESUME_MAX_ATTEMPTS + 1):
        assert await process.store.claim_resume(context, context.run_id) == attempt
        await process.store.release_resume(context, context.run_id, attempt=attempt)
    ended = await process.store.get(context, context.run_id)
    assert ended.status is RunStatus.FAILED
    assert ended.error is not None and ended.error["type"] == "ResumeAbandoned"


async def test_a_late_release_does_not_undo_what_was_recorded(
    processes: Callable[..., Process],
) -> None:
    process = processes()
    context, _ = await _stranded(process)
    assert await process.store.claim_resume(context, context.run_id) == 1
    await process.store.set_status(context, context.run_id, RunStatus.COMPLETED, result={})
    await process.store.release_resume(context, context.run_id, attempt=1)
    assert await _status(process, context) is RunStatus.COMPLETED


# ---- runs nobody is running --------------------------------------------------------------


async def _running(process: Process, tenant: uuid.UUID = TENANT_A) -> RunContext:
    """A run as its process left it: started, never settled."""
    workspace = WORKSPACE_A if tenant == TENANT_A else WORKSPACE_B
    context = run_context(tenant=tenant, workspace=workspace)
    worker = process.runner.worker_registry.resolve("demo_approval", "1.0.0").definition
    await process.store.create(context, worker=worker, input_payload={})
    return context


async def test_a_dead_processs_run_is_failed_and_every_other_left_alone(
    processes: Callable[..., Process], urls: RuntimeUrls
) -> None:
    process = processes()
    dead_a, dead_b = await _running(process), await _running(process, TENANT_B)
    alive = await _running(process)
    waiting, _ = await _paused(process)
    for context in (dead_a, dead_b, waiting):
        await _aged(urls, context.run_id)

    settled = set(await process.abandoned.reap_stale(older_than=_long_ago()))

    assert {dead_a.run_id, dead_b.run_id} <= settled
    assert not {alive.run_id, waiting.run_id} & settled
    ended = await process.store.get(dead_b, dead_b.run_id)
    assert ended.status is RunStatus.FAILED
    assert ended.error is not None and ended.error["type"] == "AbandonedRun"
    assert await _status(process, alive) is RunStatus.RUNNING
    assert await _status(process, waiting) is RunStatus.WAITING_APPROVAL
    trail = await _sql(
        urls,
        "SELECT run_id, tenant_id, actor_id, details FROM platform.audit_events"
        " WHERE action = 'run.abandoned' AND run_id = ANY(:runs)",
        runs=[dead_a.run_id, dead_b.run_id],
    )
    # Each in its own tenant's log, by the lane.
    assert {(row.run_id, row.tenant_id) for row in trail} == {
        (dead_a.run_id, TENANT_A),
        (dead_b.run_id, TENANT_B),
    }
    assert {row.actor_id for row in trail} == {system_actor("reaper").value}
    assert not set(await process.abandoned.reap_stale(older_than=_long_ago())) & settled


async def test_a_long_run_says_it_is_alive(
    processes: Callable[..., Process], effects: Effects, urls: RuntimeUrls
) -> None:
    """Whatever its age, a run whose process renews it is not settled."""
    process = processes()
    process.runner.heartbeat_seconds = 0.05
    context, record = await _paused(process)
    reached = asyncio.Event()
    release = asyncio.Event()

    async def hold() -> None:
        reached.set()
        await release.wait()

    effects.before = hold
    deciding = asyncio.create_task(_decide(process.flow, context, record))
    await asyncio.wait_for(reached.wait(), 20)
    await _aged(urls, context.run_id)
    await asyncio.sleep(1)
    assert context.run_id not in await process.abandoned.reap_stale(older_than=_long_ago())
    release.set()
    await deciding
    assert await _status(process, context) is RunStatus.COMPLETED


async def test_the_next_turn_does_not_throw_away_a_decision_being_applied(
    processes: Callable[..., Process], urls: RuntimeUrls
) -> None:
    """The claim path frees a dead turn's thread; a run that died applying a
    decision is the reaper's, or what a person decided is lost."""
    from dw_kernel.errors import ConflictError

    process = processes()
    context, _ = await _stranded(process)
    assert await process.store.claim_resume(context, context.run_id) == 1
    await _aged(urls, context.run_id)
    worker = process.runner.worker_registry.resolve("demo_approval", "1.0.0").definition
    with pytest.raises(ConflictError, match="in flight"):
        await process.store.create(
            run_context(thread_id=context.run_id), worker=worker, input_payload={}
        )
    assert await _status(process, context) is RunStatus.RUNNING


async def test_a_run_cancelled_as_the_worker_stops_is_settled_at_once(
    processes: Callable[..., Process], effects: Effects
) -> None:
    process = processes()

    class Forever:
        def compile(self, **_: Any) -> Any:
            return self

        async def ainvoke(self, *_: Any, **__: Any) -> Any:
            started.set()
            await asyncio.sleep(60)

    started = asyncio.Event()
    process.runner._compiled[("demo_approval", "1.0.0")] = Forever()
    context = run_context()
    running = asyncio.create_task(process.runner.start(run_context=context, input_payload={}))
    await asyncio.wait_for(started.wait(), 20)
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    assert await _status(process, context) is RunStatus.CANCELLED


async def test_a_tenant_scoped_session_cannot_settle_or_list_past_the_functions(
    processes: Callable[..., Process], urls: RuntimeUrls
) -> None:
    """The functions are the only way across: `dw_app` itself still sees no
    run without a tenant, and changes none."""
    process = processes()
    context = await _running(process)
    await _aged(urls, context.run_id)
    async with process.engine.begin() as conn:
        seen = await conn.scalar(sa.text("SELECT count(*) FROM platform.worker_runs"))
        changed = await conn.execute(
            sa.text("UPDATE platform.worker_runs SET status = 'failed', error = CAST(:e AS jsonb)"),
            {"e": json.dumps({"type": "x"})},
        )
    assert (seen, changed.rowcount) == (0, 0)
    assert await _status(process, context) is RunStatus.RUNNING
