"""The `approval_followups` lane's reads and record, and who was told of one
approval.

- `SqlApprovalFollowups`: `ApprovalFollowupStorePort`, `NamesPort` and
  `ManagersPort`. The workspaces with a pending approval come from
  `platform.approval_followup_scopes()` (SECURITY DEFINER, ids only); every
  other read and write runs under `tenant_session` bound to the one tenant
  and workspace asked about, and names them again. A stage's recipients and
  the lane's audit event commit in one transaction.
- `SqlApprovalNotices.told`: who was told of one approval, with their names,
  for its page. The caller has already found the approval under the
  reader's audience (`ApprovalAudience`); this only reads its notices.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from dw_platform.adapters.persistence import tables
from dw_platform.adapters.persistence.repositories import SqlAuditRepository, _approval_from_row
from dw_platform.adapters.persistence.tenant_session import TenantScope, tenant_session
from dw_platform.application.approval_followups import PendingApproval, ToldNotice
from dw_platform.domain.approval import ApprovalStatus
from dw_platform.domain.approval_followups import Stage
from dw_platform.domain.audit import AuditEvent

_n = tables.approval_notices
_r = tables.approval_requests
_SCOPES = sa.text("SELECT tenant_id, workspace_id FROM platform.approval_followup_scopes()")


@dataclass(frozen=True)
class SqlApprovalFollowups:
    session_factory: async_sessionmaker[AsyncSession]

    async def scopes(self) -> Sequence[tuple[uuid.UUID, uuid.UUID]]:
        async with self.session_factory() as session, session.begin():
            return [(row.tenant_id, row.workspace_id) for row in await session.execute(_SCOPES)]

    async def pending(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> Sequence[PendingApproval]:
        scope = TenantScope(tenant_id=tenant_id, workspace_id=workspace_id)
        async with tenant_session(self.session_factory, scope) as session:
            rows = (
                await session.execute(
                    sa.select(_r)
                    .where(
                        _r.c.tenant_id == tenant_id,
                        _r.c.workspace_id == workspace_id,
                        _r.c.status == ApprovalStatus.PENDING.value,
                    )
                    .order_by(_r.c.created_at, _r.c.id)
                )
            ).all()
            if not rows:
                return []
            told: dict[uuid.UUID, dict[Stage, datetime]] = {}
            for notice in await session.execute(
                sa.select(_n.c.approval_id, _n.c.stage, sa.func.min(_n.c.told_at).label("at"))
                .where(
                    _n.c.tenant_id == tenant_id,
                    _n.c.workspace_id == workspace_id,
                    _n.c.approval_id.in_([row.id for row in rows]),
                )
                .group_by(_n.c.approval_id, _n.c.stage)
            ):
                told.setdefault(notice.approval_id, {})[Stage(notice.stage)] = notice.at
        return [PendingApproval(_approval_from_row(row), told.get(row.id, {})) for row in rows]

    async def record(
        self,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID,
        approval_id: uuid.UUID,
        stage: Stage,
        recipients: Sequence[uuid.UUID],
        at: datetime,
        *,
        audit: AuditEvent,
    ) -> bool:
        scope = TenantScope(tenant_id=tenant_id, workspace_id=workspace_id)
        async with tenant_session(self.session_factory, scope) as session:
            inserted = (
                await session.execute(
                    insert(_n)
                    .values(
                        [
                            {
                                "tenant_id": tenant_id,
                                "workspace_id": workspace_id,
                                "approval_id": approval_id,
                                "stage": stage.value,
                                "recipient_id": person,
                                "told_at": at,
                            }
                            for person in recipients
                        ]
                    )
                    .on_conflict_do_nothing(constraint="pk_approval_notices")
                    .returning(_n.c.recipient_id)
                )
            ).all()
            if not inserted:
                return False
            await SqlAuditRepository(session).append(audit)
        return True

    async def managers_of(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, people: Collection[uuid.UUID]
    ) -> list[uuid.UUID]:
        if not people:
            return []
        m = tables.memberships
        scope = TenantScope(tenant_id=tenant_id, workspace_id=workspace_id)
        async with tenant_session(self.session_factory, scope) as session:
            found = await session.scalars(
                sa.select(m.c.manager_user_id)
                .where(
                    m.c.tenant_id == tenant_id,
                    m.c.workspace_id == workspace_id,
                    m.c.user_id.in_(list(people)),
                    m.c.manager_user_id.is_not(None),
                )
                .distinct()
                .order_by(m.c.manager_user_id)
            )
            return list(found)

    async def names(self, people: Collection[uuid.UUID]) -> Mapping[uuid.UUID, str]:
        if not people:
            return {}
        u = tables.users
        async with self.session_factory() as session, session.begin():
            rows = await session.execute(
                sa.select(u.c.id, u.c.display_name).where(u.c.id.in_(list(people)))
            )
            return {row.id: row.display_name for row in rows}


@dataclass(frozen=True)
class SqlApprovalNotices:
    session_factory: async_sessionmaker[AsyncSession]

    async def told(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, approval_id: uuid.UUID
    ) -> list[ToldNotice]:
        """Who was told of ``approval_id``, oldest first."""
        u = tables.users
        scope = TenantScope(tenant_id=tenant_id, workspace_id=workspace_id)
        async with tenant_session(self.session_factory, scope) as session:
            rows = await session.execute(
                sa.select(_n.c.stage, _n.c.recipient_id, u.c.display_name, _n.c.told_at)
                .join(u, u.c.id == _n.c.recipient_id)
                .where(
                    _n.c.tenant_id == tenant_id,
                    _n.c.workspace_id == workspace_id,
                    _n.c.approval_id == approval_id,
                )
                .order_by(
                    _n.c.told_at,
                    sa.case((_n.c.stage == Stage.REMIND.value, 0), else_=1),
                    u.c.display_name,
                )
            )
            return [
                ToldNotice(Stage(row.stage), row.recipient_id, row.display_name, row.told_at)
                for row in rows
            ]
