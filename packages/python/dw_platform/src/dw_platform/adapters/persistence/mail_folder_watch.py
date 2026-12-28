"""`FolderStatesPort` over `platform.mail_folder_watch`,
read by the admin's page of each mailbox too.

Every read and write runs under `tenant_session` bound to the one tenant and
workspace asked about; the table's RLS narrows both, and each query names
them again. A state and the audit event of what was told about it commit in
one transaction.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping
from dataclasses import dataclass

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from dw_platform.adapters.persistence import tables
from dw_platform.adapters.persistence.repositories import SqlAuditRepository
from dw_platform.adapters.persistence.tenant_session import TenantScope, tenant_session
from dw_platform.application.mail_folder_watch import FolderState
from dw_platform.domain.audit import AuditEvent

_w = tables.mail_folder_watch


@dataclass(frozen=True)
class SqlMailFolderWatch:
    session_factory: async_sessionmaker[AsyncSession]

    async def states(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> Mapping[str, FolderState]:
        scope = TenantScope(tenant_id=tenant_id, workspace_id=workspace_id)
        async with tenant_session(self.session_factory, scope) as session:
            rows = await session.execute(
                sa.select(
                    _w.c.folder,
                    _w.c.first_seen_at,
                    _w.c.last_file_at,
                    _w.c.quiet_since,
                    _w.c.told_at,
                    _w.c.outbox_connected,
                ).where(_w.c.tenant_id == tenant_id, _w.c.workspace_id == workspace_id)
            )
            return {
                row.folder: FolderState(
                    folder=row.folder,
                    first_seen_at=row.first_seen_at,
                    last_file_at=row.last_file_at,
                    quiet_since=row.quiet_since,
                    told_at=row.told_at,
                    outbox_connected=row.outbox_connected,
                )
                for row in rows
            }

    async def save(
        self,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID,
        state: FolderState,
        *,
        audit: AuditEvent | None,
    ) -> None:
        scope = TenantScope(tenant_id=tenant_id, workspace_id=workspace_id)
        changing = {
            "last_file_at": state.last_file_at,
            "quiet_since": state.quiet_since,
            "told_at": state.told_at,
            "outbox_connected": state.outbox_connected,
        }
        async with tenant_session(self.session_factory, scope) as session:
            await session.execute(
                insert(_w)
                .values(
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    folder=state.folder,
                    first_seen_at=state.first_seen_at,
                    **changing,
                )
                .on_conflict_do_update(
                    index_elements=[_w.c.tenant_id, _w.c.workspace_id, _w.c.folder], set_=changing
                )
            )
            if audit is not None:
                await SqlAuditRepository(session).append(audit)

    async def forget(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, folders: Collection[str]
    ) -> None:
        scope = TenantScope(tenant_id=tenant_id, workspace_id=workspace_id)
        async with tenant_session(self.session_factory, scope) as session:
            await session.execute(
                sa.delete(_w).where(
                    _w.c.tenant_id == tenant_id,
                    _w.c.workspace_id == workspace_id,
                    _w.c.folder.in_(sorted(folders)),
                )
            )
