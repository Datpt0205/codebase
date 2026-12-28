"""Integration: the plan a background lane's calls are counted against, read as
`dw_app` under RLS from the tenant's entitlement."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import pytest
import sqlalchemy as sa
from pg_harness import DatabaseUrls
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from support_world import build_world

from dw_platform.adapters.persistence.tenant_plan import SqlTenantPlan

pytestmark = pytest.mark.integration


@pytest.fixture
async def migrator(db_urls: DatabaseUrls) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(db_urls.migrator, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def app_engine(db_urls: DatabaseUrls) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(db_urls.app, poolclass=NullPool)
    yield engine
    await engine.dispose()


async def test_each_tenant_reads_the_plan_it_holds_and_an_unknown_tenant_none(
    migrator: AsyncEngine, app_engine: AsyncEngine
) -> None:
    world = await build_world(migrator)
    async with migrator.begin() as conn:
        for tenant, plan in ((world.tenant_a, "enterprise"), (world.tenant_b, "basic")):
            await conn.execute(
                sa.text("UPDATE platform.entitlements SET plan_id = :p WHERE tenant_id = :t"),
                {"p": plan, "t": tenant},
            )
    plans = SqlTenantPlan(async_sessionmaker(app_engine, expire_on_commit=False))

    assert await plans.plan_of(world.tenant_a) == "enterprise"
    assert await plans.plan_of(world.tenant_b) == "basic"
    assert await plans.plan_of(uuid.uuid4()) is None
