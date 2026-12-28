"""The "Gửi thư thử" page's routes: a tester plays a
customer and writes to a DW user's mailbox through the team's mail sandbox
(`dw_platform.application.mail_sandbox`).

Only where the dev and staging stacks' Mailpit overlay names the sandbox
(`DW_API_TEST_MAIL_SMTP` and `DW_API_TEST_MAIL_API`); elsewhere, the customer site's
UAT and production included, every route answers 404 (the saved-mail upload
too) and the page is not in the menu (`GET /test-mail` says so). No scope
beyond membership: the recipients are resolved from the caller's own
workspace, never taken from the request.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel

from dw_api.dependencies.auth import RequireAccessContext
from dw_api.dependencies.services import RequireContainer
from dw_kernel.errors import NotFoundError
from dw_platform.application.mail_sandbox import (
    MAX_BYTES,
    MAX_FILES,
    MailFile,
    MailSandbox,
    MailToSend,
    Recipient,
    SandboxMail,
)

router = APIRouter(prefix="/test-mail", tags=["test-mail"])


class SandboxView(BaseModel):
    """Whether this stack has a mail sandbox, and whom a mail may go to."""

    enabled: bool
    recipients: list[Recipient]
    max_files: int = MAX_FILES
    max_bytes: int = MAX_BYTES


class SentView(BaseModel):
    sent: bool = True


def _sandbox(container: RequireContainer) -> MailSandbox:
    if container.mail_sandbox is None:
        raise NotFoundError("no mail sandbox on this stack")
    return container.mail_sandbox


@router.get("", response_model=SandboxView)
async def sandbox(context: RequireAccessContext, container: RequireContainer) -> SandboxView:
    """Off (and no recipient) where no sandbox runs: the page stays hidden."""
    if container.mail_sandbox is None:
        return SandboxView(enabled=False, recipients=[])
    return SandboxView(enabled=True, recipients=await container.mail_sandbox.recipients(context))


@router.get("/replies", response_model=list[SandboxMail])
async def replies(
    context: RequireAccessContext, container: RequireContainer, customer: str | None = None
) -> list[SandboxMail]:
    """The mails a tester may answer, newest first: those the caller's own
    workspace sent or received, to ``customer`` alone when named."""
    return await _sandbox(container).replies(context, customer)


@router.post("", response_model=SentView)
async def send(
    context: RequireAccessContext,
    container: RequireContainer,
    from_address: Annotated[str, Form()],
    to: Annotated[str, Form()],
    subject: Annotated[str, Form()],
    body: Annotated[str, Form()] = "",
    from_name: Annotated[str, Form()] = "",
    in_reply_to: Annotated[str | None, Form()] = None,
    files: Annotated[list[UploadFile] | None, File()] = None,
) -> SentView:
    """One mail into the sandbox (module docstring). Sending the same form
    twice sends two mails, as a mail client would: no idempotency key."""
    service = _sandbox(container)
    attached = []
    for upload in (files or [])[: MAX_FILES + 1]:
        data = await upload.read(MAX_BYTES + 1)
        attached.append(
            MailFile(
                name=upload.filename or "tep-dinh-kem",
                content_type=upload.content_type or "application/octet-stream",
                data=data,
            )
        )
    await service.send(
        context,
        MailToSend(
            from_address=from_address,
            from_name=from_name,
            to=to,
            subject=subject,
            body=body,
            in_reply_to=in_reply_to or None,
            files=tuple(attached),
        ),
    )
    return SentView()


@router.post("/eml", response_model=SentView)
async def send_eml(
    context: RequireAccessContext,
    container: RequireContainer,
    to: Annotated[str, Form()],
    eml: Annotated[UploadFile, File()],
    as_new: Annotated[bool, Form()] = False,
    in_reply_to: Annotated[str | None, Form()] = None,
) -> SentView:
    """A saved mail (``.eml``) into ``to``'s mailbox as it
    was written, readdressed to ``to`` alone. One file per call, so the page
    says which of several was refused and why. ``as_new`` ("Gửi lại như thư
    mới"): a new Message-ID, its thread headers kept. ``in_reply_to``: it
    answers that mail."""
    service = _sandbox(container)
    await service.send_eml(
        context,
        to,
        await eml.read(MAX_BYTES + 1),
        as_new=as_new,
        in_reply_to=in_reply_to or None,
    )
    return SentView()
