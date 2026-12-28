"""Sending from a person's own mailbox through a shared folder: the port (any
context can hand a mail to the flow that sends it as the person who pressed).

The share holds one folder per mailbox; each person's Power Automate flow sends
what is written there and writes a receipt back (`dw_platform.adapters.outbox_folder`).
"""

from __future__ import annotations

import html
import itertools
import json
import re
import unicodedata
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal, Protocol

from dw_platform.domain.mail_signature import signed

# The most one mail's files may weigh, as bytes on disk. The flow's mail is
# at most 49 MB and a
# file travels base64-encoded, a third larger: 35 MiB of files is 46.7 MiB on
# the wire, leaving room for the body and the headers.
MAX_FILE_BYTES: Final = 35 * 1024 * 1024
_NAME_CHARS: Final = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_ ()"
)
_NAME_MAX: Final = 120
# Letters NFKD does not take apart: Vietnamese `đ` is a letter of its own.
_UNMARKED: Final = str.maketrans({"đ": "d", "Đ": "D"})
# A Message-ID as a reply's headers name one and the stored mailbox keeps it
# (`dw_platform.domain.messages.InternetMessageId`): ``<left@right>``,
# printable ASCII, no space, no ``<`` or ``>`` inside.
_MESSAGE_ID: Final = re.compile(r"<[!-;=?-~]{1,994}>")
_TABLE: Final = (
    '<table border="1" cellspacing="0" cellpadding="4" style="border-collapse:collapse">'
)


def message_id(value: object) -> str | None:
    """``value`` when it is one well-formed Message-ID, else None: what a
    flow reports is a claim, and only a Message-ID is taken from it."""
    return value if isinstance(value, str) and _MESSAGE_ID.fullmatch(value) else None


def new_message_id(token: uuid.UUID, mailbox: str) -> str:
    """The Message-ID a mail DW queues is sent with: unique by ``token``
    (the mail's own id), on the domain of the mailbox it goes from, as
    `email.utils.make_msgid` writes one. Recorded with the mail and written
    into its job, so a reply naming it is known to answer that mail."""
    return f"<dw.{token.hex}@{mailbox.rpartition('@')[2].lower()}>"


def _cells(line: str) -> list[str]:
    """A table row's cells, ``| a | b |`` or ``a | b``; none for any other line."""
    text = line.strip()
    if "|" not in text:
        return []
    cells = [c.strip() for c in text.removeprefix("|").removesuffix("|").split("|")]
    return cells if len(cells) > 1 else []


def _html_body(text: str, *, tables: bool) -> str:
    """``text`` as the HTML body: escaped whole, then lines broken. With
    ``tables``, two or more rows in a row with as many cells become one
    table, its first row the header; a cell stays the escaped text it was."""
    lines = html.escape(text).split("\n")
    if not tables:
        return "<br>".join(lines)
    out: list[str] = []
    for width, group in itertools.groupby(lines, key=lambda line: len(_cells(line))):
        block = list(group)
        if width == 0 or len(block) < 2:
            out.extend(block)
            continue
        rows = "".join(
            "<tr>" + "".join(f"<{tag}>{c}</{tag}>" for c in _cells(line)) + "</tr>"
            for n, line in enumerate(block)
            for tag in ["th" if n == 0 else "td"]
        )
        out.append(f"{_TABLE}{rows}</table>")
    return "<br>".join(out)


@dataclass(frozen=True, slots=True)
class Receipt:
    """What a flow wrote back for one job."""

    mailbox: str
    name: str
    status: Literal["sent", "failed"]
    # The Message-ID the flow says the mail went with, as it wrote it: a
    # claim, read through `message_id`. None: it said none.
    message_id: str | None = None


def file_names(names: Sequence[str]) -> list[str]:
    """The names a job's files are written under and listed by, in order,
    which are the names the recipient receives: a letter's marks dropped
    (``Bản vẽ.pdf`` is ``Ban ve.pdf``), then ASCII letters, digits and a few
    marks (anything else is ``_``), so a sender's name cannot climb out of the
    job's folder, and no two alike ignoring case, as the share's file system
    compares them (a second ``a.pdf`` is ``a (2).pdf``). The job and the
    folder both take this answer, so the flow finds every file the job
    names, and a page saying what went shows this answer too."""
    taken: set[str] = set()
    kept: list[str] = []
    for name in names:
        bare = "".join(
            c
            for c in unicodedata.normalize("NFKD", name.translate(_UNMARKED))
            if not unicodedata.combining(c)
        )
        safe = "".join(c if c in _NAME_CHARS else "_" for c in bare).strip(" .")
        safe = safe[:_NAME_MAX] or "attachment"
        stem, dot, extension = safe.rpartition(".")
        if not dot:
            stem, extension = safe, ""
        candidate, n = safe, 1
        while candidate.lower() in taken:
            n += 1
            candidate = f"{stem} ({n}){dot}{extension}"
        taken.add(candidate.lower())
        kept.append(candidate)
    return kept


def flow_job(
    *,
    job_id: str,
    mailbox: str,
    to: Sequence[str],
    cc: Sequence[str],
    subject: str,
    body_text: str,
    signature: str | None,
    attachments: Sequence[str],
    in_reply_to: str | None = None,
    references: Sequence[str] = (),
    message_id: str | None = None,
    tables: bool = False,
) -> bytes:
    """The job a person's flow reads (`infra/onprem/README.md`, "Sending mail
    from each case owner's own mailbox"): one flow serves every context, so its
    fields have this one owner. The body is text, sent as HTML for Outlook,
    with the sender's ``signature`` appended (`mail_signature.signed`) and
    escaped with it: nothing a person typed becomes markup. ``attachments``
    are listed as `file_names` writes them. ``in_reply_to`` and
    ``references`` (oldest first), only for a mail that answers one it
    names, are written only then, so every other job reads as before.
    ``message_id``, the Message-ID the mail is to go with (`new_message_id`),
    likewise only when given: a flow that cannot set it sends the mail
    anyway, and says in its receipt which one it used where it can.
    ``tables``, for a context whose drafts write tables as ``|`` rows, sends
    them as HTML tables (`_html_body`)."""
    job: dict[str, object] = {
        "job": job_id,
        "from": mailbox,
        "to": ";".join(to),
        "cc": ";".join(cc),
        "subject": subject,
        "body_html": _html_body(signed(body_text, signature), tables=tables),
        "attachments": file_names(attachments),
    }
    if in_reply_to is not None:
        job["in_reply_to"] = in_reply_to
        job["references"] = " ".join(references)
    if message_id is not None:
        job["message_id"] = message_id
    return json.dumps(job, ensure_ascii=False, indent=1).encode("utf-8")


class OutboxFolderPort(Protocol):
    """The share's outbox folders, one per mailbox (`dw_platform.adapters.outbox_folder`)."""

    def reachable(self) -> bool:
        """Whether the share is there at all: while it is not, no mailbox
        reads as connected, which says nothing about its flow."""
        ...

    def connected(self, mailbox: str) -> bool:
        """Whether ``mailbox`` has an outbox folder: its flow is set up."""
        ...

    def write(
        self, mailbox: str, name: str, job: bytes, attachments: Sequence[tuple[str, bytes]]
    ) -> None:
        """The job and its files under `file_names`, the job last: a flow
        sees it complete."""
        ...

    def withdraw(self, mailbox: str, name: str) -> bool:
        """Take the job ``name`` back before its flow sends it, with its
        files. True: it was still in the folder and this call removed it.
        False: it was not there, so a flow took it (or never needed to: its
        receipt may be on its way). Raises ``OSError`` when the share refuses
        or is not there: the job may still be sent.

        True promises that the folder holds the job no more, and nothing
        about a flow that read it before: the removal and the read are not
        one transaction, and the customer site's folder is a synced copy (the
        flow reads the cloud's, where a removal arrives later). A caller
        waits for the removal to be seen, and takes a receipt that comes
        anyway as the truth."""
        ...

    def receipts(self) -> Sequence[Receipt]: ...

    def forget(self, receipt: Receipt) -> None:
        """Move a handled receipt aside: it is not read again."""
        ...
