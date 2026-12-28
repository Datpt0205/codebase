"""`MailSandboxPort` on Mailpit, the dev and staging stacks' mail sandbox
(`infra/compose/docker-compose.mailpit.yml`): a mail goes in over its SMTP,
as a tester's mail client would send it (a saved mail as its bytes, to the
one address the envelope names), and the mails it holds to an
address are read from its search API. Mailpit relays nothing, so whatever
address is named, the mail stays on the machine; the mail bridge then files
it for DW like the customer site's flow 1."""

from __future__ import annotations

import asyncio
import smtplib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Any

import httpx

from dw_platform.application.mail_sandbox import MailToSend, SandboxMail


def compose(mail: MailToSend) -> EmailMessage:
    """The mail as a customer's client writes it: a fresh Message-ID, and
    the thread's headers when it answers one."""
    message = EmailMessage()
    message["From"] = formataddr((mail.from_name, mail.from_address))
    message["To"] = mail.to
    message["Subject"] = mail.subject
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain=mail.from_address.rpartition("@")[2])
    if mail.in_reply_to:
        answered = mail.in_reply_to.strip()
        if not answered.startswith("<"):
            answered = f"<{answered}>"
        message["In-Reply-To"] = answered
        message["References"] = answered
    message.set_content(mail.body)
    for file in mail.files:
        main, _, sub = file.content_type.partition("/")
        message.add_attachment(
            file.data,
            maintype=main or "application",
            subtype=sub or "octet-stream",
            filename=file.name,
        )
    return message


@dataclass(frozen=True)
class MailpitSandbox:
    """Implements `MailSandboxPort`."""

    smtp_host: str
    smtp_port: int
    api_url: str
    timeout_seconds: float = 20.0

    async def send(self, mail: MailToSend) -> None:
        message = compose(mail)
        await asyncio.to_thread(self._send, message)

    def _send(self, message: EmailMessage) -> None:
        with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=self.timeout_seconds) as smtp:
            smtp.send_message(message)

    async def send_raw(self, sender: str, to: str, data: bytes) -> None:
        await asyncio.to_thread(self._send_raw, sender, to, data)

    def _send_raw(self, sender: str, to: str, data: bytes) -> None:
        with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=self.timeout_seconds) as smtp:
            smtp.sendmail(sender, [to], data)

    async def sent_to(self, address: str, limit: int) -> Sequence[SandboxMail]:
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.get(
                f"{self.api_url.rstrip('/')}/api/v1/search",
                params={"query": f"to:{address}", "limit": limit},
            )
            response.raise_for_status()
            found: list[dict[str, Any]] = response.json().get("messages") or []
        return [_mail(m) for m in found if m.get("MessageID")]

    async def recent(self, limit: int) -> Sequence[SandboxMail]:
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.get(
                f"{self.api_url.rstrip('/')}/api/v1/messages", params={"limit": limit}
            )
            response.raise_for_status()
            found: list[dict[str, Any]] = response.json().get("messages") or []
        return [_mail(m) for m in found if m.get("MessageID")]


def _mail(found: dict[str, Any]) -> SandboxMail:
    sender = found.get("From") or {}
    to = [*(found.get("To") or []), *(found.get("Cc") or [])]
    return SandboxMail(
        message_id=str(found["MessageID"]),
        subject=str(found.get("Subject") or ""),
        sender=str(sender.get("Address") or "").lower(),
        sent_at=datetime.fromisoformat(str(found["Created"]).replace("Z", "+00:00")),
        to=tuple(str(a.get("Address") or "").lower() for a in to if a.get("Address")),
    )


__all__ = ["MailpitSandbox", "compose"]
