"""A test mail into the team's own mail sandbox, from the web: a tester plays a
customer and writes to a DW user's mailbox from a page, with no mail client and no command.

Only where the mail sandbox runs: the dev and staging stacks' Mailpit
overlay sets ``DW_TEST_MAIL_SMTP``; the customer site (its UAT and production alike)
reaches mail through the people's Power Automate flows and never runs that
overlay, and production refuses to
start with the setting at all (`ApiSettings.validate_for_profile`). Without
it there is no service and the routes answer 404.

Three questions a tester asks:

- **to whom**: the members of the caller's own workspace with an address,
  resolved here from the directory, never from the request. A mail to
  anyone else is refused: on a shared staging stack it would land in
  another tenant's inbox;
- **what to answer** (replying was the hard part): the
  mails the sandbox holds that a member of the caller's workspace sent or
  received, newest first, or those to one customer's address; picking one
  fills the reply (who writes, to whom, its subject and thread). A mail
  between people of another workspace is never listed: on a shared staging
  stack it is another tenant's;
- **send**: one mail, from any address that is not a member's (the tester
  plays a customer), with its files, as a reply when it names one;
- **send a saved mail**: a real ``.eml``
  goes in as it was written (From, Subject, Date, Message-ID, its thread's
  headers, body and files), readdressed to the one member picked: its To,
  Cc and Bcc are replaced, so it lands in no other mailbox. Read with the
  standard library only to know it is one message within the cap, with a
  sender who is not a member. **As a new mail** (a per-file
  choice, off unless asked): it gets a new Message-ID and keeps its
  In-Reply-To and References, so the same file replays as a new mail that
  still threads where it did. **As a reply**: it answers a
  mail the sandbox holds, as a typed mail can: its In-Reply-To names that
  mail and its References end with it.

Nothing here decides who may: any member may test, as any member may read
their own mailbox. The sandbox relays nothing, so no mail leaves the machine.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from email import policy
from email.errors import MessageError
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import make_msgid
from typing import Final, Protocol

from pydantic import BaseModel, ConfigDict, Field

from dw_kernel.errors import ConflictError, DomainError
from dw_platform.application.access_context import AccessContext
from dw_platform.application.directory import WorkspaceMember

# What one mail may carry, so a page cannot fill the sandbox's disk.
MAX_FILES: Final = 5
MAX_BYTES: Final = 10 * 1024 * 1024
_ADDRESS: Final = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")


class MailFile(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=255)
    data: bytes


class MailToSend(BaseModel):
    """One mail as the tester wrote it."""

    model_config = ConfigDict(frozen=True)

    from_address: str = Field(min_length=3, max_length=254)
    from_name: str = Field(default="", max_length=200)
    to: str = Field(min_length=3, max_length=254)
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(max_length=50_000)
    # The Message-ID of the mail this one answers (a mail `sent_to` listed).
    in_reply_to: str | None = Field(default=None, max_length=998)
    files: tuple[MailFile, ...] = ()


class SandboxMail(BaseModel):
    """A mail the sandbox holds, as the page lists it to reply to."""

    model_config = ConfigDict(frozen=True)

    message_id: str
    subject: str
    sender: str
    sent_at: datetime
    # Whom it went to (To and Cc), so a reply knows who answers whom.
    to: tuple[str, ...] = ()


class Recipient(BaseModel):
    model_config = ConfigDict(frozen=True)

    email: str
    display_name: str


class MembersPort(Protocol):
    """The people of the caller's workspace (`WorkspaceDirectoryPort`'s
    one question this page asks)."""

    async def list_members(self, context: AccessContext) -> list[WorkspaceMember]: ...


class MailSandboxPort(Protocol):
    """The mail sandbox (Mailpit on the dev and staging stacks)."""

    async def send(self, mail: MailToSend) -> None: ...

    async def send_raw(self, sender: str, to: str, data: bytes) -> None:
        """A whole message, its bytes as given, from ``sender`` to ``to``
        alone (the envelope)."""
        ...

    async def sent_to(self, address: str, limit: int) -> Sequence[SandboxMail]: ...

    async def recent(self, limit: int) -> Sequence[SandboxMail]:
        """The latest mails the sandbox holds, newest first."""
        ...


# How many mails the page lists to answer, and how many it reads to find them.
LISTED: Final = 50
_SCANNED: Final = 300


@dataclass(frozen=True)
class MailSandbox:
    """`/test-mail` (module docstring)."""

    mailbox: MailSandboxPort
    directory: MembersPort

    async def recipients(self, context: AccessContext) -> list[Recipient]:
        members = await self.directory.list_members(context)
        return sorted(
            (
                Recipient(email=m.email.lower(), display_name=m.display_name)
                for m in members
                if m.email and not m.service
            ),
            key=lambda r: (r.display_name.casefold(), r.email),
        )

    async def replies(
        self, context: AccessContext, customer: str | None = None
    ) -> list[SandboxMail]:
        """The mails a tester may answer, newest first: those a member of
        the caller's own workspace sent or received (to ``customer`` alone
        when named). Another workspace's mails are never listed."""
        members = {r.email for r in await self.recipients(context)}
        held = (
            await self.mailbox.sent_to(_address(customer, "customer"), LISTED)
            if customer
            else await self.mailbox.recent(_SCANNED)
        )
        ours = [m for m in held if m.sender.lower() in members or members & _lower(m.to)]
        return ours[:LISTED]

    async def send(self, context: AccessContext, mail: MailToSend) -> None:
        sender = _address(mail.from_address, "from_address")
        to = await self._recipient(context, mail.to, (sender,))
        if len(mail.files) > MAX_FILES or sum(len(f.data) for f in mail.files) > MAX_BYTES:
            raise DomainError(
                f"tối đa {MAX_FILES} tệp, tổng 10 MB",
                details={"rule": "test_mail_files"},
            )
        await self.mailbox.send(mail.model_copy(update={"from_address": sender, "to": to}))

    async def send_eml(
        self,
        context: AccessContext,
        to: str,
        data: bytes,
        *,
        as_new: bool = False,
        in_reply_to: str | None = None,
    ) -> None:
        """A saved mail into ``to``'s mailbox as it was written (module
        docstring): only its To changes, and it has no Cc or Bcc left.
        ``as_new``: its Message-ID is a new one, its thread headers kept.
        ``in_reply_to``: it answers that mail (module docstring)."""
        message, senders = _saved_mail(data)
        if in_reply_to:
            _answering(message, in_reply_to)
        recipient = await self._recipient(context, to, senders)
        for header in ("To", "Cc", "Bcc"):
            del message[header]
        message["To"] = recipient
        if as_new:
            del message["Message-ID"]
        if message["Message-ID"] is None:
            message["Message-ID"] = make_msgid(domain=senders[0].rpartition("@")[2])
        await self.mailbox.send_raw(senders[0], recipient, message.as_bytes(policy=_AS_WRITTEN))

    async def _recipient(self, context: AccessContext, to: str, senders: Sequence[str]) -> str:
        """``to`` when it is a member of the caller's own workspace and no
        sender is one (the tester plays a customer)."""
        address = _address(to, "to")
        members = {r.email for r in await self.recipients(context)}
        if address not in members:
            raise ConflictError(
                "chỉ gửi được tới người trong không gian làm việc của bạn",
                details={"rule": "test_mail_recipient"},
            )
        if any(sender in members for sender in senders):
            raise ConflictError(
                "người gửi là khách: dùng một địa chỉ không phải của người dùng DW",
                details={"rule": "test_mail_sender_is_member"},
            )
        return address


# A saved mail's own header lines are written back as they were, never
# refolded, with the line ends SMTP takes.
_AS_WRITTEN: Final = policy.default.clone(linesep="\r\n", refold_source="none")


def _saved_mail(data: bytes) -> tuple[EmailMessage, tuple[str, ...]]:
    """The message an ``.eml`` holds and its senders' addresses, or a
    refusal saying why it is not one the sandbox takes."""
    if len(data) > MAX_BYTES:
        raise DomainError("thư lớn hơn 10 MB", details={"rule": "test_mail_eml_size"})
    try:
        message = BytesParser(policy=policy.default).parsebytes(data)
        header = message["From"] if message.keys() else None
        found = [a.addr_spec for a in header.addresses] if header is not None else []
    except (MessageError, ValueError, IndexError) as error:
        raise _not_a_message() from error
    if not message.keys():
        # A PDF, a picture or plain text named .eml: no header at all.
        raise _not_a_message()
    try:
        senders = tuple(_address(a, "from") for a in found)
    except DomainError:
        senders = ()
    if not senders:
        raise DomainError(
            "thư không có người gửi (From) là một địa chỉ email",
            details={"rule": "test_mail_eml_from"},
        )
    return message, senders


def _answering(message: EmailMessage, in_reply_to: str) -> None:
    """``message`` made a reply to ``in_reply_to``: In-Reply-To names it,
    References keeps what it held and ends with it."""
    answered = in_reply_to.strip()
    if not answered.startswith("<"):
        answered = f"<{answered}>"
    held = str(message["References"] or "").split()
    references = " ".join([r for r in held if r != answered] + [answered])
    del message["In-Reply-To"]
    del message["References"]
    message["In-Reply-To"] = answered
    message["References"] = references


def _lower(addresses: Sequence[str]) -> set[str]:
    return {a.lower() for a in addresses}


def _not_a_message() -> DomainError:
    return DomainError(
        "tệp không phải một thư (.eml)", details={"rule": "test_mail_eml_not_a_message"}
    )


def _address(value: str, field: str) -> str:
    address = value.strip().lower()
    if not _ADDRESS.match(address):
        raise DomainError("địa chỉ email không hợp lệ", details={"field": field})
    return address


__all__ = [
    "MAX_BYTES",
    "MAX_FILES",
    "MailFile",
    "MailSandbox",
    "MailSandboxPort",
    "MailToSend",
    "Recipient",
    "SandboxMail",
]
