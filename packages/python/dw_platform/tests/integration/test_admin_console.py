"""Integration: the Org Admin console — workspaces, roles, tenant settings.

Same rails as membership admin: an entry point needs a ``platform.*`` scope a
plain member lacks, and every write is bounded to the caller's tenant by RLS. The
cross-tenant test is the one that matters: an admin of one company must never see
or touch another's workspaces.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa
from pg_harness import DatabaseUrls
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from dw_kernel.errors import ConflictError, DomainError, NotFoundError, PermissionDeniedError
from dw_kernel.ports import SystemClock, Uuid4Generator
from dw_platform.adapters.persistence import tables
from dw_platform.adapters.persistence.admin_console_repo import SqlAdminConsoleRepository
from dw_platform.adapters.persistence.identity_provisioning import SqlIdentityBootstrap
from dw_platform.adapters.persistence.membership_lookup import SqlMembershipLookup
from dw_platform.adapters.persistence.scope_holders import SqlScopeHolders
from dw_platform.application.access_context import AccessContext
from dw_platform.application.admin_console import (
    AdminConsoleService,
    ArchiveWorkspace,
    CreateWorkspace,
    RenameWorkspace,
    RestoreWorkspace,
    UpdateTenantSettings,
)
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.identity import SERVICE_SUBJECT_PREFIX
from dw_platform.testing.seed_env import seed_test_env

pytestmark = pytest.mark.integration

ALPHA = uuid.UUID("d6b43d0e-c3c6-5dbc-bc08-150621bd9a5d")
ALPHA_WS = uuid.UUID("64764894-718d-5558-ba17-9a2949214063")
ADMIN_SCOPES = frozenset(
    {
        "platform.members.read",
        "platform.workspaces.write",
        "platform.roles.read",
        "platform.tenant.settings.write",
    }
)


@pytest.fixture
async def app_engine(db_urls: DatabaseUrls) -> AsyncIterator[AsyncEngine]:
    await seed_test_env(db_urls.migrator)
    engine = create_async_engine(db_urls.app, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def migrator_engine(db_urls: DatabaseUrls) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(db_urls.migrator, poolclass=NullPool)
    yield engine
    await engine.dispose()


def _admin(tenant: uuid.UUID = ALPHA, workspace: uuid.UUID = ALPHA_WS) -> AccessContext:
    return AccessContext(
        tenant_id=tenant,
        workspace_id=workspace,
        principal_id=uuid.uuid4(),
        roles=frozenset({"org_admin"}),
        scopes=ADMIN_SCOPES,
        plan_id="professional",
    )


def _service(engine: AsyncEngine) -> AdminConsoleService:
    repo = SqlAdminConsoleRepository(async_sessionmaker(engine, expire_on_commit=False))
    return AdminConsoleService(repo, ScopeAuthorizationService(), SystemClock(), Uuid4Generator())


async def _new_tenant(migrator: AsyncEngine, slug: str) -> tuple[uuid.UUID, uuid.UUID]:
    tenant_id, workspace_id = uuid.uuid4(), uuid.uuid4()
    async with migrator.begin() as conn:
        await conn.execute(
            sa.insert(tables.tenants).values(id=tenant_id, slug=slug, name=slug.upper())
        )
        await conn.execute(
            sa.insert(tables.workspaces).values(
                id=workspace_id, tenant_id=tenant_id, slug="main", name="Main"
            )
        )
    return tenant_id, workspace_id


async def test_workspace_create_list_rename_archive(app_engine: AsyncEngine) -> None:
    svc = _service(app_engine)

    created = await svc.create_workspace(
        _admin(), CreateWorkspace(name="Miền Bắc", slug="mien-bac")
    )
    assert created.slug == "mien-bac"

    listed = await svc.list_workspaces(_admin())
    mine = next(w for w in listed if w.workspace_id == created.workspace_id)
    assert mine.name == "Miền Bắc"
    assert mine.member_count == 0  # brand new, nobody in it yet
    assert mine.archived is False

    renamed = await svc.rename_workspace(
        _admin(), RenameWorkspace(workspace_id=created.workspace_id, name="Miền Bắc 2")
    )
    assert renamed.name == "Miền Bắc 2"

    await svc.archive_workspace(_admin(), ArchiveWorkspace(workspace_id=created.workspace_id))
    after = next(
        w for w in await svc.list_workspaces(_admin()) if w.workspace_id == created.workspace_id
    )
    assert after.archived is True  # archived, not deleted — the row survives


async def test_an_archived_workspace_lets_nobody_in_and_is_nobodys_to_tell(
    app_engine: AsyncEngine, migrator_engine: AsyncEngine
) -> None:
    """NT-02.09: every reader of a membership says so, not the page alone."""
    svc, factory = _service(app_engine), async_sessionmaker(app_engine, expire_on_commit=False)
    made = await svc.create_workspace(_admin(), CreateWorkspace(name="Tạm", slug="tam"))
    async with migrator_engine.begin() as conn:
        user_id, subject = (
            await conn.execute(
                sa.select(tables.users.c.id, tables.users.c.subject)
                .join(tables.memberships, tables.memberships.c.user_id == tables.users.c.id)
                .where(
                    tables.memberships.c.workspace_id == ALPHA_WS,
                    ~tables.users.c.subject.startswith(SERVICE_SUBJECT_PREFIX),
                )
                .limit(1)
            )
        ).one()
        await conn.execute(
            sa.insert(tables.memberships).values(
                id=uuid.uuid4(),
                tenant_id=ALPHA,
                workspace_id=made.workspace_id,
                user_id=user_id,
                role_keys=["member"],
                department="general",
            )
        )
        scopes = await conn.scalar(
            sa.select(tables.roles.c.scopes).where(tables.roles.c.key == "member")
        )
    lookup, holders = SqlMembershipLookup(factory), SqlScopeHolders(factory)
    sign_in = SqlIdentityBootstrap(factory, ALPHA, ALPHA_WS)
    person: Any = SimpleNamespace(subject=subject, issuer="test", email=None)

    async def seen(workspace: uuid.UUID) -> tuple[bool, bool, bool, bool]:
        me = await sign_in.bootstrap(person)
        return (
            await lookup.find_access(subject, "any", ALPHA, workspace) is not None,
            await lookup.find_member_access(user_id, ALPHA, workspace) is not None,
            user_id in await holders.holding(ALPHA, workspace, frozenset(scopes or ())),
            workspace in {m.workspace_id for m in me.memberships},
        )

    assert await seen(made.workspace_id) == (True, True, True, True)
    await svc.archive_workspace(_admin(), ArchiveWorkspace(workspace_id=made.workspace_id))
    assert await seen(made.workspace_id) == (False, False, False, False)
    # The others stay open.
    assert await seen(ALPHA_WS) == (True, True, True, True)
    # Brought back, its people are in it again with the rights they held; once.
    await svc.restore_workspace(_admin(), RestoreWorkspace(workspace_id=made.workspace_id))
    assert await seen(made.workspace_id) == (True, True, True, True)
    with pytest.raises(NotFoundError):
        await svc.restore_workspace(_admin(), RestoreWorkspace(workspace_id=made.workspace_id))


async def test_the_workspace_an_admin_stands_in_is_never_archived(
    app_engine: AsyncEngine,
) -> None:
    svc = _service(app_engine)
    with pytest.raises(ConflictError):
        await svc.archive_workspace(_admin(), ArchiveWorkspace(workspace_id=ALPHA_WS))
    here = next(w for w in await svc.list_workspaces(_admin()) if w.workspace_id == ALPHA_WS)
    assert here.archived is False


async def test_a_slug_is_unique_within_the_tenant(app_engine: AsyncEngine) -> None:
    svc = _service(app_engine)
    await svc.create_workspace(_admin(), CreateWorkspace(name="Team A", slug="dup-team"))
    with pytest.raises(ConflictError):
        await svc.create_workspace(_admin(), CreateWorkspace(name="Team B", slug="dup-team"))


async def test_workspaces_never_cross_tenants(
    app_engine: AsyncEngine, migrator_engine: AsyncEngine
) -> None:
    """The rail that matters: an admin of one tenant neither sees nor renames a
    workspace in another, even given its id."""
    beta, beta_ws = await _new_tenant(migrator_engine, f"beta-{uuid.uuid4().hex[:8]}")
    svc = _service(app_engine)

    alpha_ws = await svc.create_workspace(
        _admin(), CreateWorkspace(name="Alpha team", slug="a-team")
    )
    beta_admin = _admin(tenant=beta, workspace=beta_ws)
    beta_ws2 = await svc.create_workspace(
        beta_admin, CreateWorkspace(name="Beta team", slug="b-team")
    )

    alpha_ids = {w.workspace_id for w in await svc.list_workspaces(_admin())}
    beta_ids = {w.workspace_id for w in await svc.list_workspaces(beta_admin)}
    assert alpha_ws.workspace_id in alpha_ids and beta_ws2.workspace_id not in alpha_ids
    assert beta_ws2.workspace_id in beta_ids and alpha_ws.workspace_id not in beta_ids

    # Nor brings one of Alpha's back: it reads as absent too.
    await svc.archive_workspace(_admin(), ArchiveWorkspace(workspace_id=alpha_ws.workspace_id))
    with pytest.raises(NotFoundError):
        await svc.restore_workspace(
            beta_admin, RestoreWorkspace(workspace_id=alpha_ws.workspace_id)
        )

    # Beta's admin cannot rename Alpha's workspace even by id — it reads as absent.
    with pytest.raises(NotFoundError):
        await svc.rename_workspace(
            beta_admin, RenameWorkspace(workspace_id=alpha_ws.workspace_id, name="hijacked")
        )


async def test_a_plain_member_cannot_manage_workspaces(app_engine: AsyncEngine) -> None:
    svc = _service(app_engine)
    member = AccessContext(
        tenant_id=ALPHA,
        workspace_id=ALPHA_WS,
        principal_id=uuid.uuid4(),
        roles=frozenset({"member"}),
        scopes=frozenset({"crm.account.read"}),
        plan_id="professional",
    )
    with pytest.raises(PermissionDeniedError):
        await svc.create_workspace(member, CreateWorkspace(name="Nope", slug="nope"))
    with pytest.raises(PermissionDeniedError):
        await svc.archive_workspace(member, ArchiveWorkspace(workspace_id=uuid.uuid4()))
    with pytest.raises(PermissionDeniedError):
        await svc.restore_workspace(member, RestoreWorkspace(workspace_id=uuid.uuid4()))


async def test_roles_read_lists_the_catalog(app_engine: AsyncEngine) -> None:
    svc = _service(app_engine)
    roles = {r.key: r for r in await svc.list_roles(_admin())}
    assert "org_admin" in roles
    assert "platform.members.write" in roles["org_admin"].scopes
    assert "member" in roles and "knowledge.read" in roles["member"].scopes


async def test_only_admins_and_heads_write_the_company_knowledge(app_engine: AsyncEngine) -> None:
    """ "tri thức thì nên để admin và các trưởng bộ phận push".
    `member` is implied by every role, so a `knowledge.write` left on it would
    hand every case owner the upload (migrations c507e60f10d8, 2b5a9c3d77fa)."""
    roles = await _service(app_engine).list_roles(_admin())
    writers = {role.key for role in roles if "knowledge.write" in role.scopes}
    assert writers == {"org_admin", "sales_head", "purchasing_head"}


async def test_tenant_settings_get_and_update(app_engine: AsyncEngine) -> None:
    svc = _service(app_engine)
    before = await svc.get_tenant_settings(_admin())
    assert before.slug == "tenant-alpha"

    updated = await svc.update_tenant_settings(
        _admin(),
        UpdateTenantSettings(name="Alpha Corp", timezone="Asia/Ho_Chi_Minh", locale="vi-VN"),
    )
    assert updated.name == "Alpha Corp"
    assert updated.timezone == "Asia/Ho_Chi_Minh"
    assert updated.locale == "vi-VN"

    again = await svc.get_tenant_settings(_admin())
    assert again.name == "Alpha Corp" and again.locale == "vi-VN"


@pytest.fixture
async def ceiling_reset(migrator_engine: AsyncEngine) -> AsyncIterator[None]:
    """Put tenant ALPHA's ceiling back to its default around a test.

    The test database lives for the whole session and ALPHA is shared by every
    module. A test that set the ceiling and left it leaked into the next module
    that read the default — measured: `test_permission_sets` saw A1 because
    `test_admin_console` ran first and set it, green alone and red together.
    """

    async def _reset() -> None:
        async with migrator_engine.begin() as conn:
            await conn.execute(
                sa.update(tables.tenants)
                .where(tables.tenants.c.id == ALPHA)
                .values(max_autonomy_level="A4")
            )

    await _reset()
    yield
    await _reset()


# ---------------------------------------------------------- autonomy ceiling --
#
# The one control a tenant has over how much its workers do unasked. It can only
# lower a worker's declared level (the runtime takes the more restrictive of the
# two); what is checked here is that an admin can set it, that nobody else can,
# that a value nobody can read never gets in, and that setting it is on the record.


async def test_a_tenant_admin_can_lower_the_autonomy_ceiling(
    app_engine: AsyncEngine, ceiling_reset: None
) -> None:
    svc = _service(app_engine)
    assert (await svc.get_tenant_settings(_admin())).max_autonomy_level == "A4"

    updated = await svc.update_tenant_settings(
        _admin(), UpdateTenantSettings(max_autonomy_level="A1")
    )

    assert updated.max_autonomy_level == "A1"
    assert (await svc.get_tenant_settings(_admin())).max_autonomy_level == "A1"


async def test_changing_the_ceiling_is_on_the_audit_trail(
    app_engine: AsyncEngine, ceiling_reset: None
) -> None:
    """How much a tenant lets its workers do without asking is exactly what an audit
    trail is for. The setting this is modelled on, `record_visibility`, is left out
    of its own audit event; this one is not."""
    await _service(app_engine).update_tenant_settings(
        _admin(), UpdateTenantSettings(max_autonomy_level="A1")
    )

    async with app_engine.begin() as conn:
        await conn.execute(
            sa.text("SELECT set_config('app.tenant_id', :tenant, true)"), {"tenant": str(ALPHA)}
        )
        details = (
            await conn.execute(
                sa.text(
                    "SELECT details FROM platform.audit_events"
                    " WHERE action = 'platform.tenant.settings.update'"
                    " ORDER BY occurred_at DESC LIMIT 1"
                )
            )
        ).scalar_one()
    assert details["max_autonomy_level"] == "A1"


async def test_an_unknown_level_is_refused_before_it_reaches_the_database(
    app_engine: AsyncEngine, ceiling_reset: None
) -> None:
    with pytest.raises(DomainError, match="Mức tự chủ tối đa"):
        await _service(app_engine).update_tenant_settings(
            _admin(), UpdateTenantSettings(max_autonomy_level="A9")
        )


async def test_a_plain_member_cannot_change_the_ceiling(
    app_engine: AsyncEngine, ceiling_reset: None
) -> None:
    """Otherwise the control is worthless: whoever the ceiling holds back could lift it."""
    member = AccessContext(
        tenant_id=ALPHA,
        workspace_id=ALPHA_WS,
        principal_id=uuid.uuid4(),
        roles=frozenset({"member"}),
        scopes=frozenset({"crm.account.read"}),
        plan_id="professional",
    )

    with pytest.raises(PermissionDeniedError):
        await _service(app_engine).update_tenant_settings(
            member, UpdateTenantSettings(max_autonomy_level="A4")
        )
