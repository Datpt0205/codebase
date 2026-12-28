"""The "Gửi thư thử" routes over the real service with a
fake sandbox and directory: off where no sandbox runs (the customer site), a mail
only to a member of the caller's own workspace, never as one of them, with
its files capped; the mail as a customer's client writes it, threaded when
it answers one; and production refuses to start with the sandbox named.
Fictional data only."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from asgi_lifespan import LifespanManager

from dw_api.bootstrap import ApiContainer
from dw_api.health import CheckState, HealthService
from dw_api.main import create_app
from dw_api.settings import ApiSettings
from dw_platform.adapters.identity.dev_token import DevTokenVerifier
from dw_platform.adapters.mailpit_sandbox import compose
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.directory import WorkspaceMember
from dw_platform.application.entitlement import DEFAULT_PLANS, PlanEntitlementService
from dw_platform.application.identity import DbAccessContextFactory, MembershipAccess
from dw_platform.application.mail_sandbox import (
    MAX_FILES,
    MailFile,
    MailSandbox,
    MailToSend,
    SandboxMail,
)

pytestmark = pytest.mark.unit

SECRET = "unit-test-secret-0123456789abcdef"
TENANT = uuid.uuid4()
WORKSPACE = uuid.uuid4()
PRINCIPAL = uuid.uuid4()
OWNER = "pic.an@seller.example"
CUSTOMER = "buyer@newco.example"


class FakeMembershipLookup:
    async def find_access(
        self, subject: str, issuer: str, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> MembershipAccess | None:
        if tenant_id != TENANT or workspace_id != WORKSPACE:
            return None
        return MembershipAccess(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            principal_id=PRINCIPAL,
            roles=frozenset({"member"}),
            scopes=frozenset(),
            groups=frozenset(),
            clearance="internal",
            plan_id="professional",
            feature_flags=frozenset(),
        )


def _member(email: str | None, name: str, *, service: bool = False) -> WorkspaceMember:
    return WorkspaceMember(
        user_id=uuid.uuid4(),
        display_name=name,
        email=email,
        role_keys=(),
        permission_set_keys=(),
        department="sales",
        service=service,
    )


class FakeDirectory:
    async def list_members(self, context: AccessContext) -> list[WorkspaceMember]:
        assert (context.tenant_id, context.workspace_id) == (TENANT, WORKSPACE)
        return [
            _member(OWNER.upper(), "An"),
            _member(None, "Invited, no address"),
            _member("lane@seller.example", "the worker", service=True),
        ]


class FakeSandbox:
    def __init__(self) -> None:
        self.sent: list[MailToSend] = []
        self.raw: list[tuple[str, str, bytes]] = []
        self.asked: list[str] = []

    async def send(self, mail: MailToSend) -> None:
        self.sent.append(mail)

    async def send_raw(self, sender: str, to: str, data: bytes) -> None:
        self.raw.append((sender, to, data))

    async def sent_to(self, address: str, limit: int) -> Sequence[SandboxMail]:
        self.asked.append(address)
        return [
            SandboxMail(
                message_id="dw-1@seller.example",
                subject="Báo giá RFQ-01",
                sender=OWNER,
                sent_at=datetime(2026, 12, 16, 3, 0, tzinfo=UTC),
            )
        ]

    async def recent(self, limit: int) -> Sequence[SandboxMail]:
        at = datetime(2026, 12, 20, 3, 0, tzinfo=UTC)
        return [
            # The customer's mail to a member, then the member's to a customer.
            SandboxMail(
                message_id="rfq-9@newco.example",
                subject="Hỏi giá",
                sender=CUSTOMER,
                sent_at=at,
                to=(OWNER.upper(),),
            ),
            SandboxMail(
                message_id="dw-9@seller.example",
                subject="Báo giá",
                sender=OWNER,
                sent_at=at,
                to=(CUSTOMER,),
            ),
            # Between people of another workspace on the same stack.
            SandboxMail(
                message_id="other-1@elsewhere.example",
                subject="Báo giá của tenant khác",
                sender="pic@elsewhere.example",
                sent_at=at,
                to=(CUSTOMER,),
            ),
        ]


def make_container(sandbox: FakeSandbox | None) -> ApiContainer:
    async def ok_probe() -> CheckState:
        return "ok"

    return ApiContainer(
        settings=ApiSettings(profile="test", dev_secret=SECRET),
        engine=None,
        health_service=HealthService(probes={"database": ok_probe}),
        token_verifier=DevTokenVerifier(SECRET),
        access_context_factory=DbAccessContextFactory(FakeMembershipLookup()),
        identity_bootstrap=None,
        uow_factory=None,
        authorization=ScopeAuthorizationService(),
        entitlement=PlanEntitlementService(DEFAULT_PLANS),
        mail_sandbox=None if sandbox is None else MailSandbox(sandbox, FakeDirectory()),
    )


async def _call(
    sandbox: FakeSandbox | None,
    method: str,
    path: str = "/api/v1/test-mail",
    *,
    data: dict[str, str] | None = None,
    files: list[tuple[str, tuple[str, bytes, str]]] | None = None,
    tenant: uuid.UUID = TENANT,
) -> httpx.Response:
    token = DevTokenVerifier(SECRET).issue("dev|member", email="member@seller.example")
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Tenant-Id": str(tenant),
        "X-Workspace-Id": str(WORKSPACE),
    }
    app = create_app(make_container(sandbox))
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, path, headers=headers, data=data, files=files)


def _form(**overrides: str) -> dict[str, str]:
    return {"from_address": CUSTOMER, "to": OWNER, "subject": "Hỏi giá", "body": "Chào"} | overrides


async def test_where_no_sandbox_runs_the_page_is_off_and_nothing_is_sent() -> None:
    shown = await _call(None, "GET")
    sent = await _call(None, "POST", data=_form())
    replies = await _call(None, "GET", f"/api/v1/test-mail/replies?customer={CUSTOMER}")

    assert shown.status_code == 200 and shown.json()["enabled"] is False
    assert shown.json()["recipients"] == []
    assert (sent.status_code, replies.status_code) == (404, 404)


async def test_the_recipients_are_the_workspaces_people_with_an_address() -> None:
    response = await _call(FakeSandbox(), "GET")

    assert response.json()["enabled"] is True
    assert response.json()["recipients"] == [{"email": OWNER, "display_name": "An"}]


async def test_a_mail_goes_in_as_the_customer_with_its_files_and_its_thread() -> None:
    sandbox = FakeSandbox()

    response = await _call(
        sandbox,
        "POST",
        data=_form(from_name="Anh Long", in_reply_to="dw-1@seller.example"),
        files=[("files", ("PO-01.pdf", b"%PDF-1.4 fictional", "application/pdf"))],
    )

    assert response.status_code == 200, response.text
    (mail,) = sandbox.sent
    assert (mail.from_address, mail.to, mail.in_reply_to) == (
        CUSTOMER,
        OWNER,
        "dw-1@seller.example",
    )
    assert [(f.name, f.content_type) for f in mail.files] == [("PO-01.pdf", "application/pdf")]


@pytest.mark.parametrize(
    ("form", "status"),
    [
        # Another workspace's person, or no one in it.
        (_form(to="someone@elsewhere.example"), 409),
        # The tester plays a customer, never one of the workspace's people.
        (_form(from_address=OWNER), 409),
        (_form(from_address="not-an-address"), 422),
    ],
)
async def test_a_mail_to_or_as_the_wrong_person_is_refused_and_nothing_sent(
    form: dict[str, str], status: int
) -> None:
    sandbox = FakeSandbox()

    response = await _call(sandbox, "POST", data=form)

    assert response.status_code == status, response.text
    assert sandbox.sent == []


async def test_more_files_than_allowed_are_refused() -> None:
    sandbox = FakeSandbox()
    files = [("files", (f"f{i}.pdf", b"x", "application/pdf")) for i in range(MAX_FILES + 1)]

    response = await _call(sandbox, "POST", data=_form(), files=files)

    assert response.status_code == 422, response.text
    assert sandbox.sent == []


async def test_another_tenant_reaches_nothing() -> None:
    sandbox = FakeSandbox()

    response = await _call(sandbox, "POST", data=_form(), tenant=uuid.uuid4())

    assert response.status_code in (401, 403, 404)
    assert sandbox.sent == []


SAVED = (
    f"From: Anh Long <{CUSTOMER}>\r\nTo: pic.real@elsewhere.example\r\n"
    "Cc: other@elsewhere.example\r\nSubject: Re: Bao gia RFQ-01\r\n"
    "Date: Tue, 15 Dec 2026 09:30:00 +0700\r\nMessage-ID: <reply-01@newco.example>\r\n"
    "In-Reply-To: <dw-1@seller.example>\r\n\r\nDong y gia.\r\n"
).encode()


def _eml(data: bytes) -> list[tuple[str, tuple[str, bytes, str]]]:
    return [("eml", ("thu-khach.eml", data, "message/rfc822"))]


async def test_where_no_sandbox_runs_a_saved_mail_is_refused_too() -> None:
    response = await _call(
        None, "POST", "/api/v1/test-mail/eml", data={"to": OWNER}, files=_eml(SAVED)
    )

    assert response.status_code == 404


async def test_a_saved_mail_goes_in_as_written_to_the_member_picked() -> None:
    sandbox = FakeSandbox()

    response = await _call(
        sandbox, "POST", "/api/v1/test-mail/eml", data={"to": OWNER}, files=_eml(SAVED)
    )

    assert response.status_code == 200, response.text
    ((sender, to, data),) = sandbox.raw
    assert (sender, to) == (CUSTOMER, OWNER)
    assert b"Message-ID: <reply-01@newco.example>" in data
    assert b"other@elsewhere.example" not in data and b"pic.real@" not in data


async def test_a_saved_mail_asked_to_go_as_new_gets_a_new_message_id() -> None:
    """The form's ``as_new`` ("Gửi lại như thư mới") reaches the service: a
    new Message-ID, the thread's In-Reply-To kept."""
    sandbox = FakeSandbox()

    response = await _call(
        sandbox,
        "POST",
        "/api/v1/test-mail/eml",
        data={"to": OWNER, "as_new": "true"},
        files=_eml(SAVED),
    )

    assert response.status_code == 200, response.text
    ((_, _, data),) = sandbox.raw
    assert b"<reply-01@newco.example>" not in data
    assert b"Message-ID: <" in data and b"In-Reply-To: <dw-1@seller.example>" in data


@pytest.mark.parametrize(
    ("to", "data", "status", "words"),
    [
        (OWNER, b"%PDF-1.4 fictional", 422, "không phải một thư"),
        (OWNER, b"Subject: Hoi gia\r\n\r\nChao\r\n", 422, "không có người gửi"),
        ("someone@elsewhere.example", SAVED, 409, "không gian làm việc"),
        (OWNER, SAVED.replace(CUSTOMER.encode(), OWNER.encode()), 409, "người gửi là khách"),
    ],
    ids=["not-a-message", "no-from", "outside-the-workspace", "sender-is-a-member"],
)
async def test_a_saved_mail_the_sandbox_does_not_take_is_refused_in_words(
    to: str, data: bytes, status: int, words: str
) -> None:
    sandbox = FakeSandbox()

    response = await _call(
        sandbox, "POST", "/api/v1/test-mail/eml", data={"to": to}, files=_eml(data)
    )

    assert response.status_code == status, response.text
    assert words in response.json()["message"]
    assert sandbox.raw == []


async def test_another_tenant_uploads_nothing() -> None:
    sandbox = FakeSandbox()

    response = await _call(
        sandbox,
        "POST",
        "/api/v1/test-mail/eml",
        data={"to": OWNER},
        files=_eml(SAVED),
        tenant=uuid.uuid4(),
    )

    assert response.status_code in (401, 403, 404)
    assert sandbox.raw == []


async def test_the_replies_are_the_mails_held_to_the_customer() -> None:
    sandbox = FakeSandbox()

    response = await _call(sandbox, "GET", f"/api/v1/test-mail/replies?customer={CUSTOMER.upper()}")

    assert [m["message_id"] for m in response.json()] == ["dw-1@seller.example"]
    assert sandbox.asked == [CUSTOMER]


async def test_with_no_customer_the_replies_are_the_workspaces_own_latest_mails() -> None:
    """the page lists what may be answered without asking a
    customer's address first; a mail between another workspace's people on
    the same sandbox is never listed."""
    response = await _call(FakeSandbox(), "GET", "/api/v1/test-mail/replies")

    assert response.status_code == 200
    assert [m["message_id"] for m in response.json()] == [
        "rfq-9@newco.example",
        "dw-9@seller.example",
    ]
    assert response.json()[1]["to"] == [CUSTOMER]


async def test_a_saved_mail_may_answer_a_mail_the_sandbox_holds() -> None:
    sandbox = FakeSandbox()
    eml = (
        b"From: long@newco.example\r\nSubject: Re: Bao gia\r\n"
        b"Message-ID: <r-1@newco.example>\r\n\r\nOK\r\n"
    )

    response = await _call(
        sandbox,
        "POST",
        "/api/v1/test-mail/eml",
        data={"to": OWNER, "in_reply_to": "dw-9@seller.example"},
        files=[("eml", ("tra-loi.eml", eml, "message/rfc822"))],
    )

    assert response.status_code == 200
    ((_, _, data),) = sandbox.raw
    assert b"In-Reply-To: <dw-9@seller.example>" in data
    assert b"References: <dw-9@seller.example>" in data


def test_the_mail_is_written_as_a_customers_client_writes_it() -> None:
    message = compose(
        MailToSend(
            from_address=CUSTOMER,
            from_name="Anh Long",
            to=OWNER,
            subject="Re: Báo giá RFQ-01",
            body="Đồng ý.",
            in_reply_to="dw-1@seller.example",
            files=(MailFile(name="PO.pdf", content_type="application/pdf", data=b"%PDF"),),
        )
    )

    assert message["From"] == f"Anh Long <{CUSTOMER}>"
    assert message["In-Reply-To"] == message["References"] == "<dw-1@seller.example>"
    assert str(message["Message-ID"]).endswith("@newco.example>")
    assert [a.get_filename() for a in message.iter_attachments()] == ["PO.pdf"]


def test_production_refuses_to_start_with_the_sandbox_named_and_staging_does_not() -> None:
    named: dict[str, Any] = {
        "auth_mode": "oidc",
        "oidc_issuer_url": "https://id.example",
        "test_mail_smtp": "mailpit:1025",
    }

    with pytest.raises(RuntimeError, match="DW_API_TEST_MAIL_SMTP"):
        ApiSettings(profile="production", **named).validate_for_profile()
    # The team's staging stack (`uat`) may name it: whatever else its partial
    # settings fail on here, it is never the sandbox.
    with pytest.raises(RuntimeError) as other:
        ApiSettings(profile="uat", **named).validate_for_profile()
    assert "DW_API_TEST_MAIL_SMTP" not in str(other.value)
