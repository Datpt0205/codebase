"""Integration: a permission set given for a time (migration 192ddc1e66ff, option A).

Real Postgres, the service and repository as `dw_app`, the lookups that build
an access context and "who holds X" with a fixed clock. What these hold:

- a grant gives its set's scopes only inside its dates, and never once
  revoked: before, after (the end is exclusive) and revoked give nothing, to
  the access context, to "who holds X" and to the screen's own list;
- separation of duties counts a grant as held: the database refuses one that
  would join a rule's two sides with the grantee's roles, and refuses a role
  change that would join them with a grant, while an ended or revoked grant
  blocks nothing;
- another tenant's grants are never read, revoked or written into, asserted
  on empty results; another workspace of the same tenant reads none either;
- the window's bound in the table is `MAX_GRANT_SPAN`; a grant is revoked
  once and otherwise never changes; a removed membership takes its grants;
- every grant and revocation writes its audit row in the same transaction.

The tenants, people, roles, sets and rule are this file's own, per test.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from pg_harness import DatabaseUrls
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from dw_kernel.errors import ConflictError, NotFoundError
from dw_kernel.ports import FixedClock, Uuid4Generator
from dw_platform.adapters.persistence import tables
from dw_platform.adapters.persistence.identity_provisioning import SqlIdentityBootstrap
from dw_platform.adapters.persistence.integrity import constraint_of
from dw_platform.adapters.persistence.membership_grants import SqlMembershipGrantsRepository
from dw_platform.adapters.persistence.membership_lookup import SqlMembershipLookup
from dw_platform.adapters.persistence.scope_holders import SqlScopeHolders
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.membership_admin import MEMBERS_READ, MEMBERS_WRITE
from dw_platform.application.membership_grants import (
    GRANTED_ACTION,
    REVOKED_ACTION,
    GrantForATime,
    MembershipGrantsService,
)
from dw_platform.domain.membership_grant import MAX_GRANT_SPAN

pytestmark = pytest.mark.integration

REASON = "Chị An nghỉ phép, Bình duyệt thay"
ISSUER = "https://issuer.test/realms/dw"


@dataclass(frozen=True)
class _Identity:
    subject: str
    email: str | None = None
    issuer: str = ISSUER
    name: str | None = None
    auth_methods: frozenset[str] = frozenset()
    acr: str | None = None


@dataclass(frozen=True)
class World:
    suffix: str
    tenant: uuid.UUID
    workspace: uuid.UUID
    other_workspace: uuid.UUID
    other_tenant: uuid.UUID
    other_tenant_workspace: uuid.UUID
    admin: uuid.UUID
    grantee: uuid.UUID
    away: uuid.UUID
    stranger: uuid.UUID  # a member of the other tenant only
    approve_set: str
    approve_scope: str
    price_set: str
    admin_role: str
    plain_role: str
    rule: str

    def admin_context(self, *, tenant: uuid.UUID | None = None) -> AccessContext:
        other = tenant is not None and tenant != self.tenant
        return AccessContext(
            tenant_id=tenant or self.tenant,
            workspace_id=self.other_tenant_workspace if other else self.workspace,
            principal_id=self.stranger if other else self.admin,
            roles=frozenset({"member_admin"}),
            scopes=frozenset({MEMBERS_READ, MEMBERS_WRITE}),
            plan_id="professional",
        )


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


async def _tenant(conn: AsyncConnection, *workspaces: uuid.UUID) -> uuid.UUID:
    tenant = uuid.uuid4()
    await conn.execute(
        sa.insert(tables.tenants).values(id=tenant, slug=f"t-{tenant.hex[:10]}", name="T")
    )
    for index, workspace in enumerate(workspaces):
        await conn.execute(
            sa.insert(tables.workspaces).values(
                id=workspace, tenant_id=tenant, slug=f"ws{index}", name=f"WS {index}"
            )
        )
    await conn.execute(
        sa.insert(tables.entitlements).values(
            id=uuid.uuid4(), tenant_id=tenant, plan_id="professional"
        )
    )
    return tenant


async def _person(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    workspace: uuid.UUID,
    name: str,
    roles: list[str],
) -> uuid.UUID:
    user_id = uuid.uuid4()
    await conn.execute(
        sa.insert(tables.users).values(id=user_id, subject=f"test|{user_id}", display_name=name)
    )
    await conn.execute(
        sa.insert(tables.memberships).values(
            id=uuid.uuid4(),
            tenant_id=tenant,
            workspace_id=workspace,
            user_id=user_id,
            role_keys=roles,
        )
    )
    return user_id


@pytest.fixture
async def world(migrator: AsyncEngine) -> AsyncIterator[World]:
    sfx = uuid.uuid4().hex[:10]
    approve_scope = f"test.{sfx}.approve"
    admin_scope, price_scope = f"test.{sfx}.admin", f"test.{sfx}.price"
    names = {
        "approve_set": f"test_approve_{sfx}",
        "price_set": f"test_price_{sfx}",
        "admin_role": f"test_admin_{sfx}",
        "plain_role": f"test_plain_{sfx}",
        "rule": f"sod_test_grant_{sfx}",
    }
    workspace, other_workspace, other_tenant_ws = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    async with migrator.begin() as conn:
        await conn.execute(
            sa.insert(tables.roles),
            [
                {"key": names["admin_role"], "name": "admin", "scopes": [admin_scope]},
                {"key": names["plain_role"], "name": "plain", "scopes": [f"test.{sfx}.read"]},
            ],
        )
        await conn.execute(
            sa.insert(tables.permission_sets),
            [
                {"key": names["approve_set"], "name": "Duyệt thay", "scopes": [approve_scope]},
                {"key": names["price_set"], "name": "Xem giá", "scopes": [price_scope]},
            ],
        )
        await conn.execute(
            sa.insert(tables.sod_rules).values(
                key=names["rule"],
                description="who administers members does not read prices",
                left_scopes=[admin_scope],
                right_scopes=[price_scope],
                waivable=False,
            )
        )
        tenant = await _tenant(conn, workspace, other_workspace)
        other_tenant = await _tenant(conn, other_tenant_ws)
        plain = [names["plain_role"]]
        made = World(
            suffix=sfx,
            tenant=tenant,
            workspace=workspace,
            other_workspace=other_workspace,
            other_tenant=other_tenant,
            other_tenant_workspace=other_tenant_ws,
            admin=await _person(conn, tenant, workspace, "Quản trị", plain),
            grantee=await _person(conn, tenant, workspace, "Bình", plain),
            away=await _person(conn, tenant, workspace, "An", plain),
            stranger=await _person(conn, other_tenant, other_tenant_ws, "Người lạ", plain),
            approve_scope=approve_scope,
            **names,
        )
    yield made
    async with migrator.begin() as conn:
        # The tenants stay, as other files' do; the shared catalogue does not.
        await conn.execute(
            sa.delete(tables.membership_grants).where(
                tables.membership_grants.c.tenant_id.in_([made.tenant, made.other_tenant])
            )
        )
        await conn.execute(sa.delete(tables.sod_rules).where(tables.sod_rules.c.key == made.rule))
        await conn.execute(
            sa.delete(tables.permission_sets).where(
                tables.permission_sets.c.key.in_([made.approve_set, made.price_set])
            )
        )
        await conn.execute(
            sa.delete(tables.roles).where(
                tables.roles.c.key.in_([made.admin_role, made.plain_role])
            )
        )


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def _service(app: AsyncEngine, clock: FixedClock) -> MembershipGrantsService:
    return MembershipGrantsService(
        SqlMembershipGrantsRepository(async_sessionmaker(app, expire_on_commit=False)),
        ScopeAuthorizationService(),
        clock,
        Uuid4Generator(),
    )


async def _give(
    app: AsyncEngine,
    world: World,
    *,
    start: datetime,
    until: datetime,
    key: str | None = None,
    clock: FixedClock | None = None,
) -> uuid.UUID:
    return await _service(app, clock or FixedClock(_now())).grant(
        world.admin_context(),
        GrantForATime(
            user_id=world.grantee,
            permission_set_key=key or world.approve_set,
            valid_from=start,
            valid_until=until,
            reason=REASON,
            on_behalf_of=world.away,
        ),
    )


async def _scopes_at(app: AsyncEngine, world: World, at: datetime) -> tuple[set[str], set[str]]:
    lookup = SqlMembershipLookup(async_sessionmaker(app, expire_on_commit=False), FixedClock(at))
    access = await lookup.find_member_access(world.grantee, world.tenant, world.workspace)
    assert access is not None
    return set(access.scopes), set(access.delegated_scopes)


# ---- in force by date ---------------------------------------------------


async def test_a_grant_gives_its_scopes_only_inside_its_dates(
    app: AsyncEngine, world: World
) -> None:
    start = _now() + timedelta(days=1)
    until = start + timedelta(days=2)
    await _give(app, world, start=start, until=until)

    for at, held in (
        (start - timedelta(microseconds=1), False),
        (start, True),
        (until - timedelta(microseconds=1), True),
        (until, False),
        (until + timedelta(days=30), False),
    ):
        scopes, delegated = await _scopes_at(app, world, at)
        assert (world.approve_scope in scopes) is held, at
        assert (world.approve_scope in delegated) is held, at

    holders = SqlScopeHolders(async_sessionmaker(app, expire_on_commit=False), FixedClock(start))
    wanted = frozenset({world.approve_scope})
    assert await holders.holding(world.tenant, world.workspace, wanted) == [world.grantee]
    assert await holders.holds(world.tenant, world.workspace, world.grantee, world.approve_scope)
    late = SqlScopeHolders(async_sessionmaker(app, expire_on_commit=False), FixedClock(until))
    assert await late.holding(world.tenant, world.workspace, wanted) == []


async def test_a_revoked_grant_gives_nothing_and_is_audited(
    app: AsyncEngine, migrator: AsyncEngine, world: World
) -> None:
    start = _now()
    until = start + timedelta(days=5)
    grant_id = await _give(app, world, start=start, until=until)
    inside = start + timedelta(days=1)
    assert world.approve_scope in (await _scopes_at(app, world, inside))[0]

    await _service(app, FixedClock(inside)).revoke(world.admin_context(), grant_id)

    assert world.approve_scope not in (await _scopes_at(app, world, inside))[0]
    async with migrator.connect() as conn:
        actions = (
            await conn.scalars(
                sa.select(tables.audit_events.c.action).where(
                    tables.audit_events.c.tenant_id == world.tenant,
                    tables.audit_events.c.resource_id == str(grant_id),
                )
            )
        ).all()
    assert sorted(actions) == sorted([GRANTED_ACTION, REVOKED_ACTION])
    with pytest.raises(NotFoundError):
        await _service(app, FixedClock(inside)).revoke(world.admin_context(), grant_id)


async def test_a_role_the_member_already_holds_is_not_delegated(
    app: AsyncEngine, migrator: AsyncEngine, world: World
) -> None:
    """A scope held on one's own standing stays one's own when a grant
    carries it too: only what the grant alone gives is delegated."""
    async with migrator.begin() as conn:
        await conn.execute(
            sa.update(tables.memberships)
            .where(tables.memberships.c.user_id == world.grantee)
            .values(permission_set_keys=[world.approve_set])
        )
    start = _now()
    await _give(app, world, start=start, until=start + timedelta(days=1))
    scopes, delegated = await _scopes_at(app, world, start + timedelta(hours=1))
    assert world.approve_scope in scopes
    assert world.approve_scope not in delegated


async def test_the_screen_is_told_the_scopes_a_grant_gives(app: AsyncEngine, world: World) -> None:
    start = _now() + timedelta(days=1)
    await _give(app, world, start=start, until=start + timedelta(days=1))

    async def scopes_on_screen(at: datetime) -> tuple[str, ...]:
        view = await SqlIdentityBootstrap(
            session_factory=async_sessionmaker(app, expire_on_commit=False),
            default_tenant_id=world.tenant,
            default_workspace_id=world.workspace,
            clock=FixedClock(at),
        ).bootstrap(_Identity(subject=f"test|{world.grantee}"))
        (membership,) = view.memberships
        return membership.scopes

    assert world.approve_scope not in await scopes_on_screen(start - timedelta(hours=1))
    assert world.approve_scope in await scopes_on_screen(start + timedelta(hours=1))


# ---- separation of duties --------------------------------------------------


async def test_a_grant_that_joins_both_sides_of_a_rule_is_refused(
    app: AsyncEngine, migrator: AsyncEngine, world: World
) -> None:
    async with migrator.begin() as conn:
        await conn.execute(
            sa.update(tables.memberships)
            .where(tables.memberships.c.user_id == world.grantee)
            .values(role_keys=[world.admin_role])
        )
    start = _now() + timedelta(days=3)  # not begun yet: it will be held
    with pytest.raises(ConflictError) as refused:
        await _give(app, world, start=start, until=start + timedelta(days=1), key=world.price_set)
    assert refused.value.details["rule"] == world.rule
    async with migrator.connect() as conn:
        left = await conn.scalar(
            sa.select(sa.func.count())
            .select_from(tables.membership_grants)
            .where(tables.membership_grants.c.user_id == world.grantee)
        )
    assert left == 0


async def test_a_role_that_joins_a_grant_across_a_rule_is_refused(
    app: AsyncEngine, migrator: AsyncEngine, world: World
) -> None:
    start = _now()
    await _give(app, world, start=start, until=start + timedelta(days=1), key=world.price_set)
    with pytest.raises(IntegrityError) as refused:
        async with migrator.begin() as conn:
            await conn.execute(
                sa.update(tables.memberships)
                .where(tables.memberships.c.user_id == world.grantee)
                .values(role_keys=[world.admin_role])
            )
    assert constraint_of(refused.value) == world.rule


async def test_an_ended_or_revoked_grant_blocks_no_role(
    app: AsyncEngine, migrator: AsyncEngine, world: World
) -> None:
    now = _now()
    ended = now - timedelta(days=1)
    async with migrator.begin() as conn:
        await conn.execute(
            sa.insert(tables.membership_grants).values(
                id=uuid.uuid4(),
                tenant_id=world.tenant,
                workspace_id=world.workspace,
                user_id=world.grantee,
                permission_set_key=world.price_set,
                valid_from=ended - timedelta(days=2),
                valid_until=ended,
                reason=REASON,
                granted_by=world.admin,
            )
        )
    revoked = await _give(app, world, start=now, until=now + timedelta(days=1), key=world.price_set)
    await _service(app, FixedClock(now)).revoke(world.admin_context(), revoked)

    async with migrator.begin() as conn:
        await conn.execute(
            sa.update(tables.memberships)
            .where(tables.memberships.c.user_id == world.grantee)
            .values(role_keys=[world.admin_role])
        )


# ---- tenant and workspace isolation ----------------------------------------


async def test_another_tenant_never_reads_revokes_or_writes_a_grant(
    app: AsyncEngine, migrator: AsyncEngine, world: World
) -> None:
    start = _now()
    grant_id = await _give(app, world, start=start, until=start + timedelta(days=1))
    outsider = world.admin_context(tenant=world.other_tenant)
    service = _service(app, FixedClock(start))

    assert await service.list_grants(outsider) == []
    with pytest.raises(NotFoundError):
        await service.revoke(outsider, grant_id)
    with pytest.raises(NotFoundError):
        # Tenant A's member, written under tenant B: no such member there.
        await service.grant(
            outsider,
            GrantForATime(
                user_id=world.grantee,
                permission_set_key=world.approve_set,
                valid_from=start,
                valid_until=start + timedelta(days=1),
                reason=REASON,
            ),
        )

    for tenant_id, workspace_id, scope in (
        (world.other_tenant, world.other_tenant_workspace, ""),
        (world.other_tenant, world.other_tenant_workspace, "tenant"),
        (world.tenant, world.other_workspace, ""),
    ):
        async with app.begin() as conn:
            await conn.execute(
                sa.text(
                    "SELECT set_config('app.tenant_id', :t, true),"
                    " set_config('app.workspace_id', :w, true),"
                    " set_config('app.workspace_scope', :s, true)"
                ),
                {"t": str(tenant_id), "w": str(workspace_id), "s": scope},
            )
            seen = (await conn.execute(sa.select(tables.membership_grants.c.id))).all()
        assert seen == [], (tenant_id, workspace_id, scope)

    async with migrator.connect() as conn:
        still_open = await conn.scalar(
            sa.select(tables.membership_grants.c.revoked_at).where(
                tables.membership_grants.c.id == grant_id
            )
        )
    assert still_open is None

    # The tenant's own read sees it: the empty answers above are RLS, not an
    # empty table.
    assert [view.grant.id for view in await service.list_grants(world.admin_context())] == [
        grant_id
    ]


async def test_another_tenants_grant_never_reaches_a_lookup(
    app: AsyncEngine, migrator: AsyncEngine, world: World
) -> None:
    """A row naming tenant B's member in tenant A cannot exist (the
    membership key), so B's lookup reads only B's grants: none."""
    start = _now()
    await _give(app, world, start=start, until=start + timedelta(days=1))
    lookup = SqlMembershipLookup(
        async_sessionmaker(app, expire_on_commit=False), FixedClock(start + timedelta(hours=1))
    )
    access = await lookup.find_member_access(
        world.stranger, world.other_tenant, world.other_tenant_workspace
    )
    assert access is not None
    assert world.approve_scope not in access.scopes
    assert access.delegated_scopes == frozenset()


# ---- the row's own rules -----------------------------------------------------


async def test_the_tables_window_bound_is_the_domains(migrator: AsyncEngine, world: World) -> None:
    start = _now()

    async def insert(span: timedelta) -> None:
        async with migrator.begin() as conn:
            await conn.execute(
                sa.insert(tables.membership_grants).values(
                    id=uuid.uuid4(),
                    tenant_id=world.tenant,
                    workspace_id=world.workspace,
                    user_id=world.grantee,
                    permission_set_key=world.approve_set,
                    valid_from=start,
                    valid_until=start + span,
                    reason=REASON,
                    granted_by=world.admin,
                )
            )

    await insert(MAX_GRANT_SPAN)
    for refused_span in (MAX_GRANT_SPAN + timedelta(seconds=1), timedelta(0)):
        with pytest.raises(IntegrityError) as refused:
            await insert(refused_span)
        assert constraint_of(refused.value) == "ck_membership_grants_window"


async def test_a_grant_is_revoked_once_and_otherwise_never_changes(
    app: AsyncEngine, migrator: AsyncEngine, world: World
) -> None:
    start = _now()
    grant_id = await _give(app, world, start=start, until=start + timedelta(days=1))
    grants = tables.membership_grants
    for change in (
        {"reason": "khác"},
        {"valid_until": start + timedelta(days=2)},
        {"user_id": world.away},
        # Revoking and rewriting in one statement is still a rewrite.
        {"reason": "khác", "revoked_at": start, "revoked_by": world.away},
    ):
        with pytest.raises(IntegrityError) as refused:
            async with migrator.begin() as conn:
                await conn.execute(sa.update(grants).where(grants.c.id == grant_id).values(change))
        assert constraint_of(refused.value) == "ck_membership_grants_revoke_only", change

    await _service(app, FixedClock(start)).revoke(world.admin_context(), grant_id)
    with pytest.raises(IntegrityError) as again:
        async with migrator.begin() as conn:
            await conn.execute(
                sa.update(grants)
                .where(grants.c.id == grant_id)
                .values(revoked_at=sa.func.now(), revoked_by=world.away)
            )
    assert constraint_of(again.value) == "ck_membership_grants_revoke_only"


async def test_nobody_grants_to_themselves(app: AsyncEngine, world: World) -> None:
    start = _now()
    with pytest.raises(IntegrityError) as refused:
        async with app.begin() as conn:
            await conn.execute(
                sa.text(
                    "SELECT set_config('app.tenant_id', :t, true),"
                    " set_config('app.workspace_id', :w, true)"
                ),
                {"t": str(world.tenant), "w": str(world.workspace)},
            )
            await conn.execute(
                sa.insert(tables.membership_grants).values(
                    id=uuid.uuid4(),
                    tenant_id=world.tenant,
                    workspace_id=world.workspace,
                    user_id=world.grantee,
                    permission_set_key=world.approve_set,
                    valid_from=start,
                    valid_until=start + timedelta(days=1),
                    reason=REASON,
                    granted_by=world.grantee,
                )
            )
    assert constraint_of(refused.value) == "ck_membership_grants_not_self"


async def test_a_removed_membership_takes_its_grants(
    app: AsyncEngine, migrator: AsyncEngine, world: World
) -> None:
    start = _now()
    await _give(app, world, start=start, until=start + timedelta(days=1))
    async with migrator.begin() as conn:
        await conn.execute(
            sa.delete(tables.memberships).where(tables.memberships.c.user_id == world.grantee)
        )
        left = await conn.scalar(
            sa.select(sa.func.count())
            .select_from(tables.membership_grants)
            .where(tables.membership_grants.c.user_id == world.grantee)
        )
    assert left == 0
