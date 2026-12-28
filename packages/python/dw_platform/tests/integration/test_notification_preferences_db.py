"""Integration: a person's choices about pushes, as `dw_app`.

A person's choices are their own: another person's, in this tenant or
another, are neither read nor written; `dw_app` neither deletes a choice
nor renames its kind; a misshapen kind, an empty span or a zone that is not
a zone's name is refused by the table. The page lists the declared kinds
that reached the person. The lane that reads them is tested whole in
`apps/worker/tests/integration/test_web_push_choices_db.py`.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from pg_harness import DatabaseUrls
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from dw_kernel.ports import SystemClock
from dw_platform.adapters.persistence import tables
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

pytestmark = pytest.mark.integration

ASSIGNED = "sales.case.assigned"
ASKED = "purchasing.approval.asked"
KINDS = NotificationKinds((NotificationKind(ASSIGNED), NotificationKind(ASKED, "approval")))
ZONE = "Asia/Ho_Chi_Minh"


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


def _quiet_now() -> QuietHours:
    """Quiet hours around this minute, local time."""
    local = datetime.now(ZoneInfo(ZONE))
    return QuietHours(
        starts=f"{local - timedelta(hours=1):%H:%M}",
        ends=f"{local + timedelta(hours=1):%H:%M}",
        time_zone=ZONE,
    )


async def test_the_page_lists_what_reached_the_person_and_their_choices(
    app: AsyncEngine, migrator: AsyncEngine
) -> None:
    an = await _person(migrator, *await _tenant(migrator))
    await _notify(app, an, f"{ASSIGNED}:{uuid.uuid4()}:1")
    await _notify(app, an, f"undeclared.kind:{uuid.uuid4()}")
    await _preferences(app).set_push(an, ASSIGNED, False)
    await _preferences(app).set_push(an, ASSIGNED, False)
    quiet = _quiet_now()
    await _preferences(app).set_quiet(an, quiet)
    await _preferences(app).set_quiet(an, quiet)

    view = await _preferences(app).view(an)

    assert [(k.code, k.push) for k in view.kinds] == [(ASSIGNED, False)]
    assert view.quiet == quiet
    await _preferences(app).set_push(an, ASSIGNED, True)
    assert [(k.code, k.push) for k in (await _preferences(app).view(an)).kinds] == [
        (ASSIGNED, True)
    ]


async def test_another_person_s_choices_are_neither_read_nor_written(
    app: AsyncEngine, migrator: AsyncEngine
) -> None:
    tenant_id, workspace_id = await _tenant(migrator)
    an, binh = (
        await _person(migrator, tenant_id, workspace_id),
        await _person(migrator, tenant_id, workspace_id),
    )
    chi = await _person(migrator, *await _tenant(migrator))
    for who in (an, binh, chi):
        await _preferences(app).set_push(who, ASSIGNED, False)
        await _preferences(app).set_quiet(who, _quiet_now())
    store = _store(app)
    # An's ids read under another tenant's binding: nothing.
    elsewhere = await store.choices(chi.tenant_id, chi.workspace_id, an.principal_id)
    assert elsewhere.off == frozenset() and elsewhere.quiet is None
    # Bound as An, each table holds An's row alone, whatever is asked.
    async with tenant_session(
        async_sessionmaker(app), TenantScope.from_access_context(an)
    ) as session:
        for name in ("notification_preferences", "notification_quiet_hours"):
            seen = (
                await session.execute(sa.text(f"SELECT user_id FROM platform.{name}"))
            ).scalars()
            assert list(seen) == [an.principal_id], name
        # Bình's choices are not An's to change: the update finds nothing...
        changed = await session.execute(
            sa.update(tables.notification_preferences)
            .where(tables.notification_preferences.c.user_id == binh.principal_id)
            .values(push=True)
        )
        assert changed.rowcount == 0  # type: ignore[attr-defined]
    # ...and a row written for Bình, or into another tenant, is refused by
    # the policy (a kind nobody chose yet, so no key can refuse it first).
    rows: tuple[tuple[sa.Table, dict[str, object]], ...] = (
        (tables.notification_preferences, {"kind": ASKED, "push": False}),
        (
            tables.notification_quiet_hours,
            {
                "starts": datetime(2026, 1, 1, 22).time(),
                "ends": datetime(2026, 1, 1, 7).time(),
                "time_zone": ZONE,
            },
        ),
    )
    for target in (binh, chi):
        for table, values in rows:
            if table is tables.notification_quiet_hours:
                await _preferences(app).set_quiet(target, None)
            with pytest.raises(DBAPIError, match="row-level security"):
                async with tenant_session(
                    async_sessionmaker(app), TenantScope.from_access_context(an)
                ) as session:
                    await session.execute(
                        sa.insert(table).values(
                            tenant_id=target.tenant_id,
                            workspace_id=target.workspace_id,
                            user_id=target.principal_id,
                            **values,
                        )
                    )
    assert (await store.choices(binh.tenant_id, binh.workspace_id, binh.principal_id)).off == {
        ASSIGNED
    }


async def test_the_application_cannot_delete_a_choice_or_rename_its_kind(
    app: AsyncEngine, migrator: AsyncEngine
) -> None:
    an = await _person(migrator, *await _tenant(migrator))
    await _preferences(app).set_push(an, ASSIGNED, False)
    _p = tables.notification_preferences
    for statement in (
        sa.delete(_p).where(_p.c.user_id == an.principal_id),
        sa.update(_p).where(_p.c.user_id == an.principal_id).values(kind="other.kind"),
    ):
        with pytest.raises(DBAPIError, match="permission denied"):
            async with tenant_session(
                async_sessionmaker(app), TenantScope.from_access_context(an)
            ) as session:
                await session.execute(statement)


async def test_a_misshapen_kind_or_zone_is_refused_by_the_table(
    app: AsyncEngine, migrator: AsyncEngine
) -> None:
    an = await _person(migrator, *await _tenant(migrator))
    bad = (
        sa.insert(tables.notification_preferences).values(
            tenant_id=an.tenant_id,
            workspace_id=an.workspace_id,
            user_id=an.principal_id,
            kind="Sales Case",
            push=False,
        ),
        sa.insert(tables.notification_quiet_hours).values(
            tenant_id=an.tenant_id,
            workspace_id=an.workspace_id,
            user_id=an.principal_id,
            starts=datetime(2026, 1, 1, 7).time(),
            ends=datetime(2026, 1, 1, 7).time(),
            time_zone=ZONE,
        ),
        sa.insert(tables.notification_quiet_hours).values(
            tenant_id=an.tenant_id,
            workspace_id=an.workspace_id,
            user_id=an.principal_id,
            starts=datetime(2026, 1, 1, 22).time(),
            ends=datetime(2026, 1, 1, 7).time(),
            time_zone="Asia/Ho Chi Minh; DROP",
        ),
    )
    for statement in bad:
        with pytest.raises(DBAPIError, match="check constraint"):
            async with tenant_session(
                async_sessionmaker(app), TenantScope.from_access_context(an)
            ) as session:
                await session.execute(statement)
