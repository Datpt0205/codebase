"""Integration: the mail-folder watch's state under RLS, and a whole tick on
PostgreSQL as `dw_app`.

Two tenants, one workspace each. In tenant A, Lan holds the reading scope
whose folders a lane reads and An administers members; tenant B has its own
administrator, Bình, and reads nobody's mail. Lan's folder has been quiet
for days: An is told, Bình never is, and nothing of A's is visible from B or
from a connection that never bound a tenant.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from pg_harness import DatabaseUrls
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from dw_platform.adapters.drop_folder import LocalDropFolder
from dw_platform.adapters.mail_watch_policy import mail_watch_book
from dw_platform.adapters.persistence.mail_folder_watch import SqlMailFolderWatch
from dw_platform.adapters.persistence.notifications import SqlNotificationRepository
from dw_platform.adapters.persistence.rule_versions import SqlRuleVersionLookup
from dw_platform.adapters.persistence.scope_holders import HolderMailboxes, SqlScopeHolders
from dw_platform.application.mail_folder_watch import (
    MAIL_FOLDER_WATCH_LANE,
    FolderState,
    MailFolderWatch,
    WatchedWorkspace,
)
from dw_platform.application.membership_admin import MEMBERS_WRITE
from dw_platform.domain.audit import system_actor

pytestmark = pytest.mark.integration

POLICY = Path(__file__).resolve().parents[5] / "configs" / "policies" / "mail_watch@1.0.0.yaml"
READS = "x.mail.read"
# Friday 27 November 2026, 10:00 in Hanoi.
NOW = datetime(2026, 11, 27, 3, 0, tzinfo=UTC)
LAST_MAIL = datetime(2026, 11, 20, 2, 0, tzinfo=UTC)


@dataclass(frozen=True)
class World:
    tenant_a: uuid.UUID
    ws_a: uuid.UUID
    tenant_b: uuid.UUID
    ws_b: uuid.UUID
    lan: uuid.UUID
    an: uuid.UUID
    binh: uuid.UUID
    lan_mail: str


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
    reader, admin = f"probe_reader_{tag}", f"probe_admin_{tag}"
    w = World(
        tenant_a=uuid.uuid4(),
        ws_a=uuid.uuid4(),
        tenant_b=uuid.uuid4(),
        ws_b=uuid.uuid4(),
        lan=uuid.uuid4(),
        an=uuid.uuid4(),
        binh=uuid.uuid4(),
        lan_mail=f"lan-{tag}@a.example",
    )
    async with migrator.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO platform.roles (key, name, scopes) VALUES"
                " (:reader, 'Reader', CAST(:rs AS jsonb)), (:admin, 'Admin', CAST(:as AS jsonb))"
            ),
            {"reader": reader, "admin": admin, "rs": _json([READS]), "as": _json([MEMBERS_WRITE])},
        )
        for tenant, ws, slug in ((w.tenant_a, w.ws_a, "a"), (w.tenant_b, w.ws_b, "b")):
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.tenants (id, slug, name, status)"
                    " VALUES (:id, :slug, :slug, 'active')"
                ),
                {"id": tenant, "slug": f"mw-{slug}-{tag}"},
            )
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.workspaces (id, tenant_id, slug, name)"
                    " VALUES (:id, :t, 'main', 'main')"
                ),
                {"id": ws, "t": tenant},
            )
        for user, email in ((w.lan, w.lan_mail), (w.an, None), (w.binh, None)):
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.users (id, subject, display_name, email)"
                    " VALUES (:id, :sub, 'Probe', :email)"
                ),
                {"id": user, "sub": f"mw-{user}", "email": email},
            )
        for tenant, ws, user, role in (
            (w.tenant_a, w.ws_a, w.lan, reader),
            (w.tenant_a, w.ws_a, w.an, admin),
            (w.tenant_b, w.ws_b, w.binh, admin),
        ):
            await conn.execute(
                sa.text(
                    "INSERT INTO platform.memberships"
                    " (id, tenant_id, workspace_id, user_id, role_keys, permission_set_keys)"
                    " VALUES (:id, :t, :ws, :u, CAST(:r AS jsonb), '[]')"
                ),
                {"id": uuid.uuid4(), "t": tenant, "ws": ws, "u": user, "r": _json([role])},
            )
    return w


async def test_a_workspaces_state_is_its_own(
    world: World, sessions: async_sessionmaker[AsyncSession], app_engine: AsyncEngine
) -> None:
    store = SqlMailFolderWatch(sessions)
    state = FolderState(folder=world.lan_mail, first_seen_at=NOW, last_file_at=LAST_MAIL)
    await store.save(world.tenant_a, world.ws_a, state, audit=None)
    told = FolderState(world.lan_mail, NOW, LAST_MAIL, quiet_since=NOW, told_at=NOW)
    await store.save(world.tenant_a, world.ws_a, told, audit=None)

    assert await store.states(world.tenant_a, world.ws_a) == {world.lan_mail: told}
    assert await store.states(world.tenant_b, world.ws_b) == {}
    # Tenant A's other workspaces see nothing of this one's either.
    assert await store.states(world.tenant_a, uuid.uuid4()) == {}
    async with app_engine.connect() as conn:
        # A connection that never bound a tenant reads nothing.
        assert await conn.scalar(sa.text("SELECT count(*) FROM platform.mail_folder_watch")) == 0
        await conn.rollback()
        # Bound to tenant B, a row naming tenant A cannot be written either.
        async with conn.begin():
            await conn.execute(
                sa.text(
                    "SELECT set_config('app.tenant_id', :t, true),"
                    " set_config('app.workspace_id', :w, true)"
                ),
                {"t": str(world.tenant_b), "w": str(world.ws_b)},
            )
            with pytest.raises(sa.exc.DBAPIError, match="row-level security"):
                await conn.execute(
                    sa.text(
                        "INSERT INTO platform.mail_folder_watch"
                        " (tenant_id, workspace_id, folder, first_seen_at)"
                        " VALUES (:t, :w, 'x@a.example', now())"
                    ),
                    {"t": world.tenant_a, "w": world.ws_a},
                )


async def test_a_folder_forgotten_is_forgotten_in_its_own_workspace_only(
    world: World, sessions: async_sessionmaker[AsyncSession], app_engine: AsyncEngine
) -> None:
    """Review: a folder no longer read is deleted, and
    neither the call nor a bare DELETE bound to tenant B reaches A's rows."""
    store = SqlMailFolderWatch(sessions)
    other = "other@a.example"
    for tenant, ws, folder in (
        (world.tenant_a, world.ws_a, world.lan_mail),
        (world.tenant_a, world.ws_a, other),
        (world.tenant_b, world.ws_b, world.lan_mail),
    ):
        await store.save(tenant, ws, FolderState(folder=folder, first_seen_at=NOW), audit=None)

    await store.forget(world.tenant_a, world.ws_a, {world.lan_mail})
    assert set(await store.states(world.tenant_a, world.ws_a)) == {other}
    assert set(await store.states(world.tenant_b, world.ws_b)) == {world.lan_mail}

    await store.forget(world.tenant_b, world.ws_b, {other})
    async with app_engine.connect() as conn, conn.begin():
        await conn.execute(
            sa.text(
                "SELECT set_config('app.tenant_id', :t, true),"
                " set_config('app.workspace_id', :w, true)"
            ),
            {"t": str(world.tenant_b), "w": str(world.ws_b)},
        )
        deleted = await conn.execute(
            sa.text("DELETE FROM platform.mail_folder_watch WHERE folder = :f"), {"f": other}
        )
        assert deleted.rowcount == 0
    assert set(await store.states(world.tenant_a, world.ws_a)) == {other}


async def test_the_outbound_folders_state_is_kept_changed_and_unknown_again(
    world: World, sessions: async_sessionmaker[AsyncSession]
) -> None:
    """Shared ticket 03: the column `597d29cfbcec` adds round-trips through
    the store, from unknown to connected to not and back to unknown."""
    store = SqlMailFolderWatch(sessions)
    for connected in (None, True, False, None):
        state = FolderState(world.lan_mail, NOW, LAST_MAIL, outbox_connected=connected)
        await store.save(world.tenant_a, world.ws_a, state, audit=None)
        assert await store.states(world.tenant_a, world.ws_a) == {world.lan_mail: state}


async def test_a_folder_is_stored_lowercase_and_a_told_spell_was_found(
    world: World, migrator: AsyncEngine
) -> None:
    for folder, quiet_since, told_at in (
        ("Lan@A.example", None, None),
        ("lan@a.example", None, NOW),
    ):
        with pytest.raises(IntegrityError):
            async with migrator.begin() as conn:
                await conn.execute(
                    sa.text(
                        "INSERT INTO platform.mail_folder_watch"
                        " (tenant_id, workspace_id, folder, first_seen_at, quiet_since, told_at)"
                        " VALUES (:t, :w, :f, now(), :q, :told)"
                    ),
                    {
                        "t": world.tenant_a,
                        "w": world.ws_a,
                        "f": folder,
                        "q": quiet_since,
                        "told": told_at,
                    },
                )


async def test_a_tenant_may_hold_its_own_mail_watch_version(migrator: AsyncEngine) -> None:
    async with migrator.connect() as conn:
        definition = await conn.scalar(
            sa.text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
                " WHERE conname = 'ck_rule_versions_key'"
            )
        )
    assert "'mail_watch'::text" in str(definition)


async def test_a_quiet_folder_is_told_to_its_own_tenants_admin_only(
    world: World,
    sessions: async_sessionmaker[AsyncSession],
    migrator: AsyncEngine,
    tmp_path: Path,
) -> None:
    folder = tmp_path / world.lan_mail
    folder.mkdir()
    mail = folder / "2026-11-20.eml"
    mail.write_bytes(b"x")
    os.utime(mail, (LAST_MAIL.timestamp(), LAST_MAIL.timestamp()))
    holders = SqlScopeHolders(sessions)
    watch = MailFolderWatch(
        folder=LocalDropFolder(tmp_path),
        workspaces=(
            WatchedWorkspace(
                world.tenant_a,
                world.ws_a,
                HolderMailboxes(holders, world.tenant_a, world.ws_a, frozenset({READS})),
            ),
            WatchedWorkspace(
                world.tenant_b,
                world.ws_b,
                HolderMailboxes(holders, world.tenant_b, world.ws_b, frozenset({READS})),
            ),
        ),
        states=SqlMailFolderWatch(sessions),
        book=mail_watch_book(POLICY, SqlRuleVersionLookup(sessions)),
        admins=holders,
        notices=SqlNotificationRepository(sessions),
        ids=_Ids(),
    )

    assert (await watch.tick(NOW)).quiet == {world.tenant_a: 1, world.tenant_b: 0}
    await watch.tick(NOW)

    async with migrator.connect() as conn:
        notices = (
            await conn.execute(
                sa.text(
                    "SELECT tenant_id, recipient_user_id, source_key, body"
                    " FROM platform.notifications WHERE tenant_id IN (:a, :b)"
                ),
                {"a": world.tenant_a, "b": world.tenant_b},
            )
        ).all()
        audit = (
            await conn.execute(
                sa.text(
                    "SELECT tenant_id, actor_id, action, resource_id FROM platform.audit_events"
                    " WHERE tenant_id IN (:a, :b) AND resource_type = 'mail_folder'"
                ),
                {"a": world.tenant_a, "b": world.tenant_b},
            )
        ).all()
    assert [(n.tenant_id, n.recipient_user_id) for n in notices] == [(world.tenant_a, world.an)]
    assert notices[0].source_key.startswith(f"platform.mail_folder.quiet:{world.lan_mail}:")
    assert world.lan_mail in notices[0].body
    assert [(a.tenant_id, a.actor_id, a.action, a.resource_id) for a in audit] == [
        (
            world.tenant_a,
            system_actor(MAIL_FOLDER_WATCH_LANE).value,
            "platform.mail_folder.quiet",
            world.lan_mail,
        )
    ]


class _Ids:
    def new_uuid(self) -> uuid.UUID:
        return uuid.uuid4()
