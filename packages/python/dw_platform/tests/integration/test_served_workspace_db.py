"""Integration: the company this deployment serves, on a real database.

The binding is one row for the whole deployment, so every test here leaves
one in place: `unbound` empties it for a test that needs no company served
yet, and binds a seed tenant again afterwards, as the provisioning fixture
does, so no tenant another test creates and offboards is served by chance.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator

import pytest
import sqlalchemy as sa
from pg_harness import DatabaseUrls
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from test_provisioning import (  # noqa: F401  (the fixture, used by name)
    BIND_A_SEED_TENANT,
    _admin_dw_url,
    provisioner_engine,
)

from dw_kernel.errors import ConflictError, NotFoundError
from dw_kernel.ports import SystemClock, Uuid4Generator
from dw_platform.adapters.persistence.provisioning_repo import SqlProvisioningRepository
from dw_platform.adapters.persistence.served_workspace import (
    SqlServedWorkspace,
    SqlServedWorkspaceSeed,
)
from dw_platform.application.provisioning import (
    NewServiceAccount,
    ProvisioningContext,
    ProvisioningService,
)
from dw_platform.application.served_workspace import (
    SEED_ACTOR,
    SERVED_WORKSPACE_SET,
    ServedWorkspace,
)
from dw_platform.domain.audit import system_actor

pytestmark = pytest.mark.integration


def _service(engine: AsyncEngine) -> ProvisioningService:
    repo = SqlProvisioningRepository(async_sessionmaker(engine, expire_on_commit=False))
    return ProvisioningService(repo=repo, clock=SystemClock(), ids=Uuid4Generator())


def _ctx() -> ProvisioningContext:
    return ProvisioningContext(principal_id=uuid.uuid4())


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


@pytest.fixture
async def admin(db_urls: DatabaseUrls) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(
        _admin_dw_url(db_urls), poolclass=NullPool, isolation_level="AUTOCOMMIT"
    )
    yield engine
    await engine.dispose()


@pytest.fixture
async def unbound(provisioner_engine: AsyncEngine, admin: AsyncEngine) -> AsyncIterator[None]:  # noqa: F811
    async with admin.connect() as conn:
        await conn.execute(sa.text("DELETE FROM platform.served_workspace"))
    yield
    async with admin.connect() as conn:
        await conn.execute(sa.text(BIND_A_SEED_TENANT))


async def _bound(admin: AsyncEngine) -> ServedWorkspace | None:
    async with admin.connect() as conn:
        row = (
            await conn.execute(
                sa.text("SELECT tenant_id, workspace_id FROM platform.served_workspace")
            )
        ).first()
    return None if row is None else ServedWorkspace(row.tenant_id, row.workspace_id)


async def _set_audits(admin: AsyncEngine, tenant_id: uuid.UUID) -> list[sa.Row[tuple[object, ...]]]:
    async with admin.connect() as conn:
        return list(
            (
                await conn.execute(
                    sa.text(
                        "SELECT actor_id, details FROM platform.provisioning_audit"
                        " WHERE action = :a AND target_id = :t"
                    ),
                    {"a": SERVED_WORKSPACE_SET, "t": str(tenant_id)},
                )
            ).all()
        )


# ------------------------------------------------------------ the schema --


async def test_one_row_at_most(admin: AsyncEngine, provisioner_engine: AsyncEngine) -> None:  # noqa: F811
    served = await _bound(admin)
    assert served is not None
    async with admin.connect() as conn:
        with pytest.raises(IntegrityError, match="ck_served_workspace_single_row"):
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.served_workspace (id, tenant_id, workspace_id)"
                    " VALUES (2, :t, :w)"
                ),
                {"t": served.tenant_id, "w": served.workspace_id},
            )


async def test_the_workspace_belongs_to_the_tenant_and_neither_is_deleted_from_under_it(
    admin: AsyncEngine,
    provisioner_engine: AsyncEngine,  # noqa: F811
) -> None:
    service = _service(provisioner_engine)
    other = await service.create_tenant(_ctx(), slug=_slug("fk"), name="FK", plan_id="basic")
    served = await _bound(admin)
    assert served is not None and served.tenant_id != other.tenant_id
    async with admin.connect() as conn:
        # Another company's workspace under the served tenant: refused.
        with pytest.raises(IntegrityError, match="fk_served_workspace_workspace_id_workspaces"):
            await conn.execute(
                sa.text("UPDATE platform.served_workspace SET workspace_id = :w"),
                {"w": other.workspace_id},
            )
        with pytest.raises(IntegrityError, match="fk_served_workspace_workspace_id_workspaces"):
            await conn.execute(
                sa.text("DELETE FROM platform.workspaces WHERE id = :w"),
                {"w": served.workspace_id},
            )
        # Both keys RESTRICT, asked of the catalog: a tenant's delete is
        # refused by its workspaces' own key first, so it cannot show this one.
        rows = (
            await conn.execute(
                sa.text(
                    "SELECT conname, confdeltype::text FROM pg_constraint"
                    " WHERE conrelid = 'platform.served_workspace'::regclass"
                    " AND contype = 'f'"
                )
            )
        ).all()
        rules: dict[str, str] = {str(row[0]): str(row[1]) for row in rows}
        assert rules == {
            "fk_served_workspace_tenant_id_tenants": "r",
            "fk_served_workspace_workspace_id_workspaces": "r",
        }
        # A workspace moved to another tenant while bound: refused too.
        empty = uuid.uuid4()
        await conn.execute(
            sa.text("INSERT INTO platform.tenants (id, slug, name) VALUES (:t, :s, 'Empty')"),
            {"t": empty, "s": _slug("empty")},
        )
        with pytest.raises(IntegrityError, match="fk_served_workspace_workspace_id_workspaces"):
            await conn.execute(
                sa.text("UPDATE platform.workspaces SET tenant_id = :t WHERE id = :w"),
                {"t": empty, "w": served.workspace_id},
            )


async def test_the_application_reads_the_row_and_writes_nothing(
    db_urls: DatabaseUrls,
    admin: AsyncEngine,
    provisioner_engine: AsyncEngine,  # noqa: F811
) -> None:
    """As `dw_app`, with no tenant set: the read every process makes at
    startup works, and no write does, whatever the grants say."""
    served = await _bound(admin)
    app = create_async_engine(db_urls.app, poolclass=NullPool)
    try:
        read = SqlServedWorkspace(async_sessionmaker(app, expire_on_commit=False))
        assert await read.current() == served
        for statement in (
            "UPDATE platform.served_workspace SET set_by = NULL",
            "DELETE FROM platform.served_workspace",
            "INSERT INTO platform.served_workspace (id, tenant_id, workspace_id)"
            " SELECT 1, tenant_id, workspace_id FROM platform.served_workspace",
        ):
            async with app.connect() as conn:
                with pytest.raises(DBAPIError, match="permission denied"):
                    await conn.execute(sa.text(statement))
    finally:
        await app.dispose()
    assert await _bound(admin) == served


# ------------------------------------------- the first company, by itself --


async def test_the_first_company_created_is_served_in_its_own_transaction(
    unbound: None,
    admin: AsyncEngine,
    provisioner_engine: AsyncEngine,  # noqa: F811
) -> None:
    service = _service(provisioner_engine)
    context = _ctx()
    first = await service.create_tenant(context, slug=_slug("one"), name="One", plan_id="basic")
    second = await service.create_tenant(_ctx(), slug=_slug("two"), name="Two", plan_id="basic")

    assert await _bound(admin) == ServedWorkspace(first.tenant_id, first.workspace_id)
    (audit,) = await _set_audits(admin, first.tenant_id)
    assert audit.actor_id == context.principal_id
    assert audit.details["workspace_id"] == str(first.workspace_id)
    assert await _set_audits(admin, second.tenant_id) == []
    assert await service.served_workspace(context) == ServedWorkspace(
        first.tenant_id, first.workspace_id
    )


async def test_a_company_whose_creation_fails_is_not_served(
    unbound: None,
    admin: AsyncEngine,
    provisioner_engine: AsyncEngine,  # noqa: F811
) -> None:
    """The binding rides the tenant's transaction: a write after it fails
    (a service account whose subject is taken) and neither stays."""
    repo = SqlProvisioningRepository(async_sessionmaker(provisioner_engine, expire_on_commit=False))
    taken = f"svc-{uuid.uuid4().hex}"
    first = NewServiceAccount(uuid.uuid4(), uuid.uuid4(), taken, "A", ("member",))
    clash = NewServiceAccount(uuid.uuid4(), uuid.uuid4(), taken, "B", ("member",))
    tenant_id = uuid.uuid4()
    with pytest.raises(IntegrityError):
        await repo.create_tenant(
            tenant_id=tenant_id,
            workspace_id=uuid.uuid4(),
            entitlement_id=uuid.uuid4(),
            slug=_slug("fail"),
            name="Fail",
            plan_id="basic",
            service_accounts=(first, clash),
            served_by=uuid.uuid4(),
            served_audit_id=uuid.uuid4(),
            occurred_at=SystemClock().now(),
        )
    assert await _bound(admin) is None
    assert await _set_audits(admin, tenant_id) == []


async def test_two_companies_created_at_once_bind_one(
    unbound: None,
    admin: AsyncEngine,
    provisioner_engine: AsyncEngine,  # noqa: F811
) -> None:
    service = _service(provisioner_engine)
    created = await asyncio.gather(
        *(
            service.create_tenant(_ctx(), slug=_slug("race"), name="Race", plan_id="basic")
            for _ in range(4)
        )
    )
    served = await _bound(admin)
    assert served in {ServedWorkspace(c.tenant_id, c.workspace_id) for c in created}
    audits = [a for c in created for a in await _set_audits(admin, c.tenant_id)]
    assert len(audits) == 1


# ------------------------------------------------------ an operator's switch --


async def test_an_operator_switches_to_another_company_s_main_workspace(
    admin: AsyncEngine,
    provisioner_engine: AsyncEngine,  # noqa: F811
) -> None:
    service = _service(provisioner_engine)
    before = await _bound(admin)
    target = await service.create_tenant(_ctx(), slug=_slug("to"), name="To", plan_id="basic")
    context = _ctx()
    try:
        served = await service.serve_tenant(context, tenant_id=target.tenant_id)
        assert served == ServedWorkspace(target.tenant_id, target.workspace_id)
        assert await _bound(admin) == served
        (audit,) = await _set_audits(admin, target.tenant_id)
        assert audit.actor_id == context.principal_id
        assert before is not None
        assert audit.details["previous_tenant_id"] == str(before.tenant_id)
    finally:
        async with admin.connect() as conn:
            await conn.execute(sa.text("DELETE FROM platform.served_workspace"))
            await conn.execute(sa.text(BIND_A_SEED_TENANT))


async def test_a_switch_is_refused_for_a_company_that_cannot_be_served(
    admin: AsyncEngine,
    provisioner_engine: AsyncEngine,  # noqa: F811
) -> None:
    service = _service(provisioner_engine)
    before = await _bound(admin)
    with pytest.raises(NotFoundError):
        await service.serve_tenant(_ctx(), tenant_id=uuid.uuid4())
    locked = await service.create_tenant(_ctx(), slug=_slug("lk"), name="Lk", plan_id="basic")
    await service.set_tenant_status(_ctx(), tenant_id=locked.tenant_id, status="locked")
    with pytest.raises(ConflictError):
        await service.serve_tenant(_ctx(), tenant_id=locked.tenant_id)
    # A company with no workspace named `main`.
    nomain = await service.create_tenant(_ctx(), slug=_slug("nm"), name="Nm", plan_id="basic")
    async with admin.connect() as conn:
        await conn.execute(
            sa.text("UPDATE platform.workspaces SET slug = 'other' WHERE id = :w"),
            {"w": nomain.workspace_id},
        )
    with pytest.raises(NotFoundError):
        await service.serve_tenant(_ctx(), tenant_id=nomain.tenant_id)
    assert await _bound(admin) == before


async def test_the_served_company_is_not_offboarded(
    admin: AsyncEngine,
    provisioner_engine: AsyncEngine,  # noqa: F811
) -> None:
    served = await _bound(admin)
    assert served is not None
    with pytest.raises(ConflictError):
        await _service(provisioner_engine).initiate_offboarding(_ctx(), tenant_id=served.tenant_id)
    async with admin.connect() as conn:
        status = await conn.scalar(
            sa.text("SELECT status FROM platform.tenants WHERE id = :t"), {"t": served.tenant_id}
        )
    assert status == "active"


# ------------------------------------------- the pair `.env` still names --


async def test_a_named_pair_is_recorded_once_by_a_non_person(
    unbound: None,
    admin: AsyncEngine,
    provisioner_engine: AsyncEngine,  # noqa: F811
) -> None:
    service = _service(provisioner_engine)
    named = await service.create_tenant(_ctx(), slug=_slug("env"), name="Env", plan_id="basic")
    async with admin.connect() as conn:
        # The create bound it; the customer site's case is a row nobody wrote yet.
        await conn.execute(sa.text("DELETE FROM platform.served_workspace"))
    seed = SqlServedWorkspaceSeed(
        async_sessionmaker(provisioner_engine, expire_on_commit=False),
        clock=SystemClock(),
        ids=Uuid4Generator(),
    )
    pair = ServedWorkspace(named.tenant_id, named.workspace_id)
    assert await seed.seed(pair) == pair
    other = await service.create_tenant(_ctx(), slug=_slug("en2"), name="En2", plan_id="basic")
    # Recorded already: a second pair is not recorded, the first is answered.
    assert await seed.seed(ServedWorkspace(other.tenant_id, other.workspace_id)) == pair
    seeder = system_actor(SEED_ACTOR).value
    (audit,) = [a for a in await _set_audits(admin, named.tenant_id) if a.actor_id == seeder]
    assert audit.details["from"] == "env"


async def test_a_named_pair_of_no_workspace_of_its_company_is_not_recorded(
    unbound: None,
    admin: AsyncEngine,
    provisioner_engine: AsyncEngine,  # noqa: F811
) -> None:
    service = _service(provisioner_engine)
    one = await service.create_tenant(_ctx(), slug=_slug("a"), name="A", plan_id="basic")
    two = await service.create_tenant(_ctx(), slug=_slug("b"), name="B", plan_id="basic")
    async with admin.connect() as conn:
        await conn.execute(sa.text("DELETE FROM platform.served_workspace"))
    seed = SqlServedWorkspaceSeed(
        async_sessionmaker(provisioner_engine, expire_on_commit=False),
        clock=SystemClock(),
        ids=Uuid4Generator(),
    )
    assert await seed.seed(ServedWorkspace(one.tenant_id, two.workspace_id)) is None
    assert await _bound(admin) is None
