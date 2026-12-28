"""Integration: handing a pending approval over, on PostgreSQL as `dw_app`.

Two tenants, one workspace each. In tenant A, Rina raised an approval
stamped with a scope she, Khoa and Dung hold; Long holds `approvals.decide`
only. Tenant B's Mai holds both scopes there, and has her own approval. A
second approval of A's is already decided.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest
import sqlalchemy as sa
from pg_harness import DatabaseUrls
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from dw_kernel.errors import ConflictError, DomainError, NotFoundError
from dw_kernel.ids import TenantId, WorkspaceId
from dw_kernel.ports import SystemClock
from dw_platform.adapters.persistence.approval_notices import SqlApprovalFollowups
from dw_platform.adapters.persistence.membership_lookup import SqlMembershipLookup
from dw_platform.adapters.persistence.notifications import SqlNotificationRepository
from dw_platform.adapters.persistence.scope_holders import SqlScopeHolders
from dw_platform.adapters.persistence.uow import SqlPlatformUnitOfWorkFactory
from dw_platform.application.access_context import AccessContext
from dw_platform.application.approval_followups import APPROVAL_FOLLOWUPS_LANE
from dw_platform.application.approval_handover import NOMINATED_ACTION, ApprovalHandover
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.domain.approval import APPROVALS_DECIDE, ApprovalRequest
from dw_platform.domain.approval_followups import Stage
from dw_platform.domain.audit import lane_audit_event

pytestmark = pytest.mark.integration

STAMP = "probe.request.approve"
AUTHZ = ScopeAuthorizationService()


@dataclass(frozen=True)
class World:
    tenant_a: uuid.UUID
    ws_a: uuid.UUID
    tenant_b: uuid.UUID
    ws_b: uuid.UUID
    rina: uuid.UUID
    khoa: uuid.UUID
    dung: uuid.UUID
    long: uuid.UUID
    mai: uuid.UUID
    pending_a: uuid.UUID
    decided_a: uuid.UUID
    pending_b: uuid.UUID


class _Ids:
    def new_uuid(self) -> uuid.UUID:
        return uuid.uuid4()


class _EveryType:
    def hands_over(self, approval_type: str) -> bool:
        return True

    def judges_person(self, approval_type: str) -> bool:
        return False

    async def admits(self, request: ApprovalRequest, person: AccessContext) -> bool:
        return True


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


@pytest.fixture
def sessions(app_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(app_engine, expire_on_commit=False)


def _json(keys: list[str]) -> str:
    return "[" + ", ".join(f'"{k}"' for k in keys) + "]"


@pytest.fixture
async def world(migrator: AsyncEngine) -> World:
    tag = uuid.uuid4().hex[:10]
    decider, deciding = f"probe_decider_{tag}", f"probe_deciding_{tag}"
    w = World(*(uuid.uuid4() for _ in range(12)))
    async with migrator.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO platform.roles (key, name, scopes) VALUES"
                " (:d, 'Decider', CAST(:ds AS jsonb)), (:g, 'Deciding', CAST(:gs AS jsonb))"
            ),
            {
                "d": decider,
                "g": deciding,
                "ds": _json([APPROVALS_DECIDE, STAMP, "approvals.read"]),
                "gs": _json([APPROVALS_DECIDE, "approvals.read"]),
            },
        )
        for tenant, ws, slug in ((w.tenant_a, w.ws_a, "a"), (w.tenant_b, w.ws_b, "b")):
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.tenants (id, slug, name, status)"
                    " VALUES (:id, :slug, :slug, 'active')"
                ),
                {"id": tenant, "slug": f"ho-{slug}-{tag}"},
            )
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.workspaces (id, tenant_id, slug, name)"
                    " VALUES (:id, :t, 'main', 'main')"
                ),
                {"id": ws, "t": tenant},
            )
        names = {w.rina: "Rina", w.khoa: "Khoa", w.dung: "Dũng", w.long: "Long", w.mai: "Mai"}
        for user, name in names.items():
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.users (id, subject, display_name)"
                    " VALUES (:id, :sub, :name)"
                ),
                {"id": user, "sub": f"ho-{user}", "name": name},
            )
        for tenant, ws, user, role in (
            (w.tenant_a, w.ws_a, w.rina, decider),
            (w.tenant_a, w.ws_a, w.khoa, decider),
            (w.tenant_a, w.ws_a, w.dung, decider),
            (w.tenant_a, w.ws_a, w.long, deciding),
            (w.tenant_b, w.ws_b, w.mai, decider),
        ):
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.memberships (id, tenant_id, workspace_id, user_id,"
                    " role_keys, permission_set_keys)"
                    " VALUES (:id, :t, :ws, :u, CAST(:r AS jsonb), '[]')"
                ),
                {"id": uuid.uuid4(), "t": tenant, "ws": ws, "u": user, "r": _json([role])},
            )
        for approval, tenant, ws, requester, status in (
            (w.pending_a, w.tenant_a, w.ws_a, w.rina, "pending"),
            (w.decided_a, w.tenant_a, w.ws_a, w.rina, "approved"),
            (w.pending_b, w.tenant_b, w.ws_b, w.mai, "pending"),
        ):
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.approval_requests (id, tenant_id, workspace_id,"
                    " approval_type, requested_by, reason, payload, status, required_scope)"
                    " VALUES (:id, :t, :ws, 'probe.request', :r, 'Duyệt PR-0042',"
                    " '{\"makers\": []}', :status, :stamp)"
                ),
                {
                    "id": approval,
                    "t": tenant,
                    "ws": ws,
                    "r": requester,
                    "status": status,
                    "stamp": STAMP,
                },
            )
    return w


def _handover(sessions: async_sessionmaker[AsyncSession]) -> ApprovalHandover:
    return ApprovalHandover(
        uow_factory=SqlPlatformUnitOfWorkFactory(sessions),
        types=_EveryType(),
        holders=SqlScopeHolders(sessions),
        members=SqlMembershipLookup(sessions),
        people=SqlApprovalFollowups(sessions),
        notices=SqlNotificationRepository(sessions, push=False),
        clock=SystemClock(),
        ids=_Ids(),
    )


def _as(world: World, principal: uuid.UUID, tenant: str = "a") -> AccessContext:
    tenant_id, ws = (world.tenant_a, world.ws_a) if tenant == "a" else (world.tenant_b, world.ws_b)
    return AccessContext(
        tenant_id=tenant_id,
        workspace_id=ws,
        principal_id=principal,
        roles=frozenset({"approver"}),
        scopes=frozenset({APPROVALS_DECIDE, STAMP, "approvals.read"}),
        plan_id="professional",
    )


async def _row(migrator: AsyncEngine, approval: uuid.UUID) -> sa.Row[tuple[object, ...]]:
    async with migrator.connect() as conn:
        row = (
            await conn.execute(
                sa.text(
                    "SELECT nominee_id, version FROM platform.approval_requests WHERE id = :id"
                ),
                {"id": approval},
            )
        ).one()
    return row


async def test_a_decider_hands_it_over_audited_and_the_nominee_is_told(
    world: World, sessions: async_sessionmaker[AsyncSession], migrator: AsyncEngine
) -> None:
    await _handover(sessions).nominate(world.pending_a, world.dung, _as(world, world.khoa), AUTHZ)

    row = await _row(migrator, world.pending_a)
    assert row.nominee_id == world.dung and row.version == 1
    async with migrator.connect() as conn:
        audited = (
            await conn.execute(
                sa.text(
                    "SELECT actor_id, details FROM platform.audit_events"
                    " WHERE resource_id = :id AND action = :action"
                ),
                {"id": str(world.pending_a), "action": NOMINATED_ACTION},
            )
        ).one()
        told = (
            await conn.execute(
                sa.text(
                    "SELECT recipient_user_id, link FROM platform.notifications"
                    " WHERE tenant_id = :t AND source_key LIKE 'platform.approval.nominated:%'"
                ),
                {"t": world.tenant_a},
            )
        ).all()
    assert audited.actor_id == world.khoa
    assert audited.details["nominee_id"] == str(world.dung)
    assert [(r.recipient_user_id, r.link) for r in told] == [
        (world.dung, f"/approvals/{world.pending_a}?workspace={world.ws_a}")
    ]


async def test_the_candidates_are_the_workspace_s_deciders_but_the_requester(
    world: World, sessions: async_sessionmaker[AsyncSession]
) -> None:
    found = await _handover(sessions).candidates(world.pending_a, _as(world, world.khoa), AUTHZ)
    assert [(c.user_id, c.name) for c in found] == [(world.dung, "Dũng"), (world.khoa, "Khoa")]


async def test_without_the_stamp_or_from_another_tenant_a_nominee_is_refused(
    world: World, sessions: async_sessionmaker[AsyncSession], migrator: AsyncEngine
) -> None:
    for nominee in (world.long, world.mai):
        with pytest.raises(DomainError):
            await _handover(sessions).nominate(
                world.pending_a, nominee, _as(world, world.khoa), AUTHZ
            )
    with pytest.raises(ConflictError):
        await _handover(sessions).nominate(
            world.pending_a, world.rina, _as(world, world.khoa), AUTHZ
        )
    assert (await _row(migrator, world.pending_a)).nominee_id is None


async def test_another_tenant_s_approval_is_not_found(
    world: World, sessions: async_sessionmaker[AsyncSession], migrator: AsyncEngine
) -> None:
    """Mai holds the same scopes in tenant B: A's approval is not hers to
    find, nor B's to hers through A's ids."""
    mai = _as(world, world.mai, tenant="b")
    with pytest.raises(NotFoundError):
        await _handover(sessions).nominate(world.pending_a, world.mai, mai, AUTHZ)
    with pytest.raises(NotFoundError):
        await _handover(sessions).candidates(world.pending_a, mai, AUTHZ)
    with pytest.raises(NotFoundError):
        await _handover(sessions).nominate(
            world.pending_b, world.dung, _as(world, world.khoa), AUTHZ
        )
    assert (await _row(migrator, world.pending_a)).nominee_id is None
    assert (await _row(migrator, world.pending_b)).nominee_id is None


async def test_a_decided_approval_is_refused(
    world: World, sessions: async_sessionmaker[AsyncSession]
) -> None:
    with pytest.raises(ConflictError):
        await _handover(sessions).nominate(
            world.decided_a, world.dung, _as(world, world.khoa), AUTHZ
        )


async def test_the_database_refuses_the_requester_as_nominee(
    world: World, app_engine: AsyncEngine
) -> None:
    async with app_engine.connect() as conn, conn.begin():
        await conn.execute(
            sa.text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(world.tenant_a)}
        )
        with pytest.raises(sa.exc.IntegrityError, match="nominee_not_requester"):
            await conn.execute(
                sa.text("UPDATE platform.approval_requests SET nominee_id = :u WHERE id = :id"),
                {"u": world.rina, "id": world.pending_a},
            )


async def test_a_nominee_s_user_row_gone_leaves_nobody_s_turn(
    world: World, sessions: async_sessionmaker[AsyncSession], migrator: AsyncEngine
) -> None:
    await _handover(sessions).nominate(world.pending_a, world.dung, _as(world, world.khoa), AUTHZ)
    async with migrator.begin() as conn:
        for table in ("platform.memberships", "platform.notifications"):
            column = "user_id" if table.endswith("memberships") else "recipient_user_id"
            await conn.execute(
                sa.text(f"DELETE FROM {table} WHERE {column} = :u"),
                {"u": world.dung},
            )
        await conn.execute(sa.text("DELETE FROM platform.users WHERE id = :u"), {"u": world.dung})
    assert (await _row(migrator, world.pending_a)).nominee_id is None


async def test_a_reminder_stage_records_new_recipients_and_keeps_its_first_moment(
    world: World, sessions: async_sessionmaker[AsyncSession]
) -> None:
    """The nominee is reminded first; the others are recorded under the same
    stage when it is taken up, and the stage still reads as first told when
    the nominee was."""
    store = SqlApprovalFollowups(sessions)
    first = datetime(2026, 11, 23, 6, 0, tzinfo=UTC)
    later = datetime(2026, 11, 24, 1, 0, tzinfo=UTC)

    def audit() -> object:
        return lane_audit_event(
            lane=APPROVAL_FOLLOWUPS_LANE,
            event_id=uuid.uuid4(),
            tenant_id=TenantId(world.tenant_a),
            workspace_id=WorkspaceId(world.ws_a),
            action="platform.approval.reminded",
            resource_type="approval_request",
            resource_id=str(world.pending_a),
            occurred_at=first,
        )

    base = (world.tenant_a, world.ws_a, world.pending_a, Stage.REMIND)
    assert await store.record(*base, [world.dung], first, audit=audit())  # type: ignore[arg-type]
    assert await store.record(*base, [world.dung, world.khoa], later, audit=audit())  # type: ignore[arg-type]
    assert not await store.record(*base, [world.dung, world.khoa], later, audit=audit())  # type: ignore[arg-type]
    (pending,) = await store.pending(world.tenant_a, world.ws_a)
    assert pending.told == {Stage.REMIND: first}


# ------------------------------------- shared ticket 37: whom a type's guard admits --


async def _entitle(migrator: AsyncEngine, tenant: uuid.UUID) -> None:
    """A plan, without which nobody of the tenant has an access at all."""
    async with migrator.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO platform.entitlements (id, tenant_id, plan_id, feature_overrides)"
                " VALUES (:id, :t, 'professional', '[]')"
            ),
            {"id": uuid.uuid4(), "t": tenant},
        )


async def test_a_member_s_access_is_built_as_sign_in_builds_it_and_only_in_its_tenant(
    world: World, sessions: async_sessionmaker[AsyncSession], migrator: AsyncEngine
) -> None:
    await _entitle(migrator, world.tenant_a)
    await _entitle(migrator, world.tenant_b)
    lookup = SqlMembershipLookup(sessions)

    khoa = await lookup.find_member_access(world.khoa, world.tenant_a, world.ws_a)
    assert khoa is not None and khoa.principal_id == world.khoa
    assert {APPROVALS_DECIDE, STAMP} <= khoa.scopes
    # Mai is a member of tenant B only: asked under tenant A she has none.
    assert await lookup.find_member_access(world.mai, world.tenant_a, world.ws_a) is None
    assert await lookup.find_member_access(world.khoa, world.tenant_b, world.ws_b) is None


async def test_a_member_s_access_is_none_without_a_plan(
    world: World, sessions: async_sessionmaker[AsyncSession]
) -> None:
    lookup = SqlMembershipLookup(sessions)
    assert await lookup.find_member_access(world.khoa, world.tenant_a, world.ws_a) is None


@dataclass
class _RefusesDung:
    """A type whose guard judges the person, as the worker's does: it refuses Dũng."""

    dung: uuid.UUID

    def hands_over(self, approval_type: str) -> bool:
        return True

    def judges_person(self, approval_type: str) -> bool:
        return True

    async def admits(self, request: ApprovalRequest, person: AccessContext) -> bool:
        return person.principal_id != self.dung


async def test_a_nominee_the_guard_refuses_is_refused_against_postgres(
    world: World, sessions: async_sessionmaker[AsyncSession], migrator: AsyncEngine
) -> None:
    await _entitle(migrator, world.tenant_a)
    handover = _handover(sessions)
    guarded = ApprovalHandover(
        uow_factory=handover.uow_factory,
        types=_RefusesDung(world.dung),
        holders=handover.holders,
        members=handover.members,
        people=handover.people,
        notices=handover.notices,
        clock=handover.clock,
        ids=handover.ids,
    )
    khoa = _as(world, world.khoa)

    found = await guarded.candidates(world.pending_a, khoa, AUTHZ)
    assert [candidate.user_id for candidate in found] == [world.khoa]
    with pytest.raises(DomainError) as refused:
        await guarded.nominate(world.pending_a, world.dung, khoa, AUTHZ)
    assert refused.value.details["rule"] == "nominee_cannot_decide"
    assert (await _row(migrator, world.pending_a)).nominee_id is None
