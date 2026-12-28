"""Runs a dead process left behind, found across tenants.

Two questions no tenant-scoped connection can ask, each through one SECURITY
DEFINER function `dw_app` may run and nobody else:

- `SqlDecidedRuns`: which runs wait on an approval already decided. Ids and
  versions only; the worker's `approval_resume` lane then reads and resumes
  each under its own tenant (`ApproveAndResumeService.resume_decided`).
- `SqlAbandonedRuns`: settling the runs left `running` by a process that no
  longer renews them (`LangGraphWorkflowRunner`'s heartbeat). It is a queue to
  the worker's reaper (`ReapTarget`), which gives the window.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from dw_agent_runtime.adapters.run_store import NOTIFY, RunStatus, run_state_payload
from dw_agent_runtime.adapters.runtime_tables import worker_runs
from dw_agent_runtime.approval_flow import DecidedRun
from dw_agent_runtime.model.run_policy import RESUME_GRACE_SECONDS, RESUME_MAX_ATTEMPTS
from dw_kernel.ids import TenantId, WorkspaceId
from dw_kernel.ports import IdGenerator, UtcClock
from dw_platform.adapters.persistence.lane_audit import append_across_tenants
from dw_platform.adapters.persistence.tenant_session import TenantScope, tenant_session
from dw_platform.domain.audit import lane_audit_event

_DUE = text(
    "SELECT run_id, tenant_id, workspace_id, worker_id, worker_version, graph_version"
    " FROM platform.decided_runs_due(:grace, :limit)"
)
_SETTLE = text(
    "SELECT run_id, tenant_id, workspace_id, worker_id, subject_ref, status"
    " FROM platform.settle_abandoned_runs(:older_than, :max_resumes, :reason)"
).bindparams(bindparam("reason", type_=JSONB))

_ABANDONED: dict[str, Any] = {
    "type": "AbandonedRun",
    "message": "tiến trình chạy run này đã dừng giữa chừng; run được đóng lại",
}


@dataclass(frozen=True)
class SqlDecidedRuns:
    session_factory: async_sessionmaker[AsyncSession]
    grace_seconds: float = RESUME_GRACE_SECONDS

    async def due(self, limit: int) -> Sequence[DecidedRun]:
        """The oldest decisions first."""
        async with self.session_factory() as session:
            rows = await session.execute(_DUE, {"grace": self.grace_seconds, "limit": limit})
            return [DecidedRun(**row) for row in rows.mappings()]

    async def postpone(self, run: DecidedRun, seconds: float) -> None:
        """Not before ``seconds`` from now, while it still waits: a run this
        process cannot take up must not be asked about at every tick."""
        scope = TenantScope(tenant_id=run.tenant_id, workspace_id=run.workspace_id)
        async with tenant_session(self.session_factory, scope) as session:
            await session.execute(
                sa.update(worker_runs)
                .where(
                    worker_runs.c.id == run.run_id,
                    worker_runs.c.workspace_id == run.workspace_id,
                    worker_runs.c.status == RunStatus.WAITING_APPROVAL.value,
                )
                .values(resume_after=sa.func.now() + timedelta(seconds=seconds))
            )


@dataclass(frozen=True)
class SqlAbandonedRuns:
    """`reap_stale`, the one method the worker's reaper asks of a queue."""

    session_factory: async_sessionmaker[AsyncSession]
    clock: UtcClock
    ids: IdGenerator
    # The lane the settling is audited as: the reaper's registry name.
    lane: str

    async def reap_stale(self, *, older_than: datetime) -> Sequence[uuid.UUID]:
        async with self.session_factory() as session, session.begin():
            settled = (
                (
                    await session.execute(
                        _SETTLE,
                        {
                            "older_than": older_than,
                            "max_resumes": RESUME_MAX_ATTEMPTS,
                            "reason": _ABANDONED,
                        },
                    )
                )
                .mappings()
                .all()
            )
            for row in settled:
                # Whoever watches the run learns it ended, as from the runner.
                await session.execute(
                    NOTIFY,
                    {
                        "payload": run_state_payload(
                            tenant_id=row["tenant_id"],
                            worker_id=row["worker_id"],
                            run_id=row["run_id"],
                            subject_ref=row["subject_ref"],
                            status=RunStatus(row["status"]),
                        )
                    },
                )
            now = self.clock.now().astimezone(UTC)
            await append_across_tenants(
                session,
                [
                    lane_audit_event(
                        lane=self.lane,
                        event_id=self.ids.new_uuid(),
                        tenant_id=TenantId(row["tenant_id"]),
                        workspace_id=WorkspaceId(row["workspace_id"]),
                        action="run.abandoned",
                        resource_type="worker_run",
                        resource_id=str(row["run_id"]),
                        run_id=row["run_id"],
                        # `waiting_approval`: it was applying a decision, and
                        # goes back for `approval_resume` to take up again.
                        details={"status": row["status"]},
                        occurred_at=now,
                    )
                    for row in settled
                ],
            )
        return [row["run_id"] for row in settled]
