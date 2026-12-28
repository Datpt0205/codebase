"""`OutboxFolderPort` over the share's folders: one folder per mailbox,
named by its address, as each person's Power Automate flow sees it
(`infra/onprem/README.md`, "Sending mail from each case owner's own mailbox", says
how a flow is set up).

    <root>/<mailbox>/outbox/<job>.json          the job the flow sends
    <root>/<mailbox>/outbox/files/<job>/<name>  the files it attaches
    <root>/<mailbox>/receipts/<job>.json        {"status": "sent" | "failed"}
    <root>/<mailbox>/receipts/done/<job>.json   a receipt the lane has read

Once a receipt is read, the job's files are removed (the flow deleted the job
itself; a job DW withdraws goes with its files, `withdraw`), and a read
receipt is kept `DONE_KEPT` before it goes: nothing else cleans this share,
and every job would otherwise stay on it for good.

A mailbox with no `outbox` folder is not connected: its person's flow is not
set up. Files are written to a temporary name and renamed, the job last, so
a flow that sees a job finds its files. A receipt is read as a small JSON
object and nothing else: anything unreadable counts as failed, never as sent.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Final, Literal

from dw_platform.application.outbox_folder import Receipt, file_names, message_id

logger = logging.getLogger("dw_platform.outbox_folder")

_RECEIPT_MAX_BYTES: Final = 4096
# How long a read receipt stays in `receipts/done/` for a person to look at.
DONE_KEPT: Final = timedelta(days=30)


def _atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.part")
    temporary.write_bytes(data)
    os.replace(temporary, path)


@dataclass(frozen=True)
class FolderOutbox:
    """Implements `OutboxFolderPort`."""

    root: Path

    def _box(self, mailbox: str) -> Path:
        return self.root / mailbox.lower()

    def connected(self, mailbox: str) -> bool:
        return (self._box(mailbox) / "outbox").is_dir()

    def reachable(self) -> bool:
        """Whether the share's root is there (the mail folder watch's
        `OutboxFoldersPort`): an unmounted share is not "not connected"."""
        return self.root.is_dir()

    def write(
        self, mailbox: str, name: str, job: bytes, attachments: Sequence[tuple[str, bytes]]
    ) -> None:
        outbox = self._box(mailbox) / "outbox"
        named = file_names([file_name for file_name, _ in attachments])
        for file_name, (_, data) in zip(named, attachments, strict=True):
            _atomic(outbox / "files" / name / file_name, data)
        _atomic(outbox / f"{name}.json", job)

    def withdraw(self, mailbox: str, name: str) -> bool:
        outbox = self._box(mailbox) / "outbox"
        if not outbox.is_dir():
            # An unmounted share would read as "the flow took it".
            raise FileNotFoundError("the outbox folder is not there")
        try:
            # One removal, so of this call and a flow deleting the job only
            # one finds it there.
            (outbox / f"{name}.json").unlink()
        except FileNotFoundError:
            return False
        # A flow that read the job before it went finds no file to attach,
        # and says "failed" instead of sending.
        self._remove_files(mailbox, name)
        return True

    def receipts(self) -> Sequence[Receipt]:
        found: list[Receipt] = []
        if not self.root.is_dir():
            return found
        for box in sorted(p for p in self.root.iterdir() if p.is_dir()):
            folder = box / "receipts"
            if not folder.is_dir():
                continue
            for path in sorted(folder.glob("*.json")):
                status, sent_with = _read(path)
                found.append(
                    Receipt(mailbox=box.name, name=path.stem, status=status, message_id=sent_with)
                )
        return found

    def forget(self, receipt: Receipt) -> None:
        box = self._box(receipt.mailbox)
        folder = box / "receipts"
        source = folder / f"{receipt.name}.json"
        if source.exists():
            (folder / "done").mkdir(exist_ok=True)
            os.replace(source, folder / "done" / source.name)
        # Sent or failed, the flow is done with the job's files.
        self._remove_files(receipt.mailbox, receipt.name)
        _prune(folder / "done", older_than=time.time() - DONE_KEPT.total_seconds())

    def _remove_files(self, mailbox: str, name: str) -> None:
        """The job's attached files. A receipt's name comes from a file on
        the share, so only a folder directly under `files/` is ever removed,
        never one a name like ".." reaches."""
        files = self._box(mailbox) / "outbox" / "files"
        job_files = files / name
        if job_files.parent.resolve() == files.resolve() and name not in ("", ".", ".."):
            shutil.rmtree(job_files, ignore_errors=True)


def _prune(folder: Path, *, older_than: float) -> None:
    """Remove the receipts in `folder` last changed before `older_than`."""
    if not folder.is_dir():
        return
    for path in folder.glob("*.json"):
        try:
            if path.stat().st_mtime < older_than:
                path.unlink()
        except OSError:
            logger.warning("outbox: could not prune %s", path.name)


def _read(path: Path) -> tuple[Literal["sent", "failed"], str | None]:
    """``sent`` only when the receipt says exactly that, and the Message-ID
    it reports the mail went with, only when it is one (`message_id`)."""
    try:
        if path.stat().st_size > _RECEIPT_MAX_BYTES:
            return "failed", None
        said = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return "failed", None
    if not isinstance(said, dict):
        return "failed", None
    return ("sent" if said.get("status") == "sent" else "failed"), message_id(
        said.get("message_id")
    )


@dataclass(frozen=True)
class FakeFlow:
    """A stand-in for the people's Power Automate flows, for tests and the
    local demo only: every job in a connected outbox is "sent" (nothing leaves
    the machine), receipted, and kept under `outbox/sent/` to look at. The
    worker refuses it in a deployed profile."""

    root: Path
    # What the flow answers: "sent", or "failed" to try the failure path.
    answer: str = "sent"

    def run(self) -> int:
        """Each job waiting in every outbox receipted once; how many."""
        handled = 0
        if not self.root.is_dir():
            return handled
        for box in sorted(p for p in self.root.iterdir() if p.is_dir()):
            outbox = box / "outbox"
            if not outbox.is_dir():
                continue
            for job in sorted(outbox.glob("*.json")):
                receipts = box / "receipts"
                receipts.mkdir(exist_ok=True)
                said: dict[str, object] = {"status": self.answer}
                # The Message-ID the job asked for is the one it "went" with.
                try:
                    asked = json.loads(job.read_text(encoding="utf-8")).get("message_id")
                except (OSError, ValueError, AttributeError):
                    asked = None
                if asked is not None:
                    said["message_id"] = asked
                (receipts / job.name).write_text(json.dumps(said), encoding="utf-8")
                (outbox / "sent").mkdir(exist_ok=True)
                os.replace(job, outbox / "sent" / job.name)
                handled += 1
        return handled
