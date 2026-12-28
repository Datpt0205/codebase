"""The setup code and the first operator's claim, in SQL.

Two engines use this class. The API's provisioner (``dw_provisioner``: SELECT
and DELETE on the code, INSERT on operators and the provisioning audit) asks
whether setup is open, checks the code for the first account and claims it;
the host's script, as the migrator, issues the code. ``replace_code``
therefore fails on the provisioner engine by grant, which is the point.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from dw_platform.adapters.persistence import tables

_OPERATOR_COUNT = sa.select(sa.func.count()).select_from(tables.platform_operators)


@dataclass(frozen=True)
class _SqlSetupClaim:
    """Implements ``SetupClaimPort`` inside one open transaction."""

    session: AsyncSession

    async def take_code_hash(self) -> str | None:
        hashed: str | None = await self.session.scalar(
            sa.delete(tables.setup_code).returning(tables.setup_code.c.code_hash)
        )
        return hashed

    async def operator_count(self) -> int:
        return int(await self.session.scalar(_OPERATOR_COUNT) or 0)

    async def make_first_operator(
        self, *, user_id: UUID, note: str, audit_id: UUID, action: str, occurred_at: datetime
    ) -> None:
        await self.session.execute(
            sa.insert(tables.platform_operators).values(
                user_id=user_id, note=note, created_by=user_id
            )
        )
        await self.session.execute(
            sa.insert(tables.provisioning_audit).values(
                id=audit_id,
                actor_id=user_id,
                action=action,
                target_type="operator",
                target_id=str(user_id),
                details={},
                occurred_at=occurred_at,
            )
        )


@dataclass(frozen=True)
class SqlFirstSetupStore:
    """Implements ``FirstSetupStorePort``, ``FirstAccountStorePort`` and
    ``SetupCodeIssuerPort``."""

    session_factory: async_sessionmaker[AsyncSession]

    async def operator_count(self) -> int:
        async with self.session_factory() as session:
            return int(await session.scalar(_OPERATOR_COUNT) or 0)

    async def has_code(self) -> bool:
        async with self.session_factory() as session:
            found = await session.scalar(sa.select(sa.literal(True)).select_from(tables.setup_code))
        return bool(found)

    async def code_hash(self) -> str | None:
        async with self.session_factory() as session:
            hashed: str | None = await session.scalar(sa.select(tables.setup_code.c.code_hash))
        return hashed

    async def record_first_account(
        self,
        *,
        audit_id: UUID,
        actor_id: UUID,
        email: str,
        action: str,
        details: dict[str, object],
        occurred_at: datetime,
    ) -> None:
        async with self.session_factory() as session, session.begin():
            await session.execute(
                sa.insert(tables.provisioning_audit).values(
                    id=audit_id,
                    actor_id=actor_id,
                    action=action,
                    target_type="login_account",
                    target_id=email,
                    details=details,
                    occurred_at=occurred_at,
                )
            )

    @asynccontextmanager
    async def claiming(self) -> AsyncIterator[_SqlSetupClaim]:
        async with self.session_factory() as session, session.begin():
            yield _SqlSetupClaim(session)

    async def replace_code(self, code_hash: str) -> None:
        stmt = pg_insert(tables.setup_code).values(id=1, code_hash=code_hash)
        async with self.session_factory() as session, session.begin():
            await session.execute(
                stmt.on_conflict_do_update(
                    index_elements=["id"],
                    set_={"code_hash": stmt.excluded.code_hash, "created_at": sa.func.now()},
                )
            )
