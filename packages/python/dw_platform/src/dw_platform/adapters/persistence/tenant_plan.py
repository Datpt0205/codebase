"""Which plan a tenant holds, read from its entitlement."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from dw_platform.adapters.persistence import tables


@dataclass(frozen=True)
class SqlTenantPlan:
    """Satisfies ``dw_agent_runtime.allowance.TenantPlanPort``: the plan of the
    tenant a background lane works for, which has no requester whose access
    context would name it. None for a tenant without an entitlement."""

    session_factory: async_sessionmaker[AsyncSession]

    async def plan_of(self, tenant_id: uuid.UUID) -> str | None:
        async with self.session_factory() as session, session.begin():
            await session.execute(
                sa.text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_id)},
            )
            plan: str | None = await session.scalar(
                sa.select(tables.entitlements.c.plan_id).where(
                    tables.entitlements.c.tenant_id == tenant_id
                )
            )
            return plan
