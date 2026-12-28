"""Each mailbox's state, inbound and outbound: /api/v1/admin/mailboxes.

The service in `dw_platform.application.mailbox_status` owns every rule:
`platform.members.write` to read, the tenant and workspace from the verified
access context, whose mailboxes from the scopes each DW's mail-drop lane
reads by. A route shapes the answer. No subject, sender or body of any mail
is in it: addresses, times and reasons only.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from dw_api.dependencies.auth import RequireAccessContext
from dw_api.dependencies.services import RequireContainer
from dw_kernel.errors import InfrastructureError
from dw_platform.application.mailbox_status import Mailbox, MailboxStatus, SendFailure

router = APIRouter(prefix="/admin/mailboxes", tags=["admin"])


class MailboxSendView(BaseModel):
    # The context's key (`sales`), worded by the page.
    context: str
    last_sent_at: datetime | None
    last_failed_at: datetime | None
    # Why the last failed send failed, when it was the mailbox's flow.
    last_failed: SendFailure | None


class MailboxView(BaseModel):
    user_id: UUID
    display_name: str
    mailbox: str
    # The contexts (`sales`) whose lane reads this folder.
    read_by: list[str]
    # Null until the watch lane has looked at the folder.
    watched_since: datetime | None
    last_mail_at: datetime | None
    # Set while the folder has had no new mail past the tenant's working hours.
    quiet_since: datetime | None
    # Null: unknown (not looked at yet, or the worker has no outbox share).
    outbox_connected: bool | None
    sends: list[MailboxSendView]


def _service(container: RequireContainer) -> MailboxStatus:
    if container.mailbox_status is None:
        raise InfrastructureError("database is not configured")
    return container.mailbox_status


def _view(box: Mailbox) -> MailboxView:
    watch = box.watch
    return MailboxView(
        user_id=box.user_id,
        display_name=box.display_name,
        mailbox=box.mailbox,
        read_by=list(box.read_by),
        watched_since=None if watch is None else watch.first_seen_at,
        last_mail_at=None if watch is None else watch.last_file_at,
        quiet_since=None if watch is None else watch.quiet_since,
        outbox_connected=None if watch is None else watch.outbox_connected,
        sends=[
            MailboxSendView(
                context=key,
                last_sent_at=sends.last_sent_at,
                last_failed_at=sends.last_failed_at,
                last_failed=sends.last_failed,
            )
            for key, sends in box.sends
        ],
    )


@router.get("", response_model=list[MailboxView])
async def list_mailboxes(
    context: RequireAccessContext, container: RequireContainer
) -> list[MailboxView]:
    """The workspace's members whose mail a DW reads, by name, each with its
    inbound folder, outbound folder and last sends."""
    return [_view(box) for box in await _service(container).mailboxes(context)]
