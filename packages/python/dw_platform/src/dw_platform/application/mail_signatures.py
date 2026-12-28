"""A person's mail signature, read and written.

The person reads and writes their own, in the workspace they are signed
into, with no scope beyond membership (like `/push`): the table's RLS narrows
every row to the bound tenant, workspace and person. A context's sending
lane reads the sender's through `MailSignaturePort` and hands it to
`outbox_folder.flow_job`, which appends it; the rules are the domain's
(`dw_platform.domain.mail_signature`).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from dw_kernel.errors import DomainError
from dw_platform.application.access_context import AccessContext
from dw_platform.domain.mail_signature import SIGNATURE_MAX, appended, signature_text


class MailSignaturePort(Protocol):
    """What a sending lane asks: the sender's signature, as they set it in
    the workspace the mail is sent from."""

    async def signature(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> str | None:
        """``user_id``'s signature in that workspace, None when they set none."""
        ...


class MailSignatureStorePort(MailSignaturePort, Protocol):
    async def set(self, context: AccessContext, signature: str | None) -> None:
        """The caller's own signature; None removes it."""
        ...


class MailSignatureView(BaseModel):
    model_config = ConfigDict(frozen=True)

    # None: the caller set none.
    signature: str | None
    # What follows a mail's body when it is sent (the separator and the
    # signature, or ""): the send previews append exactly this.
    appended: str
    # The longest signature kept: the profile field's bound, from its owner.
    max_length: int = SIGNATURE_MAX


class MailSignatureIn(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # Bounded again by the service once line breaks are normalised; the
    # slack is for the "\r\n" a browser sends.
    signature: str = Field(max_length=2 * SIGNATURE_MAX)


@dataclass(frozen=True)
class MailSignatures:
    store: MailSignatureStorePort

    async def view(self, context: AccessContext) -> MailSignatureView:
        held = await self.store.signature(
            context.tenant_id, context.workspace_id, context.principal_id
        )
        return MailSignatureView(signature=held, appended=appended(held))

    async def set(self, context: AccessContext, raw: str) -> MailSignatureView:
        """The caller's signature as typed; blank removes it."""
        try:
            text = signature_text(raw)
        except ValueError as refused:
            raise DomainError(
                f"Chữ ký dài tối đa {SIGNATURE_MAX} ký tự, chỉ gồm chữ, số, dấu và xuống dòng",
                details={"rule": "signature"},
            ) from refused
        await self.store.set(context, text)
        return MailSignatureView(signature=text, appended=appended(text))
