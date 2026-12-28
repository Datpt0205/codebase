"""Integration: the `web_push_delivery` lane held to a person's choices, as `dw_app`, through the
real outbox, the real store
and a fake push service.

The inbox always keeps the notice. A kind turned off is not pushed; a push
in quiet hours waits, unattempted, and the claim does not see it before
the quiet time ends; a required kind pushes whatever its row says.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from pg_test_db import DatabaseUrls
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from dw_kernel.ports import SystemClock
from dw_observability.telemetry import RecordingTelemetry
from dw_platform.adapters.persistence import tables
from dw_platform.adapters.persistence.channel_deliveries import SqlChannelOutbox
from dw_platform.adapters.persistence.notification_preferences import (
    SqlNotificationPreferences,
)
from dw_platform.adapters.persistence.notifications import SqlNotificationRepository
from dw_platform.adapters.persistence.tenant_session import TenantScope, tenant_session
from dw_platform.application.access_context import AccessContext
from dw_platform.application.notification_preferences import NotificationPreferences
from dw_platform.domain.notification_preferences import (
    NotificationKind,
    NotificationKinds,
    QuietHours,
)
from dw_worker.consumers.web_push_delivery import TURNED_OFF, build_web_push_delivery_consumer

pytestmark = pytest.mark.integration

_d = tables.channel_deliveries
_n = tables.notifications
ASSIGNED = "sales.case.assigned"
ASKED = "purchasing.approval.asked"
KINDS = NotificationKinds((NotificationKind(ASSIGNED), NotificationKind(ASKED, "approval")))
ZONE = "Asia/Ho_Chi_Minh"


@pytest.fixture
async def migrator(worker_db: DatabaseUrls) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(worker_db.migrator, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def app(worker_db: DatabaseUrls) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(worker_db.app, poolclass=NullPool)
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
    """A member holding a push subscription in the workspace."""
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
        await conn.execute(
            sa.insert(tables.push_subscriptions).values(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                user_id=user_id,
                endpoint=f"https://web.push.apple.com/{uuid.uuid4()}",
                p256dh="B" * 87,
                auth="A" * 22,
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


def _store(app: AsyncEngine) -> SqlNotificationPreferences:
    return SqlNotificationPreferences(async_sessionmaker(app, expire_on_commit=False))


def _preferences(app: AsyncEngine) -> NotificationPreferences:
    return NotificationPreferences(kinds=KINDS, store=_store(app), clock=SystemClock())


@dataclass(frozen=True)
class _Result:
    reached: int


@dataclass
class _Push:
    sent: list[uuid.UUID] = field(default_factory=list)

    async def push(
        self,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID,
        person: uuid.UUID,
        payload: Mapping[str, object],
    ) -> _Result:
        self.sent.append(person)
        return _Result(1)


async def _notify(app: AsyncEngine, who: AccessContext, key: str) -> None:
    sender = AccessContext(
        tenant_id=who.tenant_id,
        workspace_id=who.workspace_id,
        principal_id=uuid.uuid4(),
        roles=frozenset(),
        scopes=frozenset(),
        plan_id="professional",
    )
    await SqlNotificationRepository(async_sessionmaker(app, expire_on_commit=False)).deliver(
        sender,
        recipients=[who.principal_id],
        source_key=key,
        title="Bạn được phân công một hồ sơ Sales",
        body="",
        link="/sales",
    )


async def _run_lane(app: AsyncEngine, push: _Push) -> None:
    sessions = async_sessionmaker(app, expire_on_commit=False)
    await build_web_push_delivery_consumer(
        SqlChannelOutbox(sessions), push, _preferences(app), telemetry=RecordingTelemetry()
    )()


async def _delivery(migrator: AsyncEngine, key: str) -> sa.Row[tuple[str, int, str, datetime]]:
    async with migrator.connect() as conn:
        return (
            await conn.execute(
                sa.select(_d.c.status, _d.c.attempts, _d.c.last_error, _d.c.next_attempt_at).where(
                    _d.c.source_key == key, _d.c.channel == "web_push"
                )
            )
        ).one()


async def _in_inbox(migrator: AsyncEngine, key: str) -> bool:
    async with migrator.connect() as conn:
        return bool(await conn.scalar(sa.select(sa.func.count()).where(_n.c.source_key == key)))


def _quiet_now() -> QuietHours:
    """Quiet hours around this minute, local time."""
    local = datetime.now(ZoneInfo(ZONE))
    return QuietHours(
        starts=f"{local - timedelta(hours=1):%H:%M}",
        ends=f"{local + timedelta(hours=1):%H:%M}",
        time_zone=ZONE,
    )


async def test_a_kind_turned_off_is_not_pushed_and_the_inbox_keeps_it(
    app: AsyncEngine, migrator: AsyncEngine
) -> None:
    an = await _person(migrator, *await _tenant(migrator))
    await _preferences(app).set_push(an, ASSIGNED, False)
    key, other = f"{ASSIGNED}:{uuid.uuid4()}:1", f"{ASKED}:{uuid.uuid4()}"
    await _notify(app, an, key)
    await _notify(app, an, other)
    push = _Push()

    await _run_lane(app, push)

    assert await _in_inbox(migrator, key)
    status, attempts, error, _ = await _delivery(migrator, key)
    assert (status, attempts, error) == ("cancelled", 0, TURNED_OFF)
    # The kind left on is pushed, once.
    assert (await _delivery(migrator, other)).status == "sent"
    assert push.sent == [an.principal_id]


async def test_a_required_kind_pushes_whatever_its_row_says(
    app: AsyncEngine, migrator: AsyncEngine
) -> None:
    an = await _person(migrator, *await _tenant(migrator))
    # The service refuses this; a row written past it changes nothing.
    async with tenant_session(
        async_sessionmaker(app), TenantScope.from_access_context(an)
    ) as session:
        await session.execute(
            sa.insert(tables.notification_preferences).values(
                tenant_id=an.tenant_id,
                workspace_id=an.workspace_id,
                user_id=an.principal_id,
                kind=ASKED,
                push=False,
            )
        )
    key = f"{ASKED}:{uuid.uuid4()}"
    await _notify(app, an, key)
    push = _Push()

    await _run_lane(app, push)

    assert (await _delivery(migrator, key)).status == "sent"
    assert push.sent == [an.principal_id]


async def test_quiet_hours_hold_the_push_until_they_end(
    app: AsyncEngine, migrator: AsyncEngine
) -> None:
    an = await _person(migrator, *await _tenant(migrator))
    quiet = _quiet_now()
    await _preferences(app).set_quiet(an, quiet)
    key = f"{ASKED}:{uuid.uuid4()}"
    await _notify(app, an, key)
    push = _Push()

    await _run_lane(app, push)

    status, attempts, _, due = await _delivery(migrator, key)
    end = quiet.ends_after(datetime.now(UTC))
    assert end is not None
    assert (status, attempts, due) == ("pending", 0, end)
    assert push.sent == [] and await _in_inbox(migrator, key)
    # Not before: the next tick does not even see it.
    await _run_lane(app, push)
    assert push.sent == []
    # Its time come (and the quiet hours removed), it leaves.
    await _preferences(app).set_quiet(an, None)
    async with migrator.begin() as conn:
        await conn.execute(
            sa.update(_d)
            .where(_d.c.source_key == key)
            .values(next_attempt_at=sa.func.now() - timedelta(seconds=1))
        )
    await _run_lane(app, push)
    assert (await _delivery(migrator, key)).status == "sent"
    assert push.sent == [an.principal_id]
