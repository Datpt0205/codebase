"""Each mailbox's state, inbound and outbound: the admin's page.

Every person's flow writes their mail into their own folder of the one drop
folder and sends from their own outbound folder. Until this page, an admin
learned a flow was missing from a failed send or from a person who noticed.

**Whose mailboxes.** The members of the caller's workspace holding a scope a
context's mail-drop lane reads by (`readers`, registered at the composition
root per context whose mailbox is stored here), with a sign-in address: the
same holders the `mail_folder_watch` lane watches, read through the same
`holding`, so the page and the lane cannot disagree on whose folder is read.
Which DW reads each folder is the contexts whose scopes the person holds.

**Inbound and the outbound folder** are what the `mail_folder_watch` lane
stored (`FolderState`): only the worker sees the share, the API never does.
**The last send** is each context's own fact (the worker's mails to a customer,
a second worker's RFQs), answered through `MailboxSendsPort` from its own table; the
platform never reads a context's tables.

Read under `platform.members.write`, the scope whose holders the watch tells
of a quiet folder, so whoever is told can open the page. Only the caller's
own tenant and workspace are asked, from the verified access context. No
subject, sender or body of any mail is read here.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from dw_platform.application.access_context import AccessContext
from dw_platform.application.directory import WorkspaceMember
from dw_platform.application.mail_folder_watch import FolderState
from dw_platform.application.membership_admin import MEMBERS_WRITE
from dw_platform.application.ports import AuthorizationPort

# Why a send failed, as far as it is the mailbox's flow: no outbound folder,
# the job not written there, the flow's receipt said failed, no receipt in
# time, or the job still lay there and DW took it back. A context's other
# reasons (a file gone before it was sent) are not the mailbox's and are not
# answered.
SendFailure = Literal["not_connected", "write_failed", "flow_failed", "no_receipt", "withdrawn"]


@dataclass(frozen=True, slots=True)
class MailboxSends:
    """One context's last mail sent from a mailbox, and its last that failed."""

    last_sent_at: datetime | None = None
    last_failed_at: datetime | None = None
    last_failed: SendFailure | None = None


class MailboxSendsPort(Protocol):
    async def sends(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> Mapping[str, MailboxSends]:
        """The workspace's sends by mailbox (lowercase); a mailbox that never
        sent is absent."""
        ...


class MembersPort(Protocol):
    async def list_members(self, context: AccessContext) -> list[WorkspaceMember]: ...


class HoldersPort(Protocol):
    async def holding(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, scopes: frozenset[str]
    ) -> list[uuid.UUID]: ...


class WatchStatesPort(Protocol):
    async def states(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> Mapping[str, FolderState]: ...


@dataclass(frozen=True, slots=True)
class Mailbox:
    """One person's mailbox as the page shows it. ``watch`` is None until the
    lane has looked at the folder (or where no lane reads the drop folder);
    ``sends`` lists, by context key, the contexts that sent from it."""

    user_id: uuid.UUID
    display_name: str
    mailbox: str
    read_by: tuple[str, ...]
    watch: FolderState | None
    sends: tuple[tuple[str, MailboxSends], ...]


@dataclass(frozen=True)
class MailboxStatus:
    authz: AuthorizationPort
    members: MembersPort
    holders: HoldersPort
    watch: WatchStatesPort
    # Per context key, the scopes its mail-drop lane reads folders by.
    readers: Mapping[str, frozenset[str]]
    # Per context key, its last sends.
    sends: Mapping[str, MailboxSendsPort]

    async def mailboxes(self, context: AccessContext) -> list[Mailbox]:
        """The caller's workspace's read mailboxes, by name."""
        await self.authz.require(
            context=context,
            action=MEMBERS_WRITE,
            resource_type="workspace",
            resource_id=str(context.workspace_id),
        )
        tenant, workspace = context.tenant_id, context.workspace_id
        read_by: dict[uuid.UUID, list[str]] = {}
        for key, scopes in self.readers.items():
            for user in await self.holders.holding(tenant, workspace, scopes):
                read_by.setdefault(user, []).append(key)
        if not read_by:
            return []
        states = await self.watch.states(tenant, workspace)
        sent = {key: await port.sends(tenant, workspace) for key, port in self.sends.items()}
        found: list[Mailbox] = []
        for member in await self.members.list_members(context):
            if member.user_id not in read_by or not member.email:
                continue
            box = member.email.lower()
            found.append(
                Mailbox(
                    user_id=member.user_id,
                    display_name=member.display_name,
                    mailbox=box,
                    read_by=tuple(read_by[member.user_id]),
                    watch=states.get(box),
                    sends=tuple((key, by[box]) for key, by in sent.items() if box in by),
                )
            )
        return found
