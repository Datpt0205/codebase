"""`NotificationPreferenceStorePort` on PostgreSQL.

Every statement runs in a transaction bound to one tenant, workspace AND
person (`tenant_session`): both tables' policies read all three, so another
person's choices are neither found nor written whatever is asked, and each
statement names the three again, so a policy dropped by mistake still finds
nothing.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from dw_platform.adapters.persistence import tables
from dw_platform.adapters.persistence.tenant_session import TenantScope, tenant_session
from dw_platform.application.access_context import AccessContext
from dw_platform.domain.notification_preferences import PushChoices, QuietHours
from dw_platform.domain.working_hours import clock_time

_p = tables.notification_preferences
_q = tables.notification_quiet_hours
_n = tables.notifications


@dataclass(frozen=True)
class SqlNotificationPreferences:
    session_factory: async_sessionmaker[AsyncSession]

    async def choices(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> PushChoices:
        async with tenant_session(
            self.session_factory, TenantScope(tenant_id, workspace_id, user_id)
        ) as session:
            off = (
                await session.scalars(
                    sa.select(_p.c.kind).where(
                        _p.c.tenant_id == tenant_id,
                        _p.c.workspace_id == workspace_id,
                        _p.c.user_id == user_id,
                        _p.c.push.is_(False),
                    )
                )
            ).all()
            quiet = (
                await session.execute(
                    sa.select(_q.c.starts, _q.c.ends, _q.c.time_zone).where(
                        _q.c.tenant_id == tenant_id,
                        _q.c.workspace_id == workspace_id,
                        _q.c.user_id == user_id,
                    )
                )
            ).first()
        return PushChoices(
            off=frozenset(off),
            quiet=None
            if quiet is None
            else QuietHours(
                starts=f"{quiet.starts:%H:%M}",
                ends=f"{quiet.ends:%H:%M}",
                time_zone=quiet.time_zone,
            ),
        )

    async def received_kinds(self, context: AccessContext) -> frozenset[str]:
        kind = sa.func.split_part(_n.c.source_key, ":", 1)
        async with tenant_session(
            self.session_factory, TenantScope.from_access_context(context)
        ) as session:
            found = (
                await session.scalars(
                    sa.select(kind)
                    .where(
                        _n.c.tenant_id == context.tenant_id,
                        _n.c.workspace_id == context.workspace_id,
                        _n.c.recipient_user_id == context.principal_id,
                    )
                    .distinct()
                )
            ).all()
        return frozenset(found)

    async def set_push(self, context: AccessContext, kind: str, push: bool) -> None:
        statement = insert(_p).values(
            tenant_id=context.tenant_id,
            workspace_id=context.workspace_id,
            user_id=context.principal_id,
            kind=kind,
            push=push,
        )
        async with tenant_session(
            self.session_factory, TenantScope.from_access_context(context)
        ) as session:
            await session.execute(
                statement.on_conflict_do_update(
                    constraint="pk_notification_preferences",
                    set_={"push": statement.excluded.push},
                )
            )

    async def set_quiet(self, context: AccessContext, quiet: QuietHours | None) -> None:
        async with tenant_session(
            self.session_factory, TenantScope.from_access_context(context)
        ) as session:
            if quiet is None:
                await session.execute(
                    sa.delete(_q).where(
                        _q.c.tenant_id == context.tenant_id,
                        _q.c.workspace_id == context.workspace_id,
                        _q.c.user_id == context.principal_id,
                    )
                )
                return
            statement = insert(_q).values(
                tenant_id=context.tenant_id,
                workspace_id=context.workspace_id,
                user_id=context.principal_id,
                starts=clock_time(quiet.starts),
                ends=clock_time(quiet.ends),
                time_zone=quiet.time_zone,
            )
            await session.execute(
                statement.on_conflict_do_update(
                    constraint="pk_notification_quiet_hours",
                    set_={
                        "starts": statement.excluded.starts,
                        "ends": statement.excluded.ends,
                        "time_zone": statement.excluded.time_zone,
                    },
                )
            )
