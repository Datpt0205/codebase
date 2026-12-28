"""A person's mail signature: stored as plain text with
its line breaks normalised, blank as none, refused too long or with a
control character; appended after the body below "-- " by the one job both
DWs write (`flow_job`), escaped with it, so ``<script>`` arrives as text; no
signature, no separator. The service hands the store the caller's own and
answers what the previews append.

Whose row a statement may touch is the database's decision, covered by
`tests/integration/test_mail_signatures.py`.
"""

from __future__ import annotations

import json
import uuid

import pytest

from dw_kernel.errors import DomainError
from dw_platform.application.access_context import AccessContext
from dw_platform.application.mail_signatures import MailSignatures
from dw_platform.application.outbox_folder import flow_job
from dw_platform.domain.mail_signature import (
    SEPARATOR,
    SIGNATURE_MAX,
    appended,
    signature_text,
    signed,
)

pytestmark = pytest.mark.unit


def _body_html(body: str, signature: str | None) -> str:
    job = flow_job(
        job_id="j",
        mailbox="pic@example.com",
        to=["a@example.com"],
        cc=[],
        subject="S",
        body_text=body,
        signature=signature,
        attachments=[],
    )
    html: str = json.loads(job)["body_html"]
    return html


def test_the_job_escapes_the_signature_so_markup_arrives_as_text() -> None:
    html = _body_html("Kính gửi anh\nCảm ơn", "<script>alert(1)</script>\nPhòng KD & XNK")

    assert "<script>" not in html
    assert html == (
        "Kính gửi anh<br>Cảm ơn<br><br>-- <br>"
        "&lt;script&gt;alert(1)&lt;/script&gt;<br>Phòng KD &amp; XNK"
    )


def test_no_signature_no_separator() -> None:
    assert _body_html("Kính gửi anh", None) == "Kính gửi anh"
    assert _body_html("Kính gửi anh", "") == "Kính gửi anh"
    assert signed("x", None) == "x"
    assert appended(None) == ""


def test_what_the_preview_appends_is_what_the_job_sends() -> None:
    assert signed("Body", "Lan") == "Body" + appended("Lan") == f"Body{SEPARATOR}Lan"


def test_a_signature_is_normalised_and_blank_is_none() -> None:
    assert signature_text("  Lan\r\nPhòng KD\rĐT 0901  \n") == "Lan\nPhòng KD\nĐT 0901"
    assert signature_text(" \r\n\t ") is None
    assert signature_text("a\tb") == "a\tb"


@pytest.mark.parametrize("raw", ["x" * (SIGNATURE_MAX + 1), "Lan\x00", "Lan\x1b[31m", "a\x7f"])
def test_a_signature_too_long_or_with_a_control_character_is_refused(raw: str) -> None:
    with pytest.raises(ValueError):
        signature_text(raw)


def test_the_longest_signature_is_kept() -> None:
    assert signature_text("x" * SIGNATURE_MAX) == "x" * SIGNATURE_MAX


class FakeStore:
    def __init__(self) -> None:
        self.held: dict[tuple[uuid.UUID, uuid.UUID, uuid.UUID], str] = {}

    async def signature(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> str | None:
        return self.held.get((tenant_id, workspace_id, user_id))

    async def set(self, context: AccessContext, signature: str | None) -> None:
        key = (context.tenant_id, context.workspace_id, context.principal_id)
        if signature is None:
            self.held.pop(key, None)
        else:
            self.held[key] = signature


def _member() -> AccessContext:
    return AccessContext(
        tenant_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        principal_id=uuid.uuid4(),
        roles=frozenset({"member"}),
        scopes=frozenset(),
        plan_id="professional",
    )


async def test_the_service_stores_the_callers_own_and_says_what_is_appended() -> None:
    store = FakeStore()
    service = MailSignatures(store)
    lan, other = _member(), _member()

    saved = await service.set(lan, "Lan\r\nPhòng KD\n")

    assert saved.signature == "Lan\nPhòng KD"
    assert saved.appended == f"{SEPARATOR}Lan\nPhòng KD"
    assert (await service.view(lan)) == saved
    assert (await service.view(other)).model_dump() == {
        "signature": None,
        "appended": "",
        "max_length": SIGNATURE_MAX,
    }


async def test_blank_removes_it_and_a_refused_one_stores_nothing() -> None:
    store = FakeStore()
    service = MailSignatures(store)
    lan = _member()
    await service.set(lan, "Lan")

    with pytest.raises(DomainError):
        await service.set(lan, "x" * (SIGNATURE_MAX + 1))
    assert (await service.view(lan)).signature == "Lan"

    removed = await service.set(lan, "  ")
    assert removed.signature is None and store.held == {}
