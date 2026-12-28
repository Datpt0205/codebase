"""`MailSignatureStorePort` on PostgreSQL.

Every statement runs in a transaction bound to one tenant, workspace AND
person (`tenant_session`): the table's policy reads all three, so another
person's signature is neither found nor written whatever is asked, and each
statement names the three again, so a policy dropped by mistake still finds
nothing. A sending lane reads the sender's by binding that person.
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

_s = tables.mail_signatures


@dataclass(frozen=True)
class SqlMailSignatures:
    session_factory: async_sessionmaker[AsyncSession]

    async def signature(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> str | None:
        async with tenant_session(
            self.session_factory, TenantScope(tenant_id, workspace_id, user_id)
        ) as session:
            held: str | None = await session.scalar(
                sa.select(_s.c.signature).where(
                    _s.c.tenant_id == tenant_id,
                    _s.c.workspace_id == workspace_id,
                    _s.c.user_id == user_id,
                )
            )
        return held

    async def set(self, context: AccessContext, signature: str | None) -> None:
        async with tenant_session(
            self.session_factory, TenantScope.from_access_context(context)
        ) as session:
            if signature is None:
                await session.execute(
                    sa.delete(_s).where(
                        _s.c.tenant_id == context.tenant_id,
                        _s.c.workspace_id == context.workspace_id,
                        _s.c.user_id == context.principal_id,
                    )
                )
                return
            statement = insert(_s).values(
                tenant_id=context.tenant_id,
                workspace_id=context.workspace_id,
                user_id=context.principal_id,
                signature=signature,
            )
            await session.execute(
                statement.on_conflict_do_update(
                    constraint="pk_mail_signatures",
                    set_={"signature": statement.excluded.signature},
                )
            )
