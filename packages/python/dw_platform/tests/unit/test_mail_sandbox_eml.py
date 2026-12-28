"""A saved mail (``.eml``) into the team's mail sandbox (the
BA's request): it goes in as it was written, its From, Subject, Date,
Message-ID, thread headers, body and files kept, readdressed to the one
member picked, its Cc and Bcc gone so it lands in no other mailbox; a file
that is not a message, one over the cap, one with no sender, or one whose
sender is a member is refused with the reason, and nothing is sent.
Fictional data only."""

from __future__ import annotations

import base64
import smtplib
import uuid
from collections.abc import Sequence
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser

import pytest

from dw_kernel.errors import ConflictError, DomainError
from dw_platform.adapters.mailpit_sandbox import MailpitSandbox
from dw_platform.application.access_context import AccessContext
from dw_platform.application.directory import WorkspaceMember
from dw_platform.application.mail_sandbox import (
    MAX_BYTES,
    MailSandbox,
    MailToSend,
    SandboxMail,
)

pytestmark = pytest.mark.unit

OWNER = "pic.an@seller.example"
OTHER_PIC = "pic.binh@seller.example"
CUSTOMER = "long@newco.example"
PDF = b"%PDF-1.4 fictional purchase order"

# A customer's reply as a mail client saves it: multipart, an attachment,
# a Vietnamese subject, the thread's headers, and a Cc to someone else.
SAVED = (
    "From: =?utf-8?q?Anh_Long?= <Long@NewCo.example>\r\n"
    "To: Someone Real <pic.real@elsewhere.example>\r\n"
    "Cc: pic.binh@seller.example\r\n"
    "Bcc: hidden@elsewhere.example\r\n"
    "Subject: =?utf-8?b?UmU6IELDoW8gZ2nDoSBSRlEtMDE=?=\r\n"
    "Date: Tue, 15 Dec 2026 09:30:00 +0700\r\n"
    "Message-ID: <reply-01@newco.example>\r\n"
    "In-Reply-To: <dw-1@seller.example>\r\n"
    "References: <rfq-01@newco.example> <dw-1@seller.example>\r\n"
    "MIME-Version: 1.0\r\n"
    'Content-Type: multipart/mixed; boundary="b1"\r\n'
    "\r\n"
    "--b1\r\n"
    'Content-Type: text/plain; charset="utf-8"\r\n'
    "Content-Transfer-Encoding: 8bit\r\n"
    "\r\n"
    "Chào anh, bên em đồng ý giá. Gửi PO kèm theo.\r\n"
    "--b1\r\n"
    'Content-Type: application/pdf; name="PO-01.pdf"\r\n'
    'Content-Disposition: attachment; filename="PO-01.pdf"\r\n'
    "Content-Transfer-Encoding: base64\r\n"
    "\r\n"
    f"{base64.b64encode(PDF).decode()}\r\n"
    "--b1--\r\n"
).encode()


def _member(email: str, name: str) -> WorkspaceMember:
    return WorkspaceMember(
        user_id=uuid.uuid4(),
        display_name=name,
        email=email,
        role_keys=(),
        permission_set_keys=(),
        department="sales",
        service=False,
    )


class FakeDirectory:
    async def list_members(self, context: AccessContext) -> list[WorkspaceMember]:
        return [_member(OWNER, "An"), _member(OTHER_PIC, "Bình")]


class FakeSandbox:
    def __init__(self) -> None:
        self.raw: list[tuple[str, str, bytes]] = []

    async def send(self, mail: MailToSend) -> None:
        raise NotImplementedError("not exercised by the saved-mail tests")

    async def send_raw(self, sender: str, to: str, data: bytes) -> None:
        self.raw.append((sender, to, data))

    async def sent_to(self, address: str, limit: int) -> Sequence[SandboxMail]:
        raise NotImplementedError("not exercised by the saved-mail tests")

    async def recent(self, limit: int) -> Sequence[SandboxMail]:
        raise NotImplementedError("not exercised by the saved-mail tests")


def _context() -> AccessContext:
    return AccessContext(
        tenant_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        principal_id=uuid.uuid4(),
        roles=frozenset({"member"}),
        plan_id="professional",
    )


def _parsed(data: bytes) -> EmailMessage:
    message = BytesParser(policy=policy.default).parsebytes(data)
    assert isinstance(message, EmailMessage)
    return message


async def test_a_saved_mail_goes_in_as_written_to_the_member_picked_alone() -> None:
    sandbox = FakeSandbox()

    await MailSandbox(sandbox, FakeDirectory()).send_eml(_context(), OWNER.upper(), SAVED)

    ((sender, to, data),) = sandbox.raw
    assert (sender, to) == (CUSTOMER, OWNER)
    sent = _parsed(data)
    assert sent.get_all("To") == [OWNER]
    assert (sent["Cc"], sent["Bcc"]) == (None, None)
    assert str(sent["From"]) == "Anh Long <Long@NewCo.example>"
    assert str(sent["Subject"]) == "Re: Báo giá RFQ-01"
    assert str(sent["Date"]) == "Tue, 15 Dec 2026 09:30:00 +0700"
    assert str(sent["Message-ID"]) == "<reply-01@newco.example>"
    assert str(sent["In-Reply-To"]) == "<dw-1@seller.example>"
    assert str(sent["References"]) == "<rfq-01@newco.example> <dw-1@seller.example>"
    body = sent.get_body(preferencelist=("plain",))
    assert body is not None
    assert "bên em đồng ý giá" in body.get_content()
    (attachment,) = sent.iter_attachments()
    assert (attachment.get_filename(), attachment.get_content()) == ("PO-01.pdf", PDF)


async def test_a_saved_mail_sent_again_as_new_gets_a_new_id_and_keeps_its_thread() -> None:
    """ "Gửi lại như thư mới": the same file replayed is a
    new mail to DW (a new Message-ID, at the sender's domain), still
    threading where it did; everything else as written."""
    sandbox = FakeSandbox()
    service = MailSandbox(sandbox, FakeDirectory())

    await service.send_eml(_context(), OWNER, SAVED, as_new=True)
    await service.send_eml(_context(), OWNER, SAVED, as_new=True)

    first, second = (_parsed(data) for _, _, data in sandbox.raw)
    ids = {str(first["Message-ID"]), str(second["Message-ID"])}
    assert len(ids) == 2 and "<reply-01@newco.example>" not in ids
    assert all(i.endswith("@newco.example>") for i in ids)
    assert first.get_all("Message-ID") == [str(first["Message-ID"])]  # one, not two
    assert str(first["In-Reply-To"]) == "<dw-1@seller.example>"
    assert str(first["References"]) == "<rfq-01@newco.example> <dw-1@seller.example>"
    assert str(first["Subject"]) == "Re: Báo giá RFQ-01"


async def test_a_saved_mail_sent_as_a_reply_answers_the_mail_picked() -> None:
    """an ``.eml`` may answer a mail the sandbox holds, as a
    typed mail can: In-Reply-To names it, References keeps the file's own
    thread and ends with it, once; the rest as written."""
    sandbox = FakeSandbox()
    service = MailSandbox(sandbox, FakeDirectory())

    await service.send_eml(_context(), OWNER, SAVED, in_reply_to="quote-02@seller.example")
    await service.send_eml(_context(), OWNER, SAVED, in_reply_to="<dw-1@seller.example>")

    first, second = (_parsed(data) for _, _, data in sandbox.raw)
    assert first.get_all("In-Reply-To") == ["<quote-02@seller.example>"]
    assert str(first["References"]) == (
        "<rfq-01@newco.example> <dw-1@seller.example> <quote-02@seller.example>"
    )
    assert str(first["Message-ID"]) == "<reply-01@newco.example>"
    assert str(first["Subject"]) == "Re: Báo giá RFQ-01"
    # Answering a mail its thread already names moves it to the end, once.
    assert str(second["References"]) == "<rfq-01@newco.example> <dw-1@seller.example>"


async def test_a_saved_mail_with_no_message_id_is_given_one() -> None:
    sandbox = FakeSandbox()
    saved = b"From: long@newco.example\r\nSubject: Hoi gia\r\n\r\nChao anh\r\n"

    await MailSandbox(sandbox, FakeDirectory()).send_eml(_context(), OWNER, saved)

    ((_, _, data),) = sandbox.raw
    assert str(_parsed(data)["Message-ID"]).endswith("@newco.example>")


@pytest.mark.parametrize(
    ("data", "rule"),
    [
        # A PDF, plain text and nothing at all, named .eml.
        (PDF, "test_mail_eml_not_a_message"),
        (b"Chao anh, gui bao gia\r\n", "test_mail_eml_not_a_message"),
        (b"", "test_mail_eml_not_a_message"),
        # A message with no sender, or a sender that is no address.
        (b"Subject: Hoi gia\r\n\r\nChao anh\r\n", "test_mail_eml_from"),
        (b"From: \r\nSubject: Hoi gia\r\n\r\nChao\r\n", "test_mail_eml_from"),
        (b"From: Anh Long\r\nSubject: Hoi gia\r\n\r\nChao\r\n", "test_mail_eml_from"),
        # Over the cap.
        (SAVED + b"x" * MAX_BYTES, "test_mail_eml_size"),
    ],
    ids=["pdf", "plain-text", "empty", "no-from", "blank-from", "from-no-address", "over-cap"],
)
async def test_what_is_not_a_mail_the_sandbox_takes_is_refused_with_why(
    data: bytes, rule: str
) -> None:
    sandbox = FakeSandbox()

    with pytest.raises(DomainError) as refused:
        await MailSandbox(sandbox, FakeDirectory()).send_eml(_context(), OWNER, data)

    assert refused.value.details["rule"] == rule
    assert sandbox.raw == []


@pytest.mark.parametrize(
    ("to", "data", "rule"),
    [
        # Someone outside the caller's workspace.
        ("pic.real@elsewhere.example", SAVED, "test_mail_recipient"),
        # A member's own mail: the tester plays a customer.
        (
            OWNER,
            SAVED.replace(b"Long@NewCo.example", OTHER_PIC.encode()),
            "test_mail_sender_is_member",
        ),
    ],
)
async def test_a_saved_mail_to_or_from_the_wrong_person_is_refused(
    to: str, data: bytes, rule: str
) -> None:
    sandbox = FakeSandbox()

    with pytest.raises(ConflictError) as refused:
        await MailSandbox(sandbox, FakeDirectory()).send_eml(_context(), to, data)

    assert refused.value.details["rule"] == rule
    assert sandbox.raw == []


async def test_mailpit_is_handed_the_bytes_for_the_one_recipient(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, list[str], bytes]] = []

    class FakeSmtp:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            assert (host, port) == ("mailpit", 1025)

        def __enter__(self) -> FakeSmtp:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        def sendmail(self, sender: str, to: list[str], data: bytes) -> None:
            calls.append((sender, to, data))

    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)

    await MailpitSandbox("mailpit", 1025, "http://mailpit:8025").send_raw(CUSTOMER, OWNER, SAVED)

    assert calls == [(CUSTOMER, [OWNER], SAVED)]
