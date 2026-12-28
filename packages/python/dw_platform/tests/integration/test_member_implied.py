"""Integration: "Nhân viên" is implied by every role, on PostgreSQL.

A membership holding any role holds `member`'s scopes, read from its catalogue
row; one holding no role holds nothing more than it holds. Asked through the
real lookup (`SqlMembershipLookup`, which builds every request's access
context) and the real holders query (`SqlScopeHolders`), which share
`effective_scopes`, so both answers are checked against each other too. The
roles a picker hides (`platform.roles.assignable`, 93533350e5b9) still
resolve for whoever already holds them.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

import pytest
import sqlalchemy as sa
from pg_harness import DatabaseUrls
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from dw_platform.adapters.persistence.admin_console_repo import SqlAdminConsoleRepository
from dw_platform.adapters.persistence.membership_lookup import SqlMembershipLookup
from dw_platform.adapters.persistence.scope_holders import SqlScopeHolders

pytestmark = pytest.mark.integration


@dataclass(frozen=True)
class World:
    tenant: uuid.UUID
    workspace: uuid.UUID
    pic: uuid.UUID  # sales_pic only: no "Nhân viên" granted beside it
    viewer: uuid.UUID  # sales_viewer only
    hidden: uuid.UUID  # approver only, a role the picker no longer offers
    set_only: uuid.UUID  # no role, one permission set
    nobody: uuid.UUID  # a membership holding nothing

    @property
    def people(self) -> tuple[uuid.UUID, ...]:
        return (self.pic, self.viewer, self.hidden, self.set_only, self.nobody)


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


@pytest.fixture
async def world(migrator: AsyncEngine) -> World:
    w = World(*(uuid.uuid4() for _ in range(7)))
    tag = uuid.uuid4().hex[:10]
    async with migrator.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO platform.tenants (id, slug, name, status)"
                " VALUES (:id, :slug, :slug, 'active')"
            ),
            {"id": w.tenant, "slug": f"mi-{tag}"},
        )
        await conn.execute(
            sa.text(
                "INSERT INTO platform.entitlements (id, tenant_id, plan_id)"
                " VALUES (:id, :t, 'basic')"
            ),
            {"id": uuid.uuid4(), "t": w.tenant},
        )
        await conn.execute(
            sa.text(
                "INSERT INTO platform.workspaces (id, tenant_id, slug, name)"
                " VALUES (:id, :t, 'main', 'main')"
            ),
            {"id": w.workspace, "t": w.tenant},
        )
        for user, roles, sets in (
            (w.pic, '["sales_pic"]', "[]"),
            (w.viewer, '["sales_viewer"]', "[]"),
            (w.hidden, '["approver"]', "[]"),
            (w.set_only, "[]", '["sales_rules_editor"]'),
            (w.nobody, "[]", "[]"),
        ):
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.users (id, subject, display_name)"
                    " VALUES (:id, :sub, 'Probe')"
                ),
                {"id": user, "sub": f"mi-{user}"},
            )
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.memberships"
                    " (id, tenant_id, workspace_id, user_id, role_keys, permission_set_keys)"
                    " VALUES (:id, :t, :ws, :u, CAST(:r AS jsonb), CAST(:p AS jsonb))"
                ),
                {
                    "id": uuid.uuid4(),
                    "t": w.tenant,
                    "ws": w.workspace,
                    "u": user,
                    "r": roles,
                    "p": sets,
                },
            )
    return w


async def _catalogue(engine: AsyncEngine, table: str) -> dict[str, frozenset[str]]:
    async with engine.connect() as conn:
        rows = (await conn.execute(sa.text(f"SELECT key, scopes FROM platform.{table}"))).all()
    return {row.key: frozenset(row.scopes) for row in rows}


async def _scopes(app: AsyncEngine, world: World, user: uuid.UUID) -> frozenset[str] | None:
    lookup = SqlMembershipLookup(async_sessionmaker(app, expire_on_commit=False))
    access = await lookup.find_member_access(user, world.tenant, world.workspace)
    return None if access is None else access.scopes


async def test_a_pic_holding_only_their_dw_role_holds_what_member_gives_and_nothing_more(
    app: AsyncEngine, world: World
) -> None:
    roles = await _catalogue(app, "roles")
    member = roles["member"]
    assert "approvals.read" in member  # what opens /approvals

    assert await _scopes(app, world, world.pic) == roles["sales_pic"] | member
    viewer = await _scopes(app, world, world.viewer)
    assert viewer == roles["sales_viewer"] | member
    # Member decides nothing: a viewer reads the approvals, never decides one.
    assert viewer is not None
    assert "approvals.read" in viewer
    assert not {"approvals.decide", "approvals.pending"} & viewer


async def test_no_role_implies_nothing(app: AsyncEngine, world: World) -> None:
    sets = await _catalogue(app, "permission_sets")
    assert await _scopes(app, world, world.nobody) == frozenset()
    assert await _scopes(app, world, world.set_only) == sets["sales_rules_editor"]


async def test_a_role_the_picker_hides_still_resolves(app: AsyncEngine, world: World) -> None:
    roles = await _catalogue(app, "roles")
    assert await _scopes(app, world, world.hidden) == roles["approver"] | roles["member"]


async def test_who_holds_a_scope_agrees_with_the_access_context(
    app: AsyncEngine, world: World
) -> None:
    holders = SqlScopeHolders(async_sessionmaker(app, expire_on_commit=False))
    readers = await holders.holding(world.tenant, world.workspace, frozenset({"approvals.read"}))
    assert set(readers) == {world.pic, world.viewer, world.hidden}
    for person in world.people:
        assert await holders.scopes_of(world.tenant, world.workspace, person) == (
            await _scopes(app, world, person)
        ), person


async def test_the_picker_offers_no_hidden_role(app: AsyncEngine) -> None:
    listed = await SqlAdminConsoleRepository(
        async_sessionmaker(app, expire_on_commit=False)
    ).list_roles()
    hidden = {
        "member",
        "approver",
        "manager",
        "director",
        "executive",
        "sales_dw1",
        "purchasing_dw2",
        # The deleted `dw_purchasing` context's, unassignable since 273e53e813f1.
        "purchasing_buyer",
        "purchasing_viewer",
        "purchasing_head",
        "purchasing_requester",
        # The lanes' service accounts, which no person is offered (their migrations).
        "fsodw2nvl_lane",
        "fsodw2ccdc_lane",
    }
    # Still listed, so a member holding one reads by its name; not offered.
    assert hidden <= {r.key for r in listed}
    assert {r.key for r in listed if not r.assignable} == hidden
    offered = {r.key for r in listed if r.assignable}
    assert {"sales_pic", "sales_head", "sales_viewer", "purchasing_pic", "org_admin"} <= offered


async def test_no_separation_of_duty_rule_names_a_scope_member_gives(app: AsyncEngine) -> None:
    """The database's separation-of-duty functions resolve scopes from the
    keys a membership names and do not imply `member`: a rule on a
    scope `member` carries would be blind to everyone holding it implied.
    This makes such a rule fail here instead of quietly."""
    member = (await _catalogue(app, "roles"))["member"]
    async with app.connect() as conn:
        rules = (
            await conn.execute(
                sa.text("SELECT key, left_scopes, right_scopes FROM platform.sod_rules")
            )
        ).all()
    assert rules
    assert [r.key for r in rules if (set(r.left_scopes) | set(r.right_scopes)) & member] == []
