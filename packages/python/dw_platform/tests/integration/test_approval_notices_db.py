"""Integration: who the `approval_followups` lane told, under RLS, and a whole
tick on PostgreSQL as `dw_app`.

Two tenants, one workspace each. In tenant A, Rina raised an approval
stamped with a scope she, Khoa and Dung hold; Khoa and Dung report to Bình,
and An administers members. A second approval of A's is already decided.
Tenant B has its own decider, Mai, and its own pending approval. Both were
raised on Monday 23 November 2026 at 09:00 in Hanoi; the tick runs on
Tuesday at 08:00, past both stages of the shipped policy.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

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

from dw_platform.adapters.approval_followups_policy import approval_followups_book
from dw_platform.adapters.persistence.approval_notices import (
    SqlApprovalFollowups,
    SqlApprovalNotices,
)
from dw_platform.adapters.persistence.membership_lookup import SqlMembershipLookup
from dw_platform.adapters.persistence.notifications import SqlNotificationRepository
from dw_platform.adapters.persistence.rule_versions import SqlRuleVersionLookup
from dw_platform.adapters.persistence.scope_holders import SqlScopeHolders
from dw_platform.application.access_context import AccessContext
from dw_platform.application.approval_followups import (
    APPROVAL_FOLLOWUPS_LANE,
    ApprovalFollowups,
)
from dw_platform.application.membership_admin import MEMBERS_WRITE
from dw_platform.domain.approval import APPROVALS_DECIDE, ApprovalRequest
from dw_platform.domain.approval_followups import Stage
from dw_platform.domain.audit import system_actor

pytestmark = pytest.mark.integration

POLICY = (
    Path(__file__).resolve().parents[5] / "configs" / "policies" / "approval_followups@1.0.1.yaml"
)
STAMP = "probe.request.approve"
# Monday 23 November 2026, 09:00 in Hanoi; the tick on Tuesday at 08:00.
RAISED = datetime(2026, 11, 23, 2, 0, tzinfo=UTC)
NOW = datetime(2026, 11, 24, 1, 0, tzinfo=UTC)


@dataclass(frozen=True)
class World:
    tenant_a: uuid.UUID
    ws_a: uuid.UUID
    tenant_b: uuid.UUID
    ws_b: uuid.UUID
    rina: uuid.UUID
    khoa: uuid.UUID
    dung: uuid.UUID
    binh: uuid.UUID
    an: uuid.UUID
    mai: uuid.UUID
    pending_a: uuid.UUID
    decided_a: uuid.UUID
    pending_b: uuid.UUID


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
    decider, admin = f"probe_decider_{tag}", f"probe_admin_{tag}"
    w = World(*(uuid.uuid4() for _ in range(13)))
    async with migrator.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO platform.roles (key, name, scopes) VALUES"
                " (:d, 'Decider', CAST(:ds AS jsonb)), (:a, 'Admin', CAST(:as AS jsonb))"
            ),
            {
                "d": decider,
                "a": admin,
                "ds": _json([APPROVALS_DECIDE, STAMP]),
                "as": _json([MEMBERS_WRITE]),
            },
        )
        for tenant, ws, slug in ((w.tenant_a, w.ws_a, "a"), (w.tenant_b, w.ws_b, "b")):
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.tenants (id, slug, name, status)"
                    " VALUES (:id, :slug, :slug, 'active')"
                ),
                {"id": tenant, "slug": f"af-{slug}-{tag}"},
            )
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.workspaces (id, tenant_id, slug, name)"
                    " VALUES (:id, :t, 'main', 'main')"
                ),
                {"id": ws, "t": tenant},
            )
        names = {
            w.rina: "Rina",
            w.khoa: "Khoa",
            w.dung: "Dung",
            w.binh: "Bình",
            w.an: "An",
            w.mai: "Mai",
        }
        for user, name in names.items():
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.users (id, subject, display_name)"
                    " VALUES (:id, :sub, :name)"
                ),
                {"id": user, "sub": f"af-{user}", "name": name},
            )
        for tenant, ws, user, role, manager in (
            (w.tenant_a, w.ws_a, w.binh, None, None),
            (w.tenant_a, w.ws_a, w.rina, decider, None),
            (w.tenant_a, w.ws_a, w.khoa, decider, w.binh),
            (w.tenant_a, w.ws_a, w.dung, decider, w.binh),
            (w.tenant_a, w.ws_a, w.an, admin, None),
            (w.tenant_b, w.ws_b, w.mai, decider, None),
        ):
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.memberships (id, tenant_id, workspace_id, user_id,"
                    " role_keys, permission_set_keys, manager_user_id)"
                    " VALUES (:id, :t, :ws, :u, CAST(:r AS jsonb), '[]', :m)"
                ),
                {
                    "id": uuid.uuid4(),
                    "t": tenant,
                    "ws": ws,
                    "u": user,
                    "r": _json([role] if role else []),
                    "m": manager,
                },
            )
        for approval, tenant, ws, requester, status in (
            (w.pending_a, w.tenant_a, w.ws_a, w.rina, "pending"),
            (w.decided_a, w.tenant_a, w.ws_a, w.rina, "approved"),
            (w.pending_b, w.tenant_b, w.ws_b, w.mai, "pending"),
        ):
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.approval_requests (id, tenant_id, workspace_id,"
                    " approval_type, requested_by, reason, payload, status, created_at,"
                    " required_scope)"
                    " VALUES (:id, :t, :ws, 'probe.request', :r, 'Duyệt PR-0042', '{}',"
                    " :status, :at, :stamp)"
                ),
                {
                    "id": approval,
                    "t": tenant,
                    "ws": ws,
                    "r": requester,
                    "status": status,
                    "at": RAISED,
                    "stamp": STAMP,
                },
            )
    return w


@dataclass(frozen=True)
class OnlyThese:
    """The store, visiting only this test's workspaces: the database is
    shared with every other integration test."""

    inner: SqlApprovalFollowups
    pairs: frozenset[tuple[uuid.UUID, uuid.UUID]]

    async def scopes(self) -> Sequence[tuple[uuid.UUID, uuid.UUID]]:
        return [pair for pair in await self.inner.scopes() if pair in self.pairs]

    def __getattr__(self, name: str) -> object:
        return getattr(self.inner, name)


class _EveryType:
    """No type here judges the person: every holder is reminded."""

    def judges_person(self, approval_type: str) -> bool:
        return False

    def hands_over(self, approval_type: str) -> bool:
        return True

    async def admits(self, request: ApprovalRequest, person: AccessContext) -> bool:
        return True


class _Ids:
    def new_uuid(self) -> uuid.UUID:
        return uuid.uuid4()


async def test_only_workspaces_with_a_pending_approval_are_visited(
    world: World, sessions: async_sessionmaker[AsyncSession], migrator: AsyncEngine
) -> None:
    store = SqlApprovalFollowups(sessions)
    assert {(world.tenant_a, world.ws_a), (world.tenant_b, world.ws_b)} <= set(await store.scopes())
    async with migrator.begin() as conn:
        await conn.execute(
            sa.text("UPDATE platform.approval_requests SET status = 'cancelled' WHERE id = :id"),
            {"id": world.pending_b},
        )
    assert (world.tenant_b, world.ws_b) not in set(await store.scopes())


async def test_a_decided_approval_is_not_pending_and_a_workspace_reads_its_own(
    world: World, sessions: async_sessionmaker[AsyncSession]
) -> None:
    store = SqlApprovalFollowups(sessions)
    assert [p.request.id for p in await store.pending(world.tenant_a, world.ws_a)] == [
        world.pending_a
    ]
    assert [p.request.id for p in await store.pending(world.tenant_b, world.ws_b)] == [
        world.pending_b
    ]
    # A's ids named under B's tenant read nothing.
    assert await store.pending(world.tenant_b, world.ws_a) == []


async def test_a_stage_is_recorded_once_and_read_back_by_its_own_tenant_only(
    world: World, sessions: async_sessionmaker[AsyncSession], app_engine: AsyncEngine
) -> None:
    from dw_kernel.ids import TenantId, WorkspaceId
    from dw_platform.domain.audit import lane_audit_event

    store = SqlApprovalFollowups(sessions)

    def audit() -> object:
        return lane_audit_event(
            lane=APPROVAL_FOLLOWUPS_LANE,
            event_id=uuid.uuid4(),
            tenant_id=TenantId(world.tenant_a),
            workspace_id=WorkspaceId(world.ws_a),
            action="platform.approval.reminded",
            resource_type="approval_request",
            resource_id=str(world.pending_a),
            occurred_at=NOW,
        )

    told = [world.khoa, world.dung]
    args = (world.tenant_a, world.ws_a, world.pending_a, Stage.REMIND, told, NOW)
    assert await store.record(*args, audit=audit())  # type: ignore[arg-type]
    assert not await store.record(*args, audit=audit())  # type: ignore[arg-type]
    (pending,) = await store.pending(world.tenant_a, world.ws_a)
    assert pending.told == {Stage.REMIND: NOW}

    notices = SqlApprovalNotices(sessions)
    read = await notices.told(world.tenant_a, world.ws_a, world.pending_a)
    assert [(n.stage, n.recipient_name, n.told_at) for n in read] == [
        (Stage.REMIND, "Dung", NOW),
        (Stage.REMIND, "Khoa", NOW),
    ]
    assert await notices.told(world.tenant_b, world.ws_b, world.pending_a) == []
    assert await notices.told(world.tenant_a, uuid.uuid4(), world.pending_a) == []

    async with app_engine.connect() as conn:
        # A connection that never bound a tenant reads nothing.
        assert await conn.scalar(sa.text("SELECT count(*) FROM platform.approval_notices")) == 0
        await conn.rollback()
        async with conn.begin():
            await conn.execute(
                sa.text(
                    "SELECT set_config('app.tenant_id', :t, true),"
                    " set_config('app.workspace_id', :w, true)"
                ),
                {"t": str(world.tenant_b), "w": str(world.ws_b)},
            )
            # Bound to tenant B, a row naming tenant A cannot be written.
            with pytest.raises(sa.exc.DBAPIError, match="row-level security"):
                await conn.execute(
                    sa.text(
                        "INSERT INTO platform.approval_notices"
                        " (tenant_id, workspace_id, approval_id, stage, recipient_id, told_at)"
                        " VALUES (:t, :w, :a, 'escalate', :u, now())"
                    ),
                    {"t": world.tenant_a, "w": world.ws_a, "a": world.pending_a, "u": world.binh},
                )
        for statement in (
            "UPDATE platform.approval_notices SET told_at = now()",
            "DELETE FROM platform.approval_notices",
        ):
            async with conn.begin():
                await conn.execute(
                    sa.text(
                        "SELECT set_config('app.tenant_id', :t, true),"
                        " set_config('app.workspace_id', :w, true)"
                    ),
                    {"t": str(world.tenant_a), "w": str(world.ws_a)},
                )
                # Append-only: not even its own tenant rewrites what was told.
                with pytest.raises(sa.exc.DBAPIError, match="permission denied"):
                    await conn.execute(sa.text(statement))


async def test_a_stage_outside_the_fixed_set_is_refused(
    world: World, migrator: AsyncEngine
) -> None:
    with pytest.raises(sa.exc.IntegrityError):
        async with migrator.begin() as conn:
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.approval_notices"
                    " (tenant_id, workspace_id, approval_id, stage, recipient_id, told_at)"
                    " VALUES (:t, :w, :a, 'nag', :u, now())"
                ),
                {"t": world.tenant_a, "w": world.ws_a, "a": world.pending_a, "u": world.khoa},
            )


async def test_a_tenant_may_hold_its_own_approval_followups_version(
    migrator: AsyncEngine,
) -> None:
    async with migrator.connect() as conn:
        definition = await conn.scalar(
            sa.text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
                " WHERE conname = 'ck_rule_versions_key'"
            )
        )
    assert "'approval_followups'::text" in str(definition)


async def test_a_tick_tells_each_tenant_s_own_people_and_records_it(
    world: World, sessions: async_sessionmaker[AsyncSession], migrator: AsyncEngine
) -> None:
    store = SqlApprovalFollowups(sessions)
    lane = ApprovalFollowups(
        store=OnlyThese(  # type: ignore[arg-type]
            store, frozenset({(world.tenant_a, world.ws_a), (world.tenant_b, world.ws_b)})
        ),
        book=approval_followups_book(POLICY, SqlRuleVersionLookup(sessions)),
        holders=SqlScopeHolders(sessions),
        managers=store,
        people=store,
        notices=SqlNotificationRepository(sessions),
        ids=_Ids(),
        guards=_EveryType(),
        members=SqlMembershipLookup(sessions),
    )

    # Past both thresholds at NOW: the deciders first, the managers once the
    # deciders have had the four working hours between the stages.
    first = await lane.tick(NOW)
    again = await lane.tick(NOW)
    later = await lane.tick(NOW + timedelta(hours=4))
    assert (first.told, again.told, later.told) == (2, 0, 1)

    async with migrator.connect() as conn:
        notices = (
            await conn.execute(
                sa.text(
                    "SELECT tenant_id, recipient_user_id, source_key, body"
                    " FROM platform.notifications WHERE tenant_id IN (:a, :b)"
                    " ORDER BY source_key, recipient_user_id"
                ),
                {"a": world.tenant_a, "b": world.tenant_b},
            )
        ).all()
        audit = (
            await conn.execute(
                sa.text(
                    "SELECT tenant_id, actor_id, action, resource_id FROM platform.audit_events"
                    " WHERE tenant_id IN (:a, :b) AND resource_type = 'approval_request'"
                    " ORDER BY action"
                ),
                {"a": world.tenant_a, "b": world.tenant_b},
            )
        ).all()
    told = {(n.tenant_id, n.recipient_user_id, n.source_key.split(":")[0]) for n in notices}
    assert told == {
        (world.tenant_a, world.khoa, "platform.approval.remind"),
        (world.tenant_a, world.dung, "platform.approval.remind"),
        (world.tenant_a, world.binh, "platform.approval.escalate"),
        # Mai raised B's approval and is its only decider: nobody is reminded,
        # and B's member admins are none, so its escalation tells nobody either.
    }
    assert all(str(world.decided_a) not in n.source_key for n in notices)
    assert {(a.tenant_id, a.actor_id, a.action, a.resource_id) for a in audit} == {
        (
            world.tenant_a,
            system_actor(APPROVAL_FOLLOWUPS_LANE).value,
            "platform.approval.reminded",
            str(world.pending_a),
        ),
        (
            world.tenant_a,
            system_actor(APPROVAL_FOLLOWUPS_LANE).value,
            "platform.approval.escalated",
            str(world.pending_a),
        ),
    }
    escalation = next(n for n in notices if n.recipient_user_id == world.binh)
    assert "Người có quyền quyết: " in escalation.body
    assert "Khoa" in escalation.body and "Dung" in escalation.body and "Rina" not in escalation.body
    read = await SqlApprovalNotices(sessions).told(world.tenant_a, world.ws_a, world.pending_a)
    assert [(n.stage, n.recipient_name) for n in read] == [
        (Stage.REMIND, "Dung"),
        (Stage.REMIND, "Khoa"),
        (Stage.ESCALATE, "Bình"),
    ]
