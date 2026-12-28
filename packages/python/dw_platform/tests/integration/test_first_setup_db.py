"""Integration: the setup code and the first operator's claim, on PostgreSQL.

The code is issued as the migrator (as ``scripts/setup_code.py`` does) and
claimed as ``dw_provisioner`` (as the API does), so the grants of migration
c108a4a2a63b are what these run under. The session's database holds the seed's
demo operator; the fixture sets the operators aside for each test and puts
them back after, so no other file sees a change.
"""

# ruff: noqa: F811  (`provisioner_engine` is a fixture imported from test_provisioning)

from __future__ import annotations

import asyncio
import importlib.util
import uuid
from collections.abc import AsyncIterator

import pytest
import sqlalchemy as sa
from pg_harness import REPO_ROOT, DatabaseUrls
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from test_provisioning import provisioner_engine  # noqa: F401  (a fixture, used by name)

from dw_kernel.errors import ConflictError
from dw_kernel.ports import SystemClock, Uuid4Generator
from dw_platform.adapters.persistence import tables
from dw_platform.adapters.persistence.first_setup import SqlFirstSetupStore
from dw_platform.adapters.persistence.provisioning_repo import SqlProvisioningRepository
from dw_platform.application.first_setup import (
    ALREADY_SET_UP,
    CODE_REFUSED,
    FIRST_ACCOUNT_ACTION,
    FIRST_CLAIM_ACTION,
    FirstAccountService,
    FirstSetupService,
    issue_setup_code,
)
from dw_platform.application.provisioning import ProvisioningService
from dw_platform.domain.audit import system_actor
from dw_platform.testing.login_accounts import MemoryLoginAccounts

pytestmark = pytest.mark.integration


@pytest.fixture
async def migrator(
    db_urls: DatabaseUrls, provisioner_engine: AsyncEngine
) -> AsyncIterator[AsyncEngine]:
    """The migrator, with no operator and no code for the test's duration.

    After ``provisioner_engine``, whose seed adds the demo operator back."""
    engine = create_async_engine(db_urls.migrator, poolclass=NullPool)
    async with engine.begin() as conn:
        kept = (await conn.execute(sa.select(tables.platform_operators))).mappings().all()
        await conn.execute(sa.delete(tables.platform_operators))
        await conn.execute(sa.delete(tables.setup_code))
    try:
        yield engine
    finally:
        async with engine.begin() as conn:
            await conn.execute(sa.delete(tables.platform_operators))
            await conn.execute(sa.delete(tables.setup_code))
            if kept:
                await conn.execute(sa.insert(tables.platform_operators), [dict(r) for r in kept])
        await engine.dispose()


def _store(engine: AsyncEngine) -> SqlFirstSetupStore:
    return SqlFirstSetupStore(async_sessionmaker(engine, expire_on_commit=False))


def _service(engine: AsyncEngine) -> FirstSetupService:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    return FirstSetupService(
        store=_store(engine),
        companies=ProvisioningService(
            repo=SqlProvisioningRepository(sessions), clock=SystemClock(), ids=Uuid4Generator()
        ),
        clock=SystemClock(),
        ids=Uuid4Generator(),
    )


async def _person(migrator: AsyncEngine) -> uuid.UUID:
    """A signed-in person (a `platform.users` row), as identity bootstrap makes."""
    user_id = uuid.uuid4()
    async with migrator.begin() as conn:
        await conn.execute(
            sa.insert(tables.users).values(
                id=user_id, subject=f"test|{user_id}", display_name="Người thiết lập"
            )
        )
    return user_id


async def _code(migrator: AsyncEngine) -> str:
    issued = await issue_setup_code(_store(migrator))
    assert issued.code is not None
    return issued.code


async def _operators(migrator: AsyncEngine) -> list[uuid.UUID]:
    async with migrator.connect() as conn:
        return list(await conn.scalars(sa.select(tables.platform_operators.c.user_id)))


async def _has_code(migrator: AsyncEngine) -> bool:
    return await _store(migrator).has_code()


async def test_the_right_code_makes_the_first_operator_in_one_transaction(
    migrator: AsyncEngine, provisioner_engine: AsyncEngine
) -> None:
    person = await _person(migrator)
    code = await _code(migrator)
    service = _service(provisioner_engine)
    assert await service.needs_setup()

    await service.claim(
        principal_id=person, typed_code=code.lower().replace("-", " "), company_name="Minh Long"
    )

    assert await _operators(migrator) == [person]
    assert not await _has_code(migrator)
    assert not await service.needs_setup()
    async with migrator.connect() as conn:
        audit = (
            await conn.execute(
                sa.select(tables.provisioning_audit).where(
                    tables.provisioning_audit.c.target_id == str(person)
                )
            )
        ).one()
    assert (audit.actor_id, audit.action, audit.target_type) == (
        person,
        FIRST_CLAIM_ACTION,
        "operator",
    )


async def test_a_wrong_code_is_refused_and_the_code_survives(
    migrator: AsyncEngine, provisioner_engine: AsyncEngine
) -> None:
    person = await _person(migrator)
    await _code(migrator)

    with pytest.raises(ConflictError, match=CODE_REFUSED):
        await _service(provisioner_engine).claim(
            principal_id=person, typed_code="AAAA-AAAA-AAAA", company_name="Minh Long"
        )

    assert await _operators(migrator) == []
    assert await _has_code(migrator)  # the taken code was rolled back


async def test_no_code_is_refused_like_a_wrong_one(
    migrator: AsyncEngine, provisioner_engine: AsyncEngine
) -> None:
    person = await _person(migrator)
    with pytest.raises(ConflictError, match=CODE_REFUSED):
        await _service(provisioner_engine).claim(
            principal_id=person, typed_code="AAAA-AAAA-AAAA", company_name="Minh Long"
        )
    assert await _operators(migrator) == []


async def test_a_claim_when_an_operator_exists_is_refused(
    migrator: AsyncEngine, provisioner_engine: AsyncEngine
) -> None:
    first, second = await _person(migrator), await _person(migrator)
    code = await _code(migrator)
    async with migrator.begin() as conn:
        await conn.execute(sa.insert(tables.platform_operators).values(user_id=first))

    with pytest.raises(ConflictError, match=ALREADY_SET_UP):
        await _service(provisioner_engine).claim(
            principal_id=second, typed_code=code, company_name="Minh Long"
        )

    assert await _operators(migrator) == [first]
    # Issuing writes nothing once an operator exists.
    assert (await issue_setup_code(_store(migrator))).code is None


async def test_a_claim_waits_for_one_in_flight_and_is_then_refused(
    migrator: AsyncEngine, provisioner_engine: AsyncEngine
) -> None:
    """The first claim's transaction holds the code's row; the second waits on
    it, then finds the code gone and an operator in place."""
    alice, bob = await _person(migrator), await _person(migrator)
    code = await _code(migrator)
    store = _store(provisioner_engine)

    async with store.claiming() as tx:
        assert await tx.take_code_hash() is not None
        second = asyncio.create_task(
            _service(provisioner_engine).claim(
                principal_id=bob, typed_code=code, company_name="Minh Long"
            )
        )
        await asyncio.sleep(0.5)
        assert not second.done(), "the second claim did not wait for the first"
        await tx.make_first_operator(
            user_id=alice,
            note="first operator (setup code)",
            audit_id=uuid.uuid4(),
            action=FIRST_CLAIM_ACTION,
            occurred_at=SystemClock().now(),
        )

    with pytest.raises(ConflictError, match=ALREADY_SET_UP):
        await second
    assert await _operators(migrator) == [alice]


async def test_many_claims_at_once_make_exactly_one_operator(
    migrator: AsyncEngine, provisioner_engine: AsyncEngine
) -> None:
    people = [await _person(migrator) for _ in range(5)]
    code = await _code(migrator)
    service = _service(provisioner_engine)

    results = await asyncio.gather(
        *(service.claim(principal_id=p, typed_code=code, company_name="Minh Long") for p in people),
        return_exceptions=True,
    )

    assert sum(r is None for r in results) == 1
    assert all(isinstance(r, ConflictError) for r in results if r is not None)
    operators = await _operators(migrator)
    assert len(operators) == 1 and operators[0] in people


async def _tenant_count(migrator: AsyncEngine) -> int:
    async with migrator.connect() as conn:
        return int(await conn.scalar(sa.select(sa.func.count()).select_from(tables.tenants)) or 0)


async def test_where_a_company_exists_the_claim_makes_no_second_one(
    migrator: AsyncEngine, provisioner_engine: AsyncEngine
) -> None:
    """A stack set up before first setup made the company (here, the seed's):
    the claim makes the operator and no company, and grants the claimer no
    membership in any company that exists."""
    person = await _person(migrator)
    code = await _code(migrator)
    before = await _tenant_count(migrator)
    assert before > 0

    await _service(provisioner_engine).claim(
        principal_id=person, typed_code=code, company_name="Công ty thứ hai"
    )

    assert await _operators(migrator) == [person]
    assert await _tenant_count(migrator) == before
    async with migrator.connect() as conn:
        held = await conn.scalar(
            sa.select(sa.func.count())
            .select_from(tables.memberships)
            .where(tables.memberships.c.user_id == person)
        )
        named = await conn.scalar(
            sa.select(sa.func.count())
            .select_from(tables.tenants)
            .where(tables.tenants.c.name == "Công ty thứ hai")
        )
    assert (held, named) == (0, 0)


async def test_the_provisioner_can_neither_mint_nor_change_a_code(
    migrator: AsyncEngine, provisioner_engine: AsyncEngine
) -> None:
    with pytest.raises(ProgrammingError, match="permission denied"):
        await _store(provisioner_engine).replace_code("0" * 64)
    await _code(migrator)
    async with provisioner_engine.connect() as conn:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await conn.execute(sa.update(tables.setup_code).values(code_hash="0" * 64))


async def test_the_table_holds_one_well_formed_hash_at_most(migrator: AsyncEngine) -> None:
    async with migrator.connect() as conn:
        for values in ({"id": 2, "code_hash": "0" * 64}, {"id": 1, "code_hash": "0" * 63}):
            with pytest.raises(sa.exc.IntegrityError):
                async with conn.begin():
                    await conn.execute(sa.insert(tables.setup_code).values(**values))
        with pytest.raises(sa.exc.IntegrityError):
            async with conn.begin():
                await conn.execute(sa.insert(tables.setup_code).values(id=1, code_hash="G" * 64))


# ---- the first account (public /setup), as the provisioner ------------------


async def test_the_first_account_checks_the_code_as_the_provisioner_and_never_takes_it(
    migrator: AsyncEngine, provisioner_engine: AsyncEngine
) -> None:
    code = await _code(migrator)
    accounts = MemoryLoginAccounts()
    service = FirstAccountService(
        store=_store(provisioner_engine),
        accounts=accounts,
        clock=SystemClock(),
        ids=Uuid4Generator(),
    )
    email = f"first-{uuid.uuid4().hex[:8]}@site.example"

    await service.create(
        typed_code=code, display_name="Phạm Thị Lan", email=email, password="Chosen-Pw-123"
    )

    assert email in accounts.held
    assert await _has_code(migrator)
    async with migrator.connect() as conn:
        audit = (
            await conn.execute(
                sa.select(tables.provisioning_audit).where(
                    tables.provisioning_audit.c.target_id == email
                )
            )
        ).one()
    assert (audit.actor_id, audit.action, audit.target_type, audit.details) == (
        system_actor("first_setup").value,
        FIRST_ACCOUNT_ACTION,
        "login_account",
        {"actor": "system:first_setup"},
    )

    with pytest.raises(ConflictError, match=CODE_REFUSED):
        await service.create(
            typed_code="AAAA-AAAA-AAAA",
            display_name="Kẻ lạ",
            email=f"x-{uuid.uuid4().hex[:8]}@site.example",
            password="Chosen-Pw-123",
        )
    assert len(accounts.held) == 1


# ---- IT's fallback script withdraws the code ---------------------------------

_GRANT = importlib.util.spec_from_file_location(
    "grant_platform_operator", REPO_ROOT / "scripts" / "grant_platform_operator.py"
)
assert _GRANT is not None and _GRANT.loader is not None
grant_platform_operator = importlib.util.module_from_spec(_GRANT)
_GRANT.loader.exec_module(grant_platform_operator)


async def test_the_fallback_script_makes_the_operator_and_withdraws_the_code(
    migrator: AsyncEngine, db_urls: DatabaseUrls, capsys: pytest.CaptureFixture[str]
) -> None:
    person = await _person(migrator)
    email = f"it-{uuid.uuid4().hex[:8]}@site.example"
    async with migrator.begin() as conn:
        await conn.execute(
            sa.update(tables.users).where(tables.users.c.id == person).values(email=email)
        )
    await _code(migrator)

    status = await grant_platform_operator._run(db_urls.migrator, email, None)

    assert status == 0
    assert await _operators(migrator) == [person]
    assert not await _has_code(migrator)
    assert "Mã thiết lập DW đã được thu hồi" in capsys.readouterr().out


async def test_the_fallback_script_keeps_the_code_when_it_grants_nobody(
    migrator: AsyncEngine, db_urls: DatabaseUrls
) -> None:
    await _code(migrator)

    status = await grant_platform_operator._run(db_urls.migrator, "nobody@site.example", None)

    assert status == 1
    assert await _has_code(migrator)
