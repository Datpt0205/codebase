"""Shared ticket 01: a person's mail folder with no new mail is told to an
administrator, once per quiet spell, counted in working hours.

The world here is in memory: the drop folder's files, the owners each
workspace's lanes read, the stored states, the inbox (which delivers a key
once per recipient, as `platform.deliver_notification` does) and the
tenant's own versions. The policy is the platform's file as shipped: 8
working hours, Monday to Friday, 08:00 to 17:00 in Asia/Ho_Chi_Minh.
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from dw_platform.adapters.mail_watch_policy import load_mail_watch_policy, mail_watch_book
from dw_platform.application.access_context import AccessContext
from dw_platform.application.drop_folder import DroppedFile
from dw_platform.application.mail_folder_watch import (
    MAIL_FOLDER_WATCH_LANE,
    FolderState,
    MailFolderWatch,
    WatchedWorkspace,
)
from dw_platform.application.membership_admin import MEMBERS_WRITE
from dw_platform.application.rule_versions import RuleScope, RuleVersion
from dw_platform.domain.audit import AuditEvent, system_actor

POLICY = Path(__file__).resolve().parents[5] / "configs" / "policies" / "mail_watch@1.0.0.yaml"
HANOI = ZoneInfo("Asia/Ho_Chi_Minh")

TENANT_A, WS_A = uuid.uuid4(), uuid.uuid4()
TENANT_B, WS_B = uuid.uuid4(), uuid.uuid4()
ADMIN_A, ADMIN_B = uuid.uuid4(), uuid.uuid4()
LAN = "lan@a.example"
MAI = "mai@b.example"


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """A moment of November 2026, local time: the 27th is a Friday."""
    return datetime(2026, 11, day, hour, minute, tzinfo=HANOI)


@dataclass
class Folder:
    """`DropFolderPort`: the files every flow wrote, one subfolder each."""

    dropped: list[DroppedFile] = field(default_factory=list)

    def drop(self, folder: str, when: datetime) -> None:
        self.dropped.append(DroppedFile(f"{uuid.uuid4()}.eml", 100, when, folder))

    async def files(self) -> Sequence[DroppedFile]:
        return list(self.dropped)

    async def read(self, dropped: DroppedFile, limit: int) -> bytes:
        raise NotImplementedError("not exercised by the watch")


@dataclass
class Owners:
    held: set[str]

    async def addresses(self) -> frozenset[str]:
        return frozenset(self.held)


@dataclass
class States:
    rows: dict[tuple[uuid.UUID, uuid.UUID], dict[str, FolderState]] = field(default_factory=dict)
    audit: list[AuditEvent] = field(default_factory=list)

    async def states(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> Mapping[str, FolderState]:
        return dict(self.rows.get((tenant_id, workspace_id), {}))

    async def save(
        self,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID,
        state: FolderState,
        *,
        audit: AuditEvent | None,
    ) -> None:
        if audit is not None:
            assert (audit.tenant_id.value, audit.workspace_id.value) == (tenant_id, workspace_id)
            self.audit.append(audit)
        self.rows.setdefault((tenant_id, workspace_id), {})[state.folder] = state

    async def forget(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, folders: Collection[str]
    ) -> None:
        rows = self.rows.get((tenant_id, workspace_id), {})
        for folder in folders:
            rows.pop(folder, None)


@dataclass
class Admins:
    by_workspace: dict[tuple[uuid.UUID, uuid.UUID], list[uuid.UUID]]
    asked: list[frozenset[str]] = field(default_factory=list)

    async def holding(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, scopes: frozenset[str]
    ) -> list[uuid.UUID]:
        self.asked.append(scopes)
        return list(self.by_workspace.get((tenant_id, workspace_id), []))


@dataclass(frozen=True)
class Delivered:
    tenant_id: uuid.UUID
    workspace_id: uuid.UUID
    recipients: tuple[uuid.UUID, ...]
    source_key: str
    title: str
    body: str
    link: str | None


@dataclass
class Inbox:
    """Delivers a key once per recipient, as `platform.deliver_notification`
    does (`uq_notifications_recipient_user_id_source_key`)."""

    delivered: list[Delivered] = field(default_factory=list)

    async def deliver(
        self,
        context: AccessContext,
        *,
        recipients: Sequence[uuid.UUID],
        source_key: str,
        title: str,
        body: str,
        link: str | None,
    ) -> None:
        assert context.principal_id == system_actor(MAIL_FOLDER_WATCH_LANE).value
        had = {r for d in self.delivered if d.source_key == source_key for r in d.recipients}
        new = tuple(r for r in recipients if r not in had)
        if not new:
            return
        self.delivered.append(
            Delivered(
                context.tenant_id,
                context.workspace_id,
                new,
                source_key,
                title,
                body,
                link,
            )
        )


@dataclass
class Versions:
    """`RuleVersionLookupPort`: each tenant's approved `mail_watch` document."""

    approved_docs: dict[uuid.UUID, dict[str, object]] = field(default_factory=dict)

    async def approved(self, scope: RuleScope, key: str) -> RuleVersion | None:
        document = self.approved_docs.get(scope.tenant_id.value)
        if document is None or key != "mail_watch":
            return None
        return RuleVersion(
            version_id=uuid.uuid4(),
            key=key,
            version="9.0.0",
            document=document,
            status="approved",
            proposed_by=uuid.uuid4(),
            proposed_at=at(1, 9),
            decided_by=uuid.uuid4(),
            decided_at=at(1, 10),
        )

    async def find(self, scope: RuleScope, key: str, version: str) -> RuleVersion | None:
        raise NotImplementedError("not exercised by the watch")


class Ids:
    def new_uuid(self) -> uuid.UUID:
        return uuid.uuid4()


@dataclass
class World:
    folder: Folder
    owners_a: Owners
    owners_b: Owners
    states: States
    admins: Admins
    inbox: Inbox
    versions: Versions
    watch: MailFolderWatch

    async def tick(self, now: datetime) -> Mapping[uuid.UUID, int]:
        return (await self.watch.tick(now)).quiet

    def told(self, kind: str) -> list[Delivered]:
        return [
            d
            for d in self.inbox.delivered
            if d.source_key.startswith(f"platform.mail_folder.{kind}:")
        ]


@pytest.fixture
def world() -> World:
    folder, states, inbox, versions = Folder(), States(), Inbox(), Versions()
    # Tenant B's workspace reads nobody's mail until a test says it does.
    owners_a, owners_b = Owners({LAN}), Owners(set())
    admins = Admins({(TENANT_A, WS_A): [ADMIN_A], (TENANT_B, WS_B): [ADMIN_B]})
    watch = MailFolderWatch(
        folder=folder,
        workspaces=(
            WatchedWorkspace(TENANT_A, WS_A, owners_a),
            WatchedWorkspace(TENANT_B, WS_B, owners_b),
        ),
        states=states,
        book=mail_watch_book(POLICY, versions),
        admins=admins,
        notices=inbox,
        ids=Ids(),
    )
    return World(folder, owners_a, owners_b, states, admins, inbox, versions, watch)


def test_the_shipped_policy_reads() -> None:
    policy = load_mail_watch_policy(POLICY)
    assert policy.ref == "mail_watch@1.0.0"
    assert policy.quiet_after_working_hours == 8


async def test_a_folder_quiet_past_its_working_hours_is_told_once(world: World) -> None:
    # Lan's last mail at 13:00 Thursday: four working hours that day, the
    # other four end at 12:00 Friday.
    world.folder.drop(LAN, at(26, 13))
    assert (await world.tick(at(27, 11, 45)))[TENANT_A] == 0
    assert world.told("quiet") == []

    assert (await world.tick(at(27, 12, 0)))[TENANT_A] == 1
    assert (await world.tick(at(27, 12, 15)))[TENANT_A] == 1
    assert (await world.tick(at(30, 9, 0)))[TENANT_A] == 1

    (told,) = world.told("quiet")
    assert told.recipients == (ADMIN_A,)
    assert LAN in told.body and "8 giờ làm việc" in told.body
    # Shared ticket 03: the notice opens the page of each mailbox.
    assert told.link == "/admin/mailboxes"
    assert world.admins.asked[-1] == frozenset({MEMBERS_WRITE})
    (event,) = world.states.audit
    assert event.action == "platform.mail_folder.quiet"
    assert event.actor_id == system_actor(MAIL_FOLDER_WATCH_LANE)
    assert event.details["actor"] == "system:mail_folder_watch"
    assert event.details["rules"] == "mail_watch@1.0.0"
    state = world.states.rows[(TENANT_A, WS_A)][LAN]
    assert state.quiet_since == at(27, 12) and state.told_at == at(27, 12)


async def test_a_night_and_a_weekend_do_not_count(world: World) -> None:
    # Friday 16:00: one working hour that day, then nothing until Monday.
    world.folder.drop(LAN, at(27, 16))
    await world.tick(at(30, 8, 0))
    await world.tick(at(30, 14, 59))
    assert world.told("quiet") == []
    # Monday 15:00 is the eighth working hour.
    assert (await world.tick(at(30, 15, 0)))[TENANT_A] == 1
    assert len(world.told("quiet")) == 1


async def test_a_new_file_ends_the_spell_and_says_so(world: World) -> None:
    world.folder.drop(LAN, at(25, 9))
    await world.tick(at(27, 9))
    assert len(world.told("quiet")) == 1

    world.folder.drop(LAN, at(27, 10, 5))
    assert (await world.tick(at(27, 10, 15)))[TENANT_A] == 0
    (back,) = world.told("back")
    assert back.recipients == (ADMIN_A,)
    assert "10:05 27/11/2026 (giờ Việt Nam)" in back.body
    assert [e.action for e in world.states.audit] == [
        "platform.mail_folder.quiet",
        "platform.mail_folder.back",
    ]
    state = world.states.rows[(TENANT_A, WS_A)][LAN]
    assert (state.last_file_at, state.quiet_since, state.told_at) == (at(27, 10, 5), None, None)

    # A second spell is told again, under its own key.
    await world.tick(at(30, 11))
    assert len(world.told("quiet")) == 2


async def test_a_spell_found_and_ended_before_anyone_was_told_says_nothing(
    world: World,
) -> None:
    world.admins.by_workspace.pop((TENANT_A, WS_A))
    world.folder.drop(LAN, at(25, 9))
    assert (await world.tick(at(27, 9)))[TENANT_A] == 1
    assert world.inbox.delivered == [] and world.states.audit == []

    world.folder.drop(LAN, at(27, 9, 30))
    await world.tick(at(27, 9, 45))
    assert world.inbox.delivered == []


async def test_nobody_to_tell_is_asked_again_until_somebody_is(world: World) -> None:
    world.admins.by_workspace.pop((TENANT_A, WS_A))
    world.folder.drop(LAN, at(25, 9))
    await world.tick(at(27, 9))
    assert world.told("quiet") == []
    assert world.states.rows[(TENANT_A, WS_A)][LAN].told_at is None

    world.admins.by_workspace[(TENANT_A, WS_A)] = [ADMIN_A]
    await world.tick(at(27, 9, 15))
    assert [d.recipients for d in world.told("quiet")] == [(ADMIN_A,)]


async def test_a_folder_with_no_file_is_counted_from_when_it_was_first_watched(
    world: World,
) -> None:
    await world.tick(at(26, 9))
    await world.tick(at(26, 16, 59))
    assert world.told("quiet") == []
    await world.tick(at(27, 9))
    (told,) = world.told("quiet")
    assert "chưa có thư nào" in told.body


async def test_a_folder_nobody_reading_owns_is_not_watched(world: World) -> None:
    world.folder.drop("stranger@a.example", at(2, 9))
    world.folder.drop(LAN, at(27, 9))
    await world.tick(at(27, 10))
    assert world.inbox.delivered == []
    assert set(world.states.rows[(TENANT_A, WS_A)]) == {LAN}


async def test_a_folder_no_longer_read_is_forgotten_and_counted_afresh_when_read_again(
    world: World,
) -> None:
    """Review: a told spell kept for a folder nobody reads
    would keep the admins of the day it is read again from ever being told."""
    world.folder.drop(LAN, at(25, 9))
    await world.tick(at(27, 9))
    assert [d.recipients for d in world.told("quiet")] == [(ADMIN_A,)]

    world.owners_a.held.discard(LAN)
    assert (await world.tick(at(27, 9, 15)))[TENANT_A] == 0
    assert LAN not in world.states.rows[(TENANT_A, WS_A)]

    # Read again, by a workspace whose member admin has changed, and still
    # with no new mail: the spell goes on, and today's admin is told of it.
    admin_now = uuid.uuid4()
    world.admins.by_workspace[(TENANT_A, WS_A)] = [admin_now]
    world.owners_a.held.add(LAN)
    assert (await world.tick(at(30, 9)))[TENANT_A] == 1
    assert [d.recipients for d in world.told("quiet")] == [(ADMIN_A,), (admin_now,)]


async def test_mail_that_came_while_a_folder_was_not_read_ends_no_old_spell(
    world: World,
) -> None:
    world.folder.drop(LAN, at(25, 9))
    await world.tick(at(27, 9))
    world.owners_a.held.discard(LAN)
    await world.tick(at(27, 9, 15))

    world.folder.drop(LAN, at(30, 8, 30))
    world.owners_a.held.add(LAN)
    assert (await world.tick(at(30, 9)))[TENANT_A] == 0
    assert world.told("back") == []
    state = world.states.rows[(TENANT_A, WS_A)][LAN]
    assert (state.last_file_at, state.quiet_since, state.told_at) == (at(30, 8, 30), None, None)


async def test_forgetting_a_folder_touches_only_its_own_workspace(world: World) -> None:
    world.owners_b.held.add(LAN)
    world.folder.drop(LAN, at(27, 9))
    await world.tick(at(27, 10))
    world.owners_a.held.discard(LAN)
    await world.tick(at(27, 10, 15))
    assert LAN not in world.states.rows[(TENANT_A, WS_A)]
    assert LAN in world.states.rows[(TENANT_B, WS_B)]


async def test_the_folder_name_is_compared_lowercase(world: World) -> None:
    world.folder.drop("Lan@A.example", at(27, 9))
    await world.tick(at(27, 10))
    assert world.states.rows[(TENANT_A, WS_A)][LAN].last_file_at == at(27, 9)


async def test_tenant_bs_admin_is_never_told_of_tenant_as_folder(world: World) -> None:
    world.owners_b.held.add(MAI)
    world.folder.drop(LAN, at(20, 9))
    world.folder.drop(MAI, at(27, 9))
    quiet = await world.tick(at(27, 10))
    assert quiet == {TENANT_A: 1, TENANT_B: 0}
    (told,) = world.inbox.delivered
    assert (told.tenant_id, told.workspace_id, told.recipients) == (TENANT_A, WS_A, (ADMIN_A,))
    assert LAN not in str(world.states.rows.get((TENANT_B, WS_B), {}))


async def test_the_number_is_the_tenants_own_version_else_the_platforms(world: World) -> None:
    world.versions.approved_docs[TENANT_B] = {
        **load_mail_watch_policy(POLICY).model_dump(mode="json"),
        "version": "9.0.0",
        "quiet_after_working_hours": 2,
    }
    world.owners_b.held.add(MAI)
    world.folder.drop(LAN, at(27, 8))
    world.folder.drop(MAI, at(27, 8))
    quiet = await world.tick(at(27, 10, 30))
    # Tenant B's own 2 hours have passed; tenant A runs the platform's 8.
    assert quiet == {TENANT_A: 0, TENANT_B: 1}
    (told,) = world.inbox.delivered
    assert told.tenant_id == TENANT_B and "2 giờ làm việc" in told.body
    assert world.states.audit[0].details["rules"] == "mail_watch@9.0.0"


async def test_a_notice_says_its_times_in_viet_nam_time_whatever_zone_counts_the_hours(
    world: World,
) -> None:
    """Review: a tenant whose working hours are counted
    in another zone still reads Việt Nam time, labelled (ui-quality 8)."""
    policy = load_mail_watch_policy(POLICY).model_dump(mode="json")
    world.versions.approved_docs[TENANT_A] = {
        **policy,
        "version": "9.0.0",
        "working_hours": {**policy["working_hours"], "time_zone": "Asia/Tokyo"},
    }
    world.folder.drop(LAN, at(25, 9))
    await world.tick(at(27, 9))
    (quiet,) = world.told("quiet")
    assert "thư cuối lúc 09:00 25/11/2026 (giờ Việt Nam)" in quiet.body

    world.folder.drop(LAN, at(27, 10, 5))
    await world.tick(at(27, 10, 15))
    (back,) = world.told("back")
    assert "lúc 10:05 27/11/2026 (giờ Việt Nam)." in back.body


async def test_a_folder_never_filled_says_since_when_in_viet_nam_time(world: World) -> None:
    await world.tick(at(26, 9))
    await world.tick(at(27, 9))
    (told,) = world.told("quiet")
    assert "theo dõi lúc 09:00 26/11/2026 (giờ Việt Nam)" in told.body


async def test_a_tenant_version_that_no_longer_reads_stops_the_tick(world: World) -> None:
    world.versions.approved_docs[TENANT_A] = {"quiet_after_working_hours": 0}
    with pytest.raises(ValidationError):
        await world.tick(at(27, 10))


@dataclass
class Outbox:
    """`OutboxFoldersPort`: the mailboxes whose outbound folder exists."""

    connected_boxes: set[str]
    asked: list[str] = field(default_factory=list)
    # The share's root is there (False: unmounted, as `Path.is_dir` says).
    there: bool = True
    # What reading the share raises, as a network share can (EACCES, EIO, ...).
    raises: OSError | None = None

    def connected(self, mailbox: str) -> bool:
        self.asked.append(mailbox)
        if self.raises is not None:
            raise self.raises
        return self.there and mailbox in self.connected_boxes

    def reachable(self) -> bool:
        return self.there


async def test_each_tick_records_whether_the_outbound_folder_is_connected(world: World) -> None:
    """Shared ticket 03: only the worker sees the share, so the lane keeps
    the outbound folder's state for the admin's page, and tells nobody."""
    outbox = Outbox({LAN})
    watch = dataclasses.replace(world.watch, outbox=outbox)
    world.folder.drop(LAN, at(27, 9))

    await watch.tick(at(27, 9, 15))
    assert world.states.rows[(TENANT_A, WS_A)][LAN].outbox_connected is True
    assert outbox.asked == [LAN]

    outbox.connected_boxes.clear()
    await watch.tick(at(27, 9, 30))
    assert world.states.rows[(TENANT_A, WS_A)][LAN].outbox_connected is False
    assert world.inbox.delivered == []
    assert world.states.audit == []


async def test_without_an_outbox_share_the_outbound_folder_is_unknown_not_unconnected(
    world: World,
) -> None:
    world.folder.drop(LAN, at(27, 9))
    await dataclasses.replace(world.watch, outbox=Outbox({LAN})).tick(at(27, 9, 15))
    assert world.states.rows[(TENANT_A, WS_A)][LAN].outbox_connected is True

    # The share is gone from this host: what was seen is no longer known.
    await world.tick(at(27, 9, 30))
    assert world.states.rows[(TENANT_A, WS_A)][LAN].outbox_connected is None


@pytest.mark.parametrize(
    "error", [PermissionError(13, "Access is denied"), OSError(5, "Input/output error")]
)
async def test_a_share_that_cannot_be_read_leaves_the_inbound_watch_going_and_reads_unknown(
    world: World, error: OSError
) -> None:
    """Review: `Path.is_dir` re-raises every `OSError` but
    a missing path, and the outbound state is only informational, so a share
    refusing or failing to answer must not stop a quiet notice or its save."""
    watch = dataclasses.replace(world.watch, outbox=Outbox({LAN}, raises=error))
    world.folder.drop(LAN, at(26, 13))

    assert (await watch.tick(at(27, 12, 0))).quiet[TENANT_A] == 1

    assert len(world.told("quiet")) == 1
    state = world.states.rows[(TENANT_A, WS_A)][LAN]
    assert state.told_at == at(27, 12) and state.outbox_connected is None


async def test_a_share_gone_after_startup_reads_unknown_not_unconnected(world: World) -> None:
    """An unmounted share's root answers "no such folder" for every mailbox
    under it: that is not knowing, never "Chưa nối"."""
    outbox = Outbox({LAN})
    watch = dataclasses.replace(world.watch, outbox=outbox)
    world.folder.drop(LAN, at(27, 9))
    await watch.tick(at(27, 9, 15))
    assert world.states.rows[(TENANT_A, WS_A)][LAN].outbox_connected is True

    outbox.there = False
    await watch.tick(at(27, 9, 30))
    assert world.states.rows[(TENANT_A, WS_A)][LAN].outbox_connected is None
