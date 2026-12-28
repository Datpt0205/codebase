"""The `mail_folder_watch` lane: a person's mail folder with no new mail is
told to an administrator.

Every person's flow writes their mail into their own folder of the one drop
folder every DW reads. When a flow stops (Power Automate turns one off after
14 days of failures or 90 idle days), the folder stops filling and every
lane keeps ticking over it: `DwLaneStale` sees a lane stop, the host's
watchdog sees OneDrive stop, and neither sees one person's flow die. Which DW
reads a folder is each context's lane; whether mail still arrives in it is
one question for every DW, so it is the platform's.

**Which folders.** For each workspace a mail drop runs in, the folders of the
members holding a scope a mail-drop lane reads by (`FolderOwnersPort`, asked
each tick): a folder nobody reading owns is not watched, as it is not read.
A watched folder with no file yet is counted from the tick it was first
watched, so a flow never set up is found like one that stopped. A folder no
longer read (its owner left or lost the scope) is forgotten on the next
tick: read again, it is counted afresh from its newest file, so a spell told
months ago neither silences today's admins nor ends with a "có thư lại".

**When.** A folder is quiet once no file newer than its newest has arrived
for the working time the tenant's `mail_watch` policy allows
(`MailWatchPolicy.quiet`): a night or a weekend adds nothing.

**Told once per quiet spell**, to the members holding `platform.members.write`
in that workspace (the people who administer whose mailbox is whose), under
the key ``platform.mail_folder.quiet:<folder>:<since>``: the inbox delivers a
key once, and the stored state (`told_at`) keeps a later tick from asking
again. A file arriving after that is told too ("có thư lại"), and the spell
ends. The notice names the folder (a mailbox address) and times, never the
subject or sender of any mail. Its times are Việt Nam time and say so, as
every time a person reads here does; the policy's zone only counts the
working hours. Nobody to tell is logged and asked again on
the next tick. Each telling is audited as the lane (`system:mail_folder_watch`)
in the transaction that records it.

**The outbound folder too**: only the worker sees the
share the people's flows send from, so each tick also records whether each
watched person's outbound folder is connected (`OutboxFoldersPort`), for
the admin's page of each mailbox. Nothing is told of it: a send that finds
no folder tells its own sender. Where the worker has no outbox share, or
the share cannot be read now (gone, refused, a network error), the state
says unknown (None), never "not connected", and the inbound watch goes on:
an informational fact never ends the tick.

One failing workspace ends the tick (the lane's clean-tick gauge then stops,
and `DwLaneStale` says so); a tenant's `mail_watch` version that no longer
reads is such a failure, never a fall back to the platform's number.
"""

from __future__ import annotations

import dataclasses
import logging
import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Final, Protocol
from zoneinfo import ZoneInfo

from dw_kernel.ids import TenantId, WorkspaceId
from dw_kernel.ports import IdGenerator
from dw_platform.application.access_context import AccessContext
from dw_platform.application.drop_folder import DropFolderPort, DroppedFile, FolderOwnersPort
from dw_platform.application.membership_admin import MEMBERS_WRITE
from dw_platform.application.rule_versions import ContextScope, Resolved, RuleScope
from dw_platform.domain.audit import AuditEvent, lane_audit_event, system_actor
from dw_platform.domain.mail_watch import POLICY_ID, MailWatchPolicy

logger = logging.getLogger("dw_platform.mail_folder_watch")

MAIL_FOLDER_WATCH_LANE: Final = "mail_folder_watch"
_RESOURCE: Final = "mail_folder"
_SHOWN: Final = ZoneInfo("Asia/Ho_Chi_Minh")
# Where a notice opens: the admin's page of each mailbox.
MAILBOXES_PAGE: Final = "/admin/mailboxes"


class Told(StrEnum):
    QUIET = "quiet"
    BACK = "back"


@dataclass(frozen=True, slots=True)
class FolderState:
    """What the lane knows of one folder of one workspace: when it was first
    watched, its newest file, when it was found quiet and when that was told,
    and whether the same person's outbound folder is connected (None:
    unknown, no outbox share here)."""

    folder: str
    first_seen_at: datetime
    last_file_at: datetime | None = None
    quiet_since: datetime | None = None
    told_at: datetime | None = None
    outbox_connected: bool | None = None

    @property
    def since(self) -> datetime:
        """Where the quiet time is counted from."""
        return self.first_seen_at if self.last_file_at is None else self.last_file_at


class FolderStatesPort(Protocol):
    async def states(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> Mapping[str, FolderState]:
        """The workspace's stored states, by folder."""
        ...

    async def save(
        self,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID,
        state: FolderState,
        *,
        audit: AuditEvent | None,
    ) -> None:
        """Insert or replace ``state``, with ``audit`` in the same transaction."""
        ...

    async def forget(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, folders: Collection[str]
    ) -> None:
        """Delete the workspace's states of ``folders``."""
        ...


class OutboxFoldersPort(Protocol):
    def connected(self, mailbox: str) -> bool:
        """Whether ``mailbox`` has an outbound folder (`OutboxFolderPort.connected`);
        may raise `OSError` when the share cannot be read."""
        ...

    def reachable(self) -> bool:
        """Whether the share itself is there: without it, no folder is
        "not connected", only unknown."""
        ...


class PolicyBookPort(Protocol):
    async def current(self, scope: RuleScope, key: str) -> Resolved: ...


class FolderAdminsPort(Protocol):
    async def holding(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, scopes: frozenset[str]
    ) -> list[uuid.UUID]: ...


class NoticePort(Protocol):
    async def deliver(
        self,
        context: AccessContext,
        *,
        recipients: Sequence[uuid.UUID],
        source_key: str,
        title: str,
        body: str,
        link: str | None,
    ) -> None: ...


@dataclass(frozen=True)
class WatchedWorkspace:
    """A workspace a mail drop runs in, and whose folders its lanes read.
    ``tenant_id`` and ``workspace_id`` come from the host's configuration,
    the same pair the mail-drop lanes store into."""

    tenant_id: uuid.UUID
    workspace_id: uuid.UUID
    owners: FolderOwnersPort


@dataclass(frozen=True, slots=True)
class WatchTick:
    """Per tenant, how many of its watched folders are quiet now."""

    quiet: Mapping[uuid.UUID, int]


def step(
    state: FolderState, newest: datetime | None, now: datetime, policy: MailWatchPolicy
) -> tuple[FolderState, Told | None]:
    """One folder's next state, given its newest file now, and what is owed
    to be told: the quiet spell (until it is told) or its end (once, when it
    was told)."""
    if newest is not None and (state.last_file_at is None or newest > state.last_file_at):
        ended = dataclasses.replace(state, last_file_at=newest, quiet_since=None, told_at=None)
        if state.told_at is not None:
            return ended, Told.BACK
        state = ended
    if state.quiet_since is None and policy.quiet(state.since, now):
        state = dataclasses.replace(state, quiet_since=now)
    if state.quiet_since is not None and state.told_at is None:
        return state, Told.QUIET
    return state, None


def newest_by_folder(files: Iterable[DroppedFile]) -> dict[str, datetime]:
    """The newest file's time in each subfolder, by its name lowercase (as
    `OwnedFolders` compares it); a file in the root belongs to no one."""
    newest: dict[str, datetime] = {}
    for dropped in files:
        if not dropped.folder:
            continue
        name = dropped.folder.lower()
        if name not in newest or dropped.modified_at > newest[name]:
            newest[name] = dropped.modified_at
    return newest


@dataclass(frozen=True)
class MailFolderWatch:
    folder: DropFolderPort
    workspaces: Sequence[WatchedWorkspace]
    states: FolderStatesPort
    book: PolicyBookPort
    admins: FolderAdminsPort
    notices: NoticePort
    ids: IdGenerator
    # The share the people's flows send from, where this host has one.
    outbox: OutboxFoldersPort | None = None

    async def tick(self, now: datetime) -> WatchTick:
        newest = newest_by_folder(await self.folder.files())
        quiet: dict[uuid.UUID, int] = {}
        for watched in self.workspaces:
            found = await self._watch(watched, newest, now)
            quiet[watched.tenant_id] = quiet.get(watched.tenant_id, 0) + found
        return WatchTick(quiet)

    async def _watch(
        self, watched: WatchedWorkspace, newest: Mapping[str, datetime], now: datetime
    ) -> int:
        """Step every owned folder of one workspace, forget the folders no
        longer owned; how many are quiet."""
        tenant, workspace = watched.tenant_id, watched.workspace_id
        scope = ContextScope(TenantId(tenant), WorkspaceId(workspace))
        policy = (await self.book.current(scope, POLICY_ID)).policy
        assert isinstance(policy, MailWatchPolicy)
        stored = await self.states.states(tenant, workspace)
        owned = await watched.owners.addresses()
        if gone := stored.keys() - owned:
            await self.states.forget(tenant, workspace, gone)
        quiet = 0
        for folder in sorted(owned):
            before = stored.get(folder)
            state, owed = step(
                before or FolderState(folder=folder, first_seen_at=now),
                newest.get(folder),
                now,
                policy,
            )
            connected = self._outbound(folder)
            if state.outbox_connected != connected:
                state = dataclasses.replace(state, outbox_connected=connected)
            audit = None
            if owed is not None:
                # The spell told of: this one, or the one a new file just ended.
                spell = state.since if owed is Told.QUIET or before is None else before.since
                told = await self._tell(watched, state, spell, owed, policy)
                if told:
                    if owed is Told.QUIET:
                        state = dataclasses.replace(state, told_at=now)
                    audit = self._audited(watched, state, spell, owed, policy, told, now)
            if state != before:
                await self.states.save(tenant, workspace, state, audit=audit)
            quiet += state.quiet_since is not None
        return quiet

    def _outbound(self, folder: str) -> bool | None:
        """Whether ``folder``'s outbound folder is connected; None when it
        cannot be known (no share here, or the share cannot be read now)."""
        if self.outbox is None:
            return None
        try:
            if self.outbox.connected(folder):
                return True
            return False if self.outbox.reachable() else None
        except OSError:
            logger.warning(
                "mail_folder_watch: the outbox share could not be read; outbound state unknown",
                exc_info=True,
            )
            return None

    async def _tell(
        self,
        watched: WatchedWorkspace,
        state: FolderState,
        spell: datetime,
        owed: Told,
        policy: MailWatchPolicy,
    ) -> int:
        """Deliver what is owed; how many were told (0: nobody to tell)."""
        recipients = await self.admins.holding(
            watched.tenant_id, watched.workspace_id, frozenset({MEMBERS_WRITE})
        )
        if not recipients:
            logger.error(
                "mail_folder_watch: a folder of workspace %s is %s and no one administers its"
                " members",
                watched.workspace_id,
                owed.value,
            )
            return 0
        if owed is Told.QUIET:
            source_key = f"platform.mail_folder.quiet:{state.folder}:{spell.isoformat()}"
            last = (
                f"thư cuối lúc {_local(state.last_file_at)}"
                if state.last_file_at is not None
                else f"chưa có thư nào từ khi DW bắt đầu theo dõi lúc {_local(spell)}"
            )
            title = "Hộp thư không có thư mới"
            body = (
                f"Thư mục thư của {state.folder} không có thư mới sau"
                f" {policy.quiet_after_working_hours} giờ làm việc ({last}). Luồng Power"
                " Automate của hộp thư này có thể đã dừng: nhờ người dùng hộp thư mở lại"
                " luồng và kiểm tra."
            )
        else:
            assert state.last_file_at is not None
            source_key = (
                f"platform.mail_folder.back:{state.folder}:{state.last_file_at.isoformat()}"
            )
            title = "Hộp thư đã có thư lại"
            body = (
                f"Thư mục thư của {state.folder} đã nhận thư mới lúc {_local(state.last_file_at)}."
            )
        await self.notices.deliver(
            AccessContext(
                tenant_id=watched.tenant_id,
                workspace_id=watched.workspace_id,
                principal_id=system_actor(MAIL_FOLDER_WATCH_LANE).value,
                roles=frozenset(),
                scopes=frozenset(),
                plan_id="background",
            ),
            recipients=recipients,
            source_key=source_key,
            title=title,
            body=body,
            link=MAILBOXES_PAGE,
        )
        return len(recipients)

    def _audited(
        self,
        watched: WatchedWorkspace,
        state: FolderState,
        spell: datetime,
        owed: Told,
        policy: MailWatchPolicy,
        told: int,
        now: datetime,
    ) -> AuditEvent:
        return lane_audit_event(
            lane=MAIL_FOLDER_WATCH_LANE,
            event_id=self.ids.new_uuid(),
            tenant_id=TenantId(watched.tenant_id),
            workspace_id=WorkspaceId(watched.workspace_id),
            action=f"platform.mail_folder.{owed.value}",
            resource_type=_RESOURCE,
            resource_id=state.folder,
            occurred_at=now,
            details={
                "quiet_from": spell.isoformat(),
                "rules": policy.ref,
                "told": told,
            },
        )


def _local(at: datetime) -> str:
    return f"{at.astimezone(_SHOWN).strftime('%H:%M %d/%m/%Y')} (giờ Việt Nam)"
