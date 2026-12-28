"""Integration: an Org Admin grants and revokes membership, under RLS.

The vertical slice of ADR-001's "admin adds membership": a person signs in
(default-deny, no access), an Org Admin grants them a business role in their
tenant, and it takes. The three rails are exercised — scope, tenant, and the
no-escalation rule — plus the audit trail every change leaves.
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

from dw_kernel.errors import ConflictError, NotFoundError, PermissionDeniedError
from dw_kernel.ports import SystemClock, Uuid4Generator
from dw_platform.adapters.persistence import tables
from dw_platform.adapters.persistence.identity_provisioning import SqlIdentityBootstrap
from dw_platform.adapters.persistence.membership_admin import SqlMembershipAdminRepository
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.membership_admin import (
    MEMBERS_READ,
    MEMBERS_WRITE,
    GrantMembership,
    GrantMembershipHandler,
    RevokeMembership,
    RevokeMembershipHandler,
)
from dw_platform.testing.seed_env import seed_test_env

pytestmark = pytest.mark.integration

# Seeded tenant-alpha / its workspace (uuid5, matches dw_platform.testing.seed_env).
ALPHA = uuid.UUID("d6b43d0e-c3c6-5dbc-bc08-150621bd9a5d")
ALPHA_WS = uuid.UUID("64764894-718d-5558-ba17-9a2949214063")
ORG_ADMIN_SCOPES = frozenset({MEMBERS_READ, MEMBERS_WRITE, "directory.read"})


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


@dataclass(frozen=True)
class _Identity:
    subject: str
    email: str | None
    issuer: str = "https://issuer.test/realms/dw"
    name: str | None = None
    auth_methods: frozenset[str] = frozenset()
    acr: str | None = None


def _admin_context(tenant: uuid.UUID = ALPHA, workspace: uuid.UUID = ALPHA_WS) -> AccessContext:
    return AccessContext(
        tenant_id=tenant,
        workspace_id=workspace,
        principal_id=uuid.uuid4(),
        roles=frozenset({"org_admin"}),
        scopes=ORG_ADMIN_SCOPES,
        plan_id="professional",
    )


async def _sign_in(engine: AsyncEngine, email: str) -> uuid.UUID:
    """A first login: identity created, default-deny (no membership)."""
    bootstrap = SqlIdentityBootstrap(
        session_factory=async_sessionmaker(engine, expire_on_commit=False),
        default_tenant_id=ALPHA,
        default_workspace_id=ALPHA_WS,
    )
    view = await bootstrap.bootstrap(_Identity(subject=f"sub-{uuid.uuid4()}", email=email))
    assert view.memberships == ()
    return view.principal_id


def _handlers(engine: AsyncEngine) -> tuple[GrantMembershipHandler, RevokeMembershipHandler]:
    repo = SqlMembershipAdminRepository(async_sessionmaker(engine, expire_on_commit=False))
    authz = ScopeAuthorizationService()
    grant = GrantMembershipHandler(repo, authz, SystemClock(), Uuid4Generator())
    revoke = RevokeMembershipHandler(repo, authz, SystemClock(), Uuid4Generator())
    return grant, revoke


async def _audit_actions(engine: AsyncEngine, resource_id: uuid.UUID) -> list[str]:
    """Membership audit rows for one target user, oldest first."""
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        await session.execute(
            sa.text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(ALPHA)}
        )
        rows = (
            await session.execute(
                sa.select(tables.audit_events.c.action)
                .where(
                    tables.audit_events.c.resource_type == "membership",
                    tables.audit_events.c.resource_id == str(resource_id),
                )
                .order_by(tables.audit_events.c.occurred_at)
            )
        ).all()
    return [r.action for r in rows]


async def _memberships_of(
    engine: AsyncEngine, user_id: uuid.UUID
) -> list[tuple[uuid.UUID, list[str]]]:
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        await session.execute(
            sa.text("SELECT set_config('app.principal_id', :p, true)"), {"p": str(user_id)}
        )
        rows = (
            await session.execute(
                sa.select(tables.memberships.c.tenant_id, tables.memberships.c.role_keys).where(
                    tables.memberships.c.user_id == user_id
                )
            )
        ).all()
    return [(r.tenant_id, r.role_keys) for r in rows]


async def test_org_admin_grants_a_business_role_and_it_is_audited(app_engine: AsyncEngine) -> None:
    user_id = await _sign_in(app_engine, "newhire@fpt.com")
    grant, _revoke = _handlers(app_engine)

    ref = await grant.handle(
        _admin_context(),
        GrantMembership(
            email="newhire@fpt.com", workspace_id=ALPHA_WS, role_keys=frozenset({"member"})
        ),
    )

    assert ref.user_id == user_id
    assert await _memberships_of(app_engine, user_id) == [(ALPHA, ["member"])]
    assert await _audit_actions(app_engine, user_id) == ["platform.membership.grant"]


async def test_a_plain_member_cannot_grant(app_engine: AsyncEngine) -> None:
    await _sign_in(app_engine, "target@fpt.com")
    grant, _revoke = _handlers(app_engine)
    not_admin = AccessContext(
        tenant_id=ALPHA,
        workspace_id=ALPHA_WS,
        principal_id=uuid.uuid4(),
        roles=frozenset({"member"}),
        scopes=frozenset({"crm.account.read"}),
        plan_id="professional",
    )

    with pytest.raises(PermissionDeniedError):
        await grant.handle(
            not_admin,
            GrantMembership(
                email="target@fpt.com", workspace_id=ALPHA_WS, role_keys=frozenset({"member"})
            ),
        )


async def test_org_admin_cannot_mint_an_administrative_role(app_engine: AsyncEngine) -> None:
    """No escalation: an Org Admin may not hand out platform_admin/org_admin."""
    await _sign_in(app_engine, "crony@fpt.com")
    grant, _revoke = _handlers(app_engine)

    for elevated in ("platform_admin", "org_admin"):
        with pytest.raises(PermissionDeniedError, match="mới giao được"):
            await grant.handle(
                _admin_context(),
                GrantMembership(
                    email="crony@fpt.com",
                    workspace_id=ALPHA_WS,
                    role_keys=frozenset({elevated}),
                ),
            )


async def test_grant_into_another_tenants_workspace_is_refused(
    app_engine: AsyncEngine, migrator_engine: AsyncEngine
) -> None:
    """Tenant rail: an admin of alpha cannot place someone in beta's workspace."""
    user_id = await _sign_in(app_engine, "outsider@fpt.com")
    beta, beta_ws = uuid.uuid4(), uuid.uuid4()
    async with migrator_engine.begin() as conn:
        await conn.execute(
            sa.insert(tables.tenants).values(id=beta, slug=f"beta-{beta.hex[:8]}", name="BETA")
        )
        await conn.execute(
            sa.insert(tables.workspaces).values(
                id=beta_ws, tenant_id=beta, slug="beta-sales", name="Sales"
            )
        )
    grant, _revoke = _handlers(app_engine)

    with pytest.raises(NotFoundError, match="workspace"):
        await grant.handle(
            _admin_context(),  # admin of alpha
            GrantMembership(
                email="outsider@fpt.com", workspace_id=beta_ws, role_keys=frozenset({"member"})
            ),
        )
    assert await _memberships_of(app_engine, user_id) == []


async def test_revoke_removes_access(app_engine: AsyncEngine) -> None:
    user_id = await _sign_in(app_engine, "leaver@fpt.com")
    grant, revoke = _handlers(app_engine)
    await grant.handle(
        _admin_context(),
        GrantMembership(
            email="leaver@fpt.com", workspace_id=ALPHA_WS, role_keys=frozenset({"member"})
        ),
    )

    await revoke.handle(_admin_context(), RevokeMembership(user_id=user_id, workspace_id=ALPHA_WS))

    assert await _memberships_of(app_engine, user_id) == []
    assert await _audit_actions(app_engine, user_id) == [
        "platform.membership.grant",
        "platform.membership.revoke",
    ]


def _platform_admin_context() -> AccessContext:
    return AccessContext(
        tenant_id=ALPHA,
        workspace_id=ALPHA_WS,
        principal_id=uuid.uuid4(),
        roles=frozenset({"platform_admin"}),
        scopes=ORG_ADMIN_SCOPES,
        plan_id="professional",
    )


async def test_org_admin_removes_no_other_admin_and_a_platform_admin_does(
    app_engine: AsyncEngine,
) -> None:
    """The revoke rail, read from the database: the target's own
    membership in this workspace says it is an administrator."""
    user_id = await _sign_in(app_engine, "colleague-admin@fpt.com")
    grant, revoke = _handlers(app_engine)
    await grant.handle(
        _platform_admin_context(),
        GrantMembership(
            email="colleague-admin@fpt.com",
            workspace_id=ALPHA_WS,
            role_keys=frozenset({"org_admin"}),
        ),
    )

    with pytest.raises(PermissionDeniedError, match="gỡ được một quản trị viên"):
        await revoke.handle(
            _admin_context(), RevokeMembership(user_id=user_id, workspace_id=ALPHA_WS)
        )
    assert await _memberships_of(app_engine, user_id) != []

    await revoke.handle(
        _platform_admin_context(), RevokeMembership(user_id=user_id, workspace_id=ALPHA_WS)
    )
    assert await _memberships_of(app_engine, user_id) == []


async def test_a_service_account_is_removed_by_a_platform_admin_only(
    app_engine: AsyncEngine, migrator_engine: AsyncEngine
) -> None:
    """An account an automated lane acts as (`service|` subject) holds a
    business role, and still only a platform admin removes it."""
    user_id = uuid.uuid4()
    async with migrator_engine.begin() as conn:
        await conn.execute(
            sa.insert(tables.users).values(
                id=user_id, subject=f"service|test-lane|{ALPHA}", display_name="Lane"
            )
        )
        await conn.execute(
            sa.insert(tables.memberships).values(
                id=uuid.uuid4(),
                tenant_id=ALPHA,
                workspace_id=ALPHA_WS,
                user_id=user_id,
                role_keys=["member"],
                department="",
            )
        )
    _grant, revoke = _handlers(app_engine)

    with pytest.raises(PermissionDeniedError, match="tài khoản dịch vụ"):
        await revoke.handle(
            _admin_context(), RevokeMembership(user_id=user_id, workspace_id=ALPHA_WS)
        )
    await revoke.handle(
        _platform_admin_context(), RevokeMembership(user_id=user_id, workspace_id=ALPHA_WS)
    )
    assert await _memberships_of(app_engine, user_id) == []


async def test_a_membership_in_another_tenant_reads_as_none(
    app_engine: AsyncEngine, migrator_engine: AsyncEngine
) -> None:
    """Tenant rail on the read the revoke checks first: an admin of another
    tenant finds no membership of alpha's, and removes nothing."""
    user_id = await _sign_in(app_engine, "alpha-only@fpt.com")
    grant, revoke = _handlers(app_engine)
    await grant.handle(
        _admin_context(),
        GrantMembership(
            email="alpha-only@fpt.com", workspace_id=ALPHA_WS, role_keys=frozenset({"member"})
        ),
    )
    beta, beta_ws = uuid.uuid4(), uuid.uuid4()
    async with migrator_engine.begin() as conn:
        await conn.execute(
            sa.insert(tables.tenants).values(id=beta, slug=f"beta-{beta.hex[:8]}", name="BETA")
        )
        await conn.execute(
            sa.insert(tables.workspaces).values(
                id=beta_ws, tenant_id=beta, slug="beta-sales", name="Sales"
            )
        )

    with pytest.raises(NotFoundError):
        await revoke.handle(
            _admin_context(beta, beta_ws), RevokeMembership(user_id=user_id, workspace_id=ALPHA_WS)
        )
    assert await _memberships_of(app_engine, user_id) != []


# ---- work roles on an administrator ---------------------------
# Measured at the customer site: the company's admin could not give themselves
# "Trưởng bộ phận". A grant by anyone but a Platform Admin keeps every
# administrative role held in the workspace, accepts one re-stated, adds none.
# Separation of duties still holds after it: sales_head (and sales_pic) carry
# sales.price.read, which no member admin holds without the tenant's waiver, so these tests use
# sales_viewer as the work role.


async def _roles_in(engine: AsyncEngine, user_id: uuid.UUID) -> set[str]:
    [(tenant, roles)] = await _memberships_of(engine, user_id)
    assert tenant == ALPHA
    return set(roles)


async def _an_admin(engine: AsyncEngine, email: str) -> uuid.UUID:
    user_id = await _sign_in(engine, email)
    grant, _revoke = _handlers(engine)
    await grant.handle(
        _platform_admin_context(),
        GrantMembership(email=email, workspace_id=ALPHA_WS, role_keys=frozenset({"org_admin"})),
    )
    return user_id


async def test_an_org_admin_gives_themselves_a_work_role_and_stays_admin(
    app_engine: AsyncEngine,
) -> None:
    me = await _an_admin(app_engine, "self-admin@fpt.com")
    grant, _revoke = _handlers(app_engine)
    myself = _admin_context().model_copy(update={"principal_id": me})

    await grant.handle(
        myself,
        GrantMembership(
            email="self-admin@fpt.com",
            workspace_id=ALPHA_WS,
            role_keys=frozenset({"org_admin", "sales_viewer"}),
        ),
    )
    assert await _roles_in(app_engine, me) == {"org_admin", "sales_viewer"}

    # Left out of the next save, the admin role is still kept.
    await grant.handle(
        myself,
        GrantMembership(
            email="self-admin@fpt.com", workspace_id=ALPHA_WS, role_keys=frozenset({"member"})
        ),
    )
    assert await _roles_in(app_engine, me) == {"org_admin", "member"}

    # The rail no longer stops "Trưởng bộ phận"; separation of duties
    # does, in the database, and nothing is written or audited.
    with pytest.raises(ConflictError) as refused:
        await grant.handle(
            myself,
            GrantMembership(
                email="self-admin@fpt.com",
                workspace_id=ALPHA_WS,
                role_keys=frozenset({"org_admin", "sales_head"}),
            ),
        )
    assert refused.value.details["rule"] == "sod_sales_price_vs_member_admin"
    assert await _roles_in(app_engine, me) == {"org_admin", "member"}
    assert await _audit_actions(app_engine, me) == ["platform.membership.grant"] * 3


async def test_an_org_admin_changes_another_admins_work_roles_and_not_their_admin_role(
    app_engine: AsyncEngine,
) -> None:
    colleague = await _an_admin(app_engine, "other-admin@fpt.com")
    grant, _revoke = _handlers(app_engine)

    await grant.handle(
        _admin_context(),
        GrantMembership(
            email="other-admin@fpt.com",
            workspace_id=ALPHA_WS,
            role_keys=frozenset({"org_admin", "sales_viewer"}),
        ),
    )
    assert await _roles_in(app_engine, colleague) == {"org_admin", "sales_viewer"}

    await grant.handle(
        _admin_context(),
        GrantMembership(
            email="other-admin@fpt.com", workspace_id=ALPHA_WS, role_keys=frozenset({"member"})
        ),
    )
    assert await _roles_in(app_engine, colleague) == {"org_admin", "member"}

    # Holding org_admin is not holding platform_admin.
    with pytest.raises(PermissionDeniedError, match="mới giao được"):
        await grant.handle(
            _admin_context(),
            GrantMembership(
                email="other-admin@fpt.com",
                workspace_id=ALPHA_WS,
                role_keys=frozenset({"org_admin", "platform_admin"}),
            ),
        )
    assert await _roles_in(app_engine, colleague) == {"org_admin", "member"}

    # A Platform Admin's grant is written as asked: the admin role goes.
    await grant.handle(
        _platform_admin_context(),
        GrantMembership(
            email="other-admin@fpt.com", workspace_id=ALPHA_WS, role_keys=frozenset({"member"})
        ),
    )
    assert await _roles_in(app_engine, colleague) == {"member"}


async def test_an_admin_role_held_in_one_tenant_is_not_held_in_another(
    app_engine: AsyncEngine, migrator_engine: AsyncEngine
) -> None:
    """What counts as held is read under the caller's tenant: beta's admin
    re-stating the org_admin a person holds in alpha is minting one in beta."""
    user_id = await _an_admin(app_engine, "alpha-admin@fpt.com")
    beta, beta_ws = uuid.uuid4(), uuid.uuid4()
    async with migrator_engine.begin() as conn:
        await conn.execute(
            sa.insert(tables.tenants).values(id=beta, slug=f"beta-{beta.hex[:8]}", name="BETA")
        )
        await conn.execute(
            sa.insert(tables.workspaces).values(
                id=beta_ws, tenant_id=beta, slug="beta-sales", name="Sales"
            )
        )
    grant, _revoke = _handlers(app_engine)

    with pytest.raises(PermissionDeniedError, match="mới giao được"):
        await grant.handle(
            _admin_context(beta, beta_ws),
            GrantMembership(
                email="alpha-admin@fpt.com",
                workspace_id=beta_ws,
                role_keys=frozenset({"org_admin", "member"}),
            ),
        )
    # Nor does beta's admin reach alpha's workspace.
    with pytest.raises(NotFoundError, match="workspace"):
        await grant.handle(
            _admin_context(beta, beta_ws),
            GrantMembership(
                email="alpha-admin@fpt.com", workspace_id=ALPHA_WS, role_keys=frozenset({"member"})
            ),
        )
    assert await _memberships_of(app_engine, user_id) == [(ALPHA, ["org_admin"])]


async def test_a_service_accounts_roles_are_changed_by_a_platform_admin_only(
    app_engine: AsyncEngine, migrator_engine: AsyncEngine
) -> None:
    user_id = uuid.uuid4()
    async with migrator_engine.begin() as conn:
        await conn.execute(
            sa.insert(tables.users).values(
                id=user_id,
                subject=f"service|grant-lane|{ALPHA}",
                display_name="Lane",
                email="grant-lane@fpt.com",
            )
        )
        await conn.execute(
            sa.insert(tables.memberships).values(
                id=uuid.uuid4(),
                tenant_id=ALPHA,
                workspace_id=ALPHA_WS,
                user_id=user_id,
                role_keys=["member"],
                department="",
            )
        )
    grant, _revoke = _handlers(app_engine)
    asked = GrantMembership(
        email="grant-lane@fpt.com", workspace_id=ALPHA_WS, role_keys=frozenset({"sales_viewer"})
    )

    with pytest.raises(PermissionDeniedError, match="tài khoản dịch vụ"):
        await grant.handle(_admin_context(), asked)
    assert await _memberships_of(app_engine, user_id) == [(ALPHA, ["member"])]
    assert await _audit_actions(app_engine, user_id) == []

    await grant.handle(_platform_admin_context(), asked)
    assert await _memberships_of(app_engine, user_id) == [(ALPHA, ["sales_viewer"])]
