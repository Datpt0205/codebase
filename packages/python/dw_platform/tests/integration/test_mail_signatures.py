"""Integration: a person's mail signature, as `dw_app`.

A person reads and writes only their own: another person's, in this
workspace or another tenant's, is neither read nor written, from a session
bound to someone else, whatever the statement asks. A sending lane reads the
sender's by binding that person. A blank or overlong signature is refused by
the table itself, not only by the service.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import pytest
import sqlalchemy as sa
from pg_harness import DatabaseUrls
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from dw_platform.adapters.persistence import tables
from dw_platform.adapters.persistence.mail_signatures import SqlMailSignatures
from dw_platform.adapters.persistence.tenant_session import TenantScope, tenant_session
from dw_platform.application.access_context import AccessContext
from dw_platform.application.mail_signatures import MailSignatures
from dw_platform.domain.mail_signature import SIGNATURE_MAX

pytestmark = pytest.mark.integration


@pytest.fixture
async def migrator(db_urls: DatabaseUrls) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(db_urls.migrator, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def app(db_urls: DatabaseUrls) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(db_urls.app, poolclass=NullPool)
    yield engine
    await engine.dispose()


async def _tenant(migrator: AsyncEngine) -> tuple[uuid.UUID, uuid.UUID]:
    tenant_id, workspace_id = uuid.uuid4(), uuid.uuid4()
    async with migrator.begin() as conn:
        await conn.execute(
            sa.insert(tables.tenants).values(id=tenant_id, slug=f"t-{tenant_id.hex[:8]}", name="T")
        )
        await conn.execute(
            sa.insert(tables.workspaces).values(
                id=workspace_id, tenant_id=tenant_id, slug="w", name="W"
            )
        )
    return tenant_id, workspace_id


async def _person(
    migrator: AsyncEngine, tenant_id: uuid.UUID, workspace_id: uuid.UUID
) -> AccessContext:
    user_id = uuid.uuid4()
    async with migrator.begin() as conn:
        await conn.execute(
            sa.insert(tables.users).values(id=user_id, subject=f"test|{user_id}", display_name="N")
        )
        await conn.execute(
            sa.insert(tables.memberships).values(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                user_id=user_id,
                role_keys=["member"],
            )
        )
    return AccessContext(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        principal_id=user_id,
        roles=frozenset({"member"}),
        scopes=frozenset(),
        plan_id="professional",
    )


def _store(app: AsyncEngine) -> SqlMailSignatures:
    return SqlMailSignatures(async_sessionmaker(app, expire_on_commit=False))


async def _held(app: AsyncEngine, bound: AccessContext, whose: AccessContext) -> list[str]:
    """Every signature of ``whose`` a session bound to ``bound`` can see."""
    async with tenant_session(
        async_sessionmaker(app), TenantScope.from_access_context(bound)
    ) as session:
        found = await session.scalars(
            sa.select(tables.mail_signatures.c.signature).where(
                tables.mail_signatures.c.user_id == whose.principal_id
            )
        )
        return list(found.all())


async def test_a_person_sets_reads_replaces_and_removes_their_own(
    app: AsyncEngine, migrator: AsyncEngine
) -> None:
    lan = await _person(migrator, *await _tenant(migrator))
    service = MailSignatures(_store(app))

    await service.set(lan, "Lan\r\nPhòng Kinh doanh")
    assert (await service.view(lan)).signature == "Lan\nPhòng Kinh doanh"
    await service.set(lan, "Lan Nguyễn")
    assert (await service.view(lan)).signature == "Lan Nguyễn"
    await service.set(lan, "   ")
    assert (await service.view(lan)).signature is None


async def test_the_lane_reads_the_senders_by_binding_them(
    app: AsyncEngine, migrator: AsyncEngine
) -> None:
    lan = await _person(migrator, *await _tenant(migrator))
    await _store(app).set(lan, "Lan")

    assert await _store(app).signature(lan.tenant_id, lan.workspace_id, lan.principal_id) == "Lan"


async def test_another_persons_signature_is_neither_read_nor_written(
    app: AsyncEngine, migrator: AsyncEngine
) -> None:
    tenant_id, workspace_id = await _tenant(migrator)
    lan = await _person(migrator, tenant_id, workspace_id)
    minh = await _person(migrator, tenant_id, workspace_id)
    await _store(app).set(lan, "Lan")

    assert await _held(app, minh, lan) == []
    assert await _held(app, lan, lan) == ["Lan"]
    # Minh's session writing a row in Lan's name is refused by the policy.
    with pytest.raises(DBAPIError):
        async with tenant_session(
            async_sessionmaker(app), TenantScope.from_access_context(minh)
        ) as session:
            await session.execute(
                sa.insert(tables.mail_signatures).values(
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    user_id=lan.principal_id,
                    signature="Giả mạo",
                )
            )
    # Nor does Minh's delete or update reach it.
    async with tenant_session(
        async_sessionmaker(app), TenantScope.from_access_context(minh)
    ) as session:
        await session.execute(
            sa.update(tables.mail_signatures)
            .where(tables.mail_signatures.c.user_id == lan.principal_id)
            .values(signature="Giả mạo")
        )
        await session.execute(
            sa.delete(tables.mail_signatures).where(
                tables.mail_signatures.c.user_id == lan.principal_id
            )
        )
    assert await _held(app, lan, lan) == ["Lan"]


async def test_another_tenants_signature_is_unreadable(
    app: AsyncEngine, migrator: AsyncEngine
) -> None:
    lan = await _person(migrator, *await _tenant(migrator))
    other = await _person(migrator, *await _tenant(migrator))
    await _store(app).set(lan, "Lan")

    assert await _held(app, other, lan) == []
    # Asking the store for Lan's under the other tenant's scope finds nothing.
    assert (
        await _store(app).signature(other.tenant_id, other.workspace_id, lan.principal_id) is None
    )
    # A session that never scopes itself reads nothing at all.
    async with app.connect() as conn:
        assert (
            await conn.scalar(sa.select(sa.func.count()).select_from(tables.mail_signatures))
        ) == 0


@pytest.mark.parametrize("signature", ["", " \n\t ", "x" * (SIGNATURE_MAX + 1)])
async def test_the_table_refuses_a_blank_or_overlong_signature(
    app: AsyncEngine, migrator: AsyncEngine, signature: str
) -> None:
    lan = await _person(migrator, *await _tenant(migrator))

    with pytest.raises(DBAPIError):
        await _store(app).set(lan, signature)


async def test_the_longest_signature_the_service_allows_is_one_the_table_keeps(
    app: AsyncEngine, migrator: AsyncEngine
) -> None:
    """Shared ticket 25 review: the bound is written twice, `SIGNATURE_MAX`
    (which the web reads as `max_length`) and the table's CHECK. Raised in
    one and not the other, a signature the page accepts ends in a refusal
    from the database (a 500); this case and the overlong one above turn red
    on that drift, whichever way it goes."""
    lan = await _person(migrator, *await _tenant(migrator))
    longest = "x" * SIGNATURE_MAX

    await MailSignatures(_store(app)).set(lan, longest)

    assert await _store(app).signature(lan.tenant_id, lan.workspace_id, lan.principal_id) == (
        longest
    )
