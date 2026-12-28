"""The served company's one row.

Every statement on `platform.served_workspace` is here: the read every process
makes (as `dw_app`, which holds SELECT only), and the provisioner's writes,
each with its provisioning audit row in the same transaction. The provisioning
repository calls `bind_if_unbound` inside a new tenant's transaction and
`bind` for an operator's switch.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from dw_kernel.ports import IdGenerator, UtcClock
from dw_platform.adapters.persistence import tables
from dw_platform.application.served_workspace import (
    SEED_ACTOR,
    SERVED_WORKSPACE_SET,
    ServedWorkspace,
)
from dw_platform.domain.audit import system_actor, system_actor_label

_ROW = tables.served_workspace


async def current_binding(session: AsyncSession) -> ServedWorkspace | None:
    row = (await session.execute(sa.select(_ROW.c.tenant_id, _ROW.c.workspace_id))).first()
    return None if row is None else ServedWorkspace(row.tenant_id, row.workspace_id)


async def _audit(
    session: AsyncSession,
    *,
    audit_id: UUID,
    actor_id: UUID,
    served: ServedWorkspace,
    occurred_at: datetime,
    details: dict[str, object],
) -> None:
    await session.execute(
        sa.insert(tables.provisioning_audit).values(
            id=audit_id,
            actor_id=actor_id,
            action=SERVED_WORKSPACE_SET,
            target_type="tenant",
            target_id=str(served.tenant_id),
            details={"workspace_id": str(served.workspace_id), **details},
            occurred_at=occurred_at,
        )
    )


async def bind_if_unbound(
    session: AsyncSession,
    served: ServedWorkspace,
    *,
    set_by: UUID | None,
    actor_id: UUID,
    audit_id: UUID,
    occurred_at: datetime,
    details: dict[str, object],
) -> bool:
    """Bind ``served`` where nothing is bound, audited; False where a pair
    already is. Of two at once the second waits on the first's key and then
    inserts nothing: the first company is bound once."""
    inserted = await session.execute(
        pg_insert(_ROW)
        .values(
            id=1,
            tenant_id=served.tenant_id,
            workspace_id=served.workspace_id,
            set_by=set_by,
            set_at=occurred_at,
        )
        .on_conflict_do_nothing(index_elements=[_ROW.c.id])
        .returning(_ROW.c.id)
    )
    if inserted.first() is None:
        return False
    await _audit(
        session,
        audit_id=audit_id,
        actor_id=actor_id,
        served=served,
        occurred_at=occurred_at,
        details=details,
    )
    return True


async def bind(
    session: AsyncSession,
    served: ServedWorkspace,
    *,
    set_by: UUID,
    audit_id: UUID,
    occurred_at: datetime,
    previous: ServedWorkspace | None,
) -> None:
    """Bind ``served`` in place of whatever is bound, audited with what was."""
    await session.execute(
        pg_insert(_ROW)
        .values(
            id=1,
            tenant_id=served.tenant_id,
            workspace_id=served.workspace_id,
            set_by=set_by,
            set_at=occurred_at,
        )
        .on_conflict_do_update(
            index_elements=[_ROW.c.id],
            set_={
                "tenant_id": served.tenant_id,
                "workspace_id": served.workspace_id,
                "set_by": set_by,
                "set_at": occurred_at,
            },
        )
    )
    await _audit(
        session,
        audit_id=audit_id,
        actor_id=set_by,
        served=served,
        occurred_at=occurred_at,
        details={
            "previous_tenant_id": None if previous is None else str(previous.tenant_id),
        },
    )


@dataclass(frozen=True)
class SqlServedWorkspace:
    """Implements `ServedWorkspaceReadPort` on any engine that holds SELECT."""

    session_factory: async_sessionmaker[AsyncSession]

    async def current(self) -> ServedWorkspace | None:
        async with self.session_factory() as session:
            return await current_binding(session)


@dataclass(frozen=True)
class SqlServedWorkspaceSeed:
    """Implements `ServedWorkspaceSeedPort` on the provisioner's engine: the
    pair `.env` still names, recorded once at startup by a non-person actor."""

    session_factory: async_sessionmaker[AsyncSession]
    clock: UtcClock
    ids: IdGenerator

    async def seed(self, served: ServedWorkspace) -> ServedWorkspace | None:
        try:
            async with self.session_factory() as session, session.begin():
                await bind_if_unbound(
                    session,
                    served,
                    set_by=None,
                    actor_id=system_actor(SEED_ACTOR).value,
                    audit_id=self.ids.new_uuid(),
                    occurred_at=self.clock.now(),
                    details={"actor": system_actor_label(SEED_ACTOR), "from": "env"},
                )
        except IntegrityError:
            # The pair names no workspace of that tenant (either key).
            return None
        async with self.session_factory() as session:
            return await current_binding(session)
