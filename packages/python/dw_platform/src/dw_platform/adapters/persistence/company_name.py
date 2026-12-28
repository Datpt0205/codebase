"""`CompanyNamePort` on `platform.tenants`, read in a transaction bound to
the tenant asked of: its row policy shows no other company's."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from dw_platform.adapters.persistence import tables
from dw_platform.adapters.persistence.tenant_session import TenantScope, tenant_session


@dataclass(frozen=True)
class SqlCompanyName:
    session_factory: async_sessionmaker[AsyncSession]

    async def name(self, tenant_id: uuid.UUID) -> str | None:
        async with tenant_session(self.session_factory, TenantScope(tenant_id)) as session:
            held: str | None = await session.scalar(
                sa.select(tables.tenants.c.name).where(tables.tenants.c.id == tenant_id)
            )
        return held
