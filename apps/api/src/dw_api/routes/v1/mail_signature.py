"""The caller's own mail signature: what a DW's mail from
their mailbox ends with.

No scope beyond membership, like `/push`: a person sets their own, in the
workspace they are signed into, and the table's RLS narrows every row to that
person. Plain text; the flow's job escapes it with the body.
"""

from __future__ import annotations

from fastapi import APIRouter

from dw_api.dependencies.auth import RequireAccessContext
from dw_api.dependencies.services import RequireContainer
from dw_kernel.errors import InfrastructureError
from dw_platform.application.mail_signatures import (
    MailSignatureIn,
    MailSignatures,
    MailSignatureView,
)

router = APIRouter(prefix="/me/mail-signature", tags=["me"])


def _service(container: RequireContainer) -> MailSignatures:
    if container.mail_signatures is None:
        raise InfrastructureError("database is not configured")
    return container.mail_signatures


@router.get("", response_model=MailSignatureView)
async def mail_signature(
    context: RequireAccessContext, container: RequireContainer
) -> MailSignatureView:
    """The caller's signature here, and what a mail's body is followed by."""
    return await _service(container).view(context)


@router.put("", response_model=MailSignatureView)
async def set_mail_signature(
    body: MailSignatureIn, context: RequireAccessContext, container: RequireContainer
) -> MailSignatureView:
    # Saving the same text again changes nothing: idempotent by nature. Blank
    # removes it; too long or with a control character is 422.
    return await _service(container).set(context, body.signature)
