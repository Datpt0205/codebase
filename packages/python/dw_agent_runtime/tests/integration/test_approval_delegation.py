"""Integration: deciding an approval on a permission set given for a time
(option A).

Real Postgres as `dw_app`: the decider's access is built by the membership
lookup at a fixed clock, as sign-in builds it, and handed to
`ApproveAndResumeService.decide`, the place the decision is enforced. What
these hold:

- inside its dates a grant's scope meets an approval's stamp, so the delegate
  decides as themselves; outside them the delegate does not find it at all;
- an ERP write (`erp_write.*`) is never decided on a scope only a grant
  gives: refused at `decide`, the approval left pending, while a colleague
  holding the same scope by role decides it;
- a strict type still refuses the delegate who made the request.

Each refusal leaves the approval pending with no decision row. Fresh tenants,
people and catalogue rows per test.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from runtime_harness import RuntimeUrls
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from dw_agent_runtime.adapters.run_store import SqlWorkerRunStore
from dw_agent_runtime.approval_flow import ApproveAndResumeService
from dw_kernel.errors import ConflictError, NotFoundError, PermissionDeniedError
from dw_kernel.ports import FixedClock, SystemClock, Uuid4Generator
from dw_platform.adapters.persistence import tables
from dw_platform.adapters.persistence.membership_lookup import SqlMembershipLookup
from dw_platform.adapters.persistence.uow import SqlPlatformUnitOfWorkFactory
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.identity import context_from

pytestmark = pytest.mark.integration

ERP_WRITE = "erp_write.sales_order"
STRICT = "demo.strict.review"
LOOSE = "demo.loose.review"


class _NoRuns:
    """These approvals have no run; a resume would be a bug."""

    def hosts(self, **_: Any) -> bool:
        return False

    async def resume(self, **_: Any) -> None:
        raise AssertionError("a run-less approval resumed something")


class World:
    def __init__(self, urls: RuntimeUrls) -> None:
        self.migrator = create_async_engine(urls.migrator, poolclass=NullPool)
        self.app = create_async_engine(urls.app, poolclass=NullPool)
        self.sessions = async_sessionmaker(self.app, class_=AsyncSession, expire_on_commit=False)
        self.flow = ApproveAndResumeService(
            uow_factory=SqlPlatformUnitOfWorkFactory(self.sessions),
            runner=_NoRuns(),  # type: ignore[arg-type]
            run_store=SqlWorkerRunStore(self.sessions, stale_run_after_seconds=3600),
            clock=SystemClock(),
            id_generator=Uuid4Generator(),
            strict_approval_prefixes=frozenset({"demo.strict.", "erp_write."}),
        )
        sfx = uuid.uuid4().hex[:10]
        self.sfx = sfx
        self.decider_role = f"test_decider_{sfx}"
        self.writer_role = f"test_writer_{sfx}"
        self.board_set = f"test_board_{sfx}"
        self.writer_set = f"test_writer_{sfx}"
        self.board = f"test.{sfx}.board"
        self.bravo = f"test.{sfx}.bravo"
        self.tenant_id = uuid.uuid4()
        self.workspace_id = uuid.uuid4()

    async def setup(self) -> None:
        async with self.migrator.begin() as conn:
            await conn.execute(
                sa.insert(tables.roles),
                [
                    {
                        "key": self.decider_role,
                        "name": "decider",
                        "scopes": ["approvals.read", "approvals.decide"],
                    },
                    {
                        "key": self.writer_role,
                        "name": "writer",
                        "scopes": ["approvals.read", "approvals.decide", self.bravo],
                    },
                ],
            )
            await conn.execute(
                sa.insert(tables.permission_sets),
                [
                    {"key": self.board_set, "name": "board", "scopes": [self.board]},
                    {"key": self.writer_set, "name": "bravo", "scopes": [self.bravo]},
                ],
            )
            await conn.execute(
                sa.insert(tables.tenants).values(id=self.tenant_id, slug=f"t-{self.sfx}", name="T")
            )
            await conn.execute(
                sa.insert(tables.workspaces).values(
                    id=self.workspace_id, tenant_id=self.tenant_id, slug="main", name="Main"
                )
            )
            await conn.execute(
                sa.insert(tables.entitlements).values(
                    id=uuid.uuid4(), tenant_id=self.tenant_id, plan_id="professional"
                )
            )

    async def dispose(self) -> None:
        async with self.migrator.begin() as conn:
            await conn.execute(
                sa.delete(tables.membership_grants).where(
                    tables.membership_grants.c.tenant_id == self.tenant_id
                )
            )
            await conn.execute(
                sa.delete(tables.permission_sets).where(
                    tables.permission_sets.c.key.in_([self.board_set, self.writer_set])
                )
            )
            await conn.execute(
                sa.delete(tables.roles).where(
                    tables.roles.c.key.in_([self.decider_role, self.writer_role])
                )
            )
        await self.migrator.dispose()
        await self.app.dispose()

    async def person(self, role: str) -> uuid.UUID:
        user_id = uuid.uuid4()
        async with self.migrator.begin() as conn:
            await conn.execute(
                sa.insert(tables.users).values(
                    id=user_id, subject=f"test|{user_id}", display_name="Người duyệt"
                )
            )
            await conn.execute(
                sa.insert(tables.memberships).values(
                    id=uuid.uuid4(),
                    tenant_id=self.tenant_id,
                    workspace_id=self.workspace_id,
                    user_id=user_id,
                    role_keys=[role],
                )
            )
        return user_id

    async def grant(self, user_id: uuid.UUID, key: str, start: datetime, until: datetime) -> None:
        """Written as the migrator: the grant's own path is
        `test_membership_grants.py`; here it is only the decider's access."""
        async with self.migrator.begin() as conn:
            await conn.execute(
                sa.insert(tables.membership_grants).values(
                    id=uuid.uuid4(),
                    tenant_id=self.tenant_id,
                    workspace_id=self.workspace_id,
                    user_id=user_id,
                    permission_set_key=key,
                    valid_from=start,
                    valid_until=until,
                    reason="Nghỉ phép",
                    granted_by=uuid.uuid4(),
                )
            )

    async def approval(
        self, approval_type: str, required_scope: str, requested_by: uuid.UUID | None = None
    ) -> uuid.UUID:
        approval_id = uuid.uuid4()
        async with self.migrator.begin() as conn:
            await conn.execute(
                sa.insert(tables.approval_requests).values(
                    id=approval_id,
                    tenant_id=self.tenant_id,
                    workspace_id=self.workspace_id,
                    approval_type=approval_type,
                    requested_by=requested_by or uuid.uuid4(),
                    reason="Duyệt thử",
                    payload={"makers": []},
                    required_scope=required_scope,
                )
            )
        return approval_id

    async def access(self, user_id: uuid.UUID, at: datetime) -> AccessContext:
        lookup = SqlMembershipLookup(self.sessions, FixedClock(at))
        access = await lookup.find_member_access(user_id, self.tenant_id, self.workspace_id)
        assert access is not None
        return context_from(access)

    async def decide(self, approval_id: uuid.UUID, context: AccessContext) -> None:
        await self.flow.decide(
            approval_id=approval_id,
            approve=True,
            comment="Đã xem, đồng ý.",
            context=context,
            authorization=ScopeAuthorizationService(),
        )

    async def state(self, approval_id: uuid.UUID) -> tuple[str, int]:
        async with self.migrator.connect() as conn:
            status = await conn.scalar(
                sa.select(tables.approval_requests.c.status).where(
                    tables.approval_requests.c.id == approval_id
                )
            )
            decisions = await conn.scalar(
                sa.select(sa.func.count())
                .select_from(tables.approval_decisions)
                .where(tables.approval_decisions.c.request_id == approval_id)
            )
        return str(status), int(decisions or 0)


@pytest.fixture
async def world(urls: RuntimeUrls) -> AsyncIterator[World]:
    made = World(urls)
    await made.setup()
    yield made
    await made.dispose()


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


async def test_a_grant_meets_the_stamp_inside_its_dates_only(world: World) -> None:
    delegate = await world.person(world.decider_role)
    start = _now() + timedelta(days=1)
    until = start + timedelta(days=2)
    await world.grant(delegate, world.board_set, start, until)

    early = await world.approval(LOOSE, world.board)
    with pytest.raises(NotFoundError):
        await world.decide(early, await world.access(delegate, start - timedelta(seconds=1)))
    late = await world.approval(LOOSE, world.board)
    with pytest.raises(NotFoundError):
        await world.decide(late, await world.access(delegate, until))
    assert await world.state(early) == ("pending", 0)
    assert await world.state(late) == ("pending", 0)

    inside = await world.approval(LOOSE, world.board)
    await world.decide(inside, await world.access(delegate, start + timedelta(hours=1)))
    assert await world.state(inside) == ("approved", 1)


async def test_a_bravo_write_is_never_decided_on_a_lent_scope(world: World) -> None:
    delegate = await world.person(world.decider_role)
    writer = await world.person(world.writer_role)
    start = _now()
    await world.grant(delegate, world.writer_set, start, start + timedelta(days=1))
    at = start + timedelta(hours=1)
    lent = await world.access(delegate, at)
    assert world.bravo in lent.scopes  # the grant is in force...

    write = await world.approval(ERP_WRITE, world.bravo)
    with pytest.raises(PermissionDeniedError):
        await world.decide(write, lent)  # ...and still does not decide an ERP write
    assert await world.state(write) == ("pending", 0)

    # The same lent scope decides any other type stamped with it.
    other = await world.approval(LOOSE, world.bravo)
    await world.decide(other, lent)
    assert await world.state(other) == ("approved", 1)

    # Held by role, the scope decides the ERP write.
    await world.decide(write, await world.access(writer, at))
    assert await world.state(write) == ("approved", 1)


async def test_a_strict_type_still_refuses_the_delegate_who_asked(world: World) -> None:
    delegate = await world.person(world.decider_role)
    start = _now()
    await world.grant(delegate, world.board_set, start, start + timedelta(days=1))
    theirs = await world.approval(STRICT, world.board, requested_by=delegate)

    with pytest.raises(ConflictError) as refused:
        await world.decide(theirs, await world.access(delegate, start + timedelta(hours=1)))
    assert refused.value.details["rule"] == "maker_checker"
    assert await world.state(theirs) == ("pending", 0)
