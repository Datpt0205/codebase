"""Integration: the company's own name (`SqlCompanyName`), as `dw_app`: the
tenant asked of, whatever another is called, and None for one that is none."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import pytest
import sqlalchemy as sa
from pg_harness import DatabaseUrls
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from dw_platform.adapters.persistence import tables
from dw_platform.adapters.persistence.company_name import SqlCompanyName

pytestmark = pytest.mark.integration


@pytest.fixture
async def app(db_urls: DatabaseUrls) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(db_urls.app, poolclass=NullPool)
    yield engine
    await engine.dispose()


async def test_a_company_is_named_as_its_own_settings_say(
    db_urls: DatabaseUrls, app: AsyncEngine
) -> None:
    held = {uuid.uuid4(): "Bluewire Việt Nam", uuid.uuid4(): "Plover Vietnam"}
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    async with migrator.begin() as conn:
        for tenant_id, name in held.items():
            await conn.execute(
                sa.insert(tables.tenants).values(
                    id=tenant_id, slug=f"t-{tenant_id.hex[:8]}", name=name
                )
            )
    await migrator.dispose()
    names = SqlCompanyName(async_sessionmaker(app, expire_on_commit=False))

    assert {tenant_id: await names.name(tenant_id) for tenant_id in held} == held
    assert await names.name(uuid.uuid4()) is None
