"""A mailbox's last sends, read from a context's own table of sent mail. Each context's
`MailboxSendsPort` adapter calls
`read_mailbox_sends` with its own table, in its own tenant session: the
context owns the table and the platform owns what "a mailbox's last send"
means, so the workers cannot answer it two ways.

The table is a context's queue of mails sent through the people's outbound
folders (`sales.outbound_mails`, `purchasing.rfq_mails`): a `mailbox`
(lowercase), a `status` (`sent`, `failed`, `stalled`, ...), the `error` of
one that failed and when it was `settled_at`. Only reasons of the mailbox's
own flow count as a failure (`SendFailure`); RLS bounds the rows to the
session's tenant and workspace, and the query names them again.
"""

from __future__ import annotations

import uuid
from typing import Final, get_args

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from dw_platform.application.mailbox_status import MailboxSends, SendFailure

_FAILURES: Final = tuple(get_args(SendFailure))


async def read_mailbox_sends(
    session: AsyncSession, table: sa.Table, tenant_id: uuid.UUID, workspace_id: uuid.UUID
) -> dict[str, MailboxSends]:
    c = table.c
    scope = (c.tenant_id == tenant_id, c.workspace_id == workspace_id)
    sent = await session.execute(
        sa.select(c.mailbox, sa.func.max(c.settled_at))
        .where(*scope, c.status == "sent")
        .group_by(c.mailbox)
    )
    found = {row[0]: MailboxSends(last_sent_at=row[1]) for row in sent}
    failed = await session.execute(
        sa.select(c.mailbox, c.settled_at, c.error)
        .where(*scope, c.status.in_(("failed", "stalled")), c.error.in_(_FAILURES))
        .order_by(c.mailbox, c.settled_at.desc())
        .distinct(c.mailbox)
    )
    for box, at, error in failed:
        last_sent = found[box].last_sent_at if box in found else None
        found[box] = MailboxSends(last_sent_at=last_sent, last_failed_at=at, last_failed=error)
    return found
