"""The share's outbox folders (a context's outbound mail):
a job is written with its files first, a receipt counts as sent only when it
says exactly that, and a sender's file name cannot leave the job's folder."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest

from dw_platform.adapters.outbox_folder import FakeFlow, FolderOutbox
from dw_platform.application.outbox_folder import (
    Receipt,
    file_names,
    flow_job,
    message_id,
    new_message_id,
)

pytestmark = pytest.mark.unit

BOX = "Pic@Example.com"


def _connected(root: Path) -> FolderOutbox:
    (root / BOX.lower() / "outbox").mkdir(parents=True)
    return FolderOutbox(root)


def test_a_mailbox_without_an_outbox_folder_is_not_connected(tmp_path: Path) -> None:
    assert not FolderOutbox(tmp_path).connected(BOX)
    assert _connected(tmp_path).connected(BOX)


def test_the_share_is_reachable_only_while_its_root_is_there(tmp_path: Path) -> None:
    """The mail folder watch reads a gone root as unknown, not "not connected"."""
    assert FolderOutbox(tmp_path).reachable()
    assert not FolderOutbox(tmp_path / "unmounted").reachable()


def test_the_job_and_its_files_are_written_and_a_name_cannot_climb_out(tmp_path: Path) -> None:
    outbox = _connected(tmp_path)
    outbox.write(BOX, "job-1", b"{}", [("../../evil.exe", b"x"), ("báo giá.pdf", b"y")])

    folder = tmp_path / BOX.lower() / "outbox"
    assert (folder / "job-1.json").read_bytes() == b"{}"
    written = sorted(p.name for p in (folder / "files" / "job-1").iterdir())
    assert written == ["_.._evil.exe", "bao gia.pdf"]
    assert not list(folder.rglob("*.part"))


def test_every_file_the_job_names_is_in_its_folder(tmp_path: Path) -> None:
    """Shared ticket 30: the flow opens `files/<job>/<name>` for each name
    the job lists. A Vietnamese name, or two files called alike (case
    ignored, as the share compares names), must still name a file there."""
    files = [("Bản vẽ.pdf", b"1"), ("spec.pdf", b"2"), ("SPEC.pdf", b"3"), ("spec.pdf", b"4")]
    names = [name for name, _ in files]
    job = flow_job(
        job_id="job-1",
        mailbox=BOX,
        to=["a@b.vn"],
        cc=[],
        subject="s",
        body_text="b",
        signature=None,
        attachments=names,
    )
    _connected(tmp_path).write(BOX, "job-1", job, files)

    listed = json.loads(job)["attachments"]
    folder = tmp_path / BOX.lower() / "outbox" / "files" / "job-1"
    assert listed == ["Ban ve.pdf", "spec.pdf", "SPEC (2).pdf", "spec (3).pdf"]
    assert [(folder / name).read_bytes() for name in listed] == [b"1", b"2", b"3", b"4"]
    assert file_names(["...", "a"]) == ["attachment", "a"]


def test_a_vietnamese_name_reaches_the_recipient_readable() -> None:
    """Shared ticket 30's review: the names a job lists are the names the
    supplier receives, so a letter loses its marks rather than becoming
    ``_``. What is no Latin letter at all still cannot pass."""
    assert file_names(["Bản vẽ GT-01.pdf", "Đơn đặt hàng ĐỢT 2.xlsx", "Báo giá.PDF"]) == [
        "Ban ve GT-01.pdf",
        "Don dat hang DOT 2.xlsx",
        "Bao gia.PDF",
    ]
    assert file_names(["图纸.pdf", "a/../b.pdf"]) == ["__.pdf", "a_.._b.pdf"]


@pytest.mark.parametrize(
    ("content", "status"),
    [
        (json.dumps({"status": "sent"}), "sent"),
        (json.dumps({"status": "failed"}), "failed"),
        (json.dumps({"status": "SENT"}), "failed"),
        (json.dumps(["sent"]), "failed"),
        ("not json", "failed"),
        (json.dumps({"status": "sent", "pad": "x" * 5000}), "failed"),
    ],
)
def test_a_receipt_is_sent_only_when_it_says_exactly_that(
    tmp_path: Path, content: str, status: str
) -> None:
    receipts = tmp_path / "box" / "receipts"
    receipts.mkdir(parents=True)
    (receipts / "job-1.json").write_text(content, encoding="utf-8")

    assert FolderOutbox(tmp_path).receipts() == [Receipt("box", "job-1", status)]  # type: ignore[arg-type]


def test_a_read_receipt_is_moved_aside_and_not_read_again(tmp_path: Path) -> None:
    outbox = _connected(tmp_path)
    outbox.write(BOX, "job-1", b"{}", [])
    assert FakeFlow(tmp_path).run() == 1

    (receipt,) = outbox.receipts()
    assert receipt == Receipt(BOX.lower(), "job-1", "sent")
    outbox.forget(receipt)
    assert outbox.receipts() == []


def test_a_read_receipt_takes_its_jobs_files_with_it_and_no_other(tmp_path: Path) -> None:
    """Nothing else cleans the share: once a job's receipt is read, its
    attached files are removed (found writing the flow's document, 30/11)."""
    outbox = _connected(tmp_path)
    outbox.write(BOX, "job-1", b"{}", [("a.pdf", b"1")])
    outbox.write(BOX, "job-2", b"{}", [("b.pdf", b"2")])
    files = tmp_path / BOX.lower() / "outbox" / "files"
    receipts = tmp_path / BOX.lower() / "receipts"
    receipts.mkdir()
    (receipts / "job-1.json").write_text('{"status": "sent"}', encoding="utf-8")

    (receipt,) = outbox.receipts()
    outbox.forget(receipt)

    assert not (files / "job-1").exists()
    assert (files / "job-2" / "b.pdf").read_bytes() == b"2"


@pytest.mark.parametrize("name", ["..", "."])
def test_a_receipt_named_to_climb_out_removes_nothing(tmp_path: Path, name: str) -> None:
    outbox = _connected(tmp_path)
    outbox.write(BOX, "job-1", b"{}", [("a.pdf", b"1")])

    outbox.forget(Receipt(BOX.lower(), name, "sent"))

    assert (tmp_path / BOX.lower() / "outbox" / "job-1.json").exists()
    assert (tmp_path / BOX.lower() / "outbox" / "files" / "job-1" / "a.pdf").exists()


def test_a_read_receipt_is_kept_a_while_then_goes(tmp_path: Path) -> None:
    import os
    import time

    from dw_platform.adapters.outbox_folder import DONE_KEPT

    outbox = _connected(tmp_path)
    done = tmp_path / BOX.lower() / "receipts" / "done"
    done.mkdir(parents=True)
    old, recent = done / "old.json", done / "recent.json"
    old.write_text("{}", encoding="utf-8")
    recent.write_text("{}", encoding="utf-8")
    past = time.time() - DONE_KEPT.total_seconds() - 60
    os.utime(old, (past, past))

    outbox.forget(Receipt(BOX.lower(), "job-9", "sent"))

    assert not old.exists() and recent.exists()


def _job(**extra: object) -> dict[str, object]:
    job: dict[str, object] = json.loads(
        flow_job(
            job_id="job-1",
            mailbox=BOX,
            to=["a@b.vn"],
            cc=[],
            subject="s",
            body_text="b",
            signature=None,
            attachments=[],
            **extra,  # type: ignore[arg-type]
        )
    )
    return job


def test_the_job_names_the_message_id_dw_made_only_when_it_made_one() -> None:
    """A reply to DW's mail names the Message-ID it went with: the job asks
    the flow for the one DW recorded, and a job given none reads as before."""
    made = new_message_id(uuid.UUID(int=7), BOX)

    assert made == "<dw.00000000000000000000000000000007@example.com>"
    assert message_id(made) == made
    assert _job(message_id=made)["message_id"] == made
    assert "message_id" not in _job()


@pytest.mark.parametrize(
    ("said", "kept"),
    [
        ("<flow-1@example.com>", "<flow-1@example.com>"),
        ("flow-1@example.com", None),
        ("<a b@example.com>", None),
        ("<a<b>@example.com>", None),
        (42, None),
        (None, None),
    ],
)
def test_a_receipt_carries_the_message_id_the_flow_says_only_when_it_is_one(
    tmp_path: Path, said: object, kept: str | None
) -> None:
    receipts = tmp_path / "box" / "receipts"
    receipts.mkdir(parents=True)
    (receipts / "job-1.json").write_text(
        json.dumps({"status": "sent", "message_id": said}), encoding="utf-8"
    )

    assert FolderOutbox(tmp_path).receipts() == [Receipt("box", "job-1", "sent", kept)]


def test_the_fake_flow_says_the_job_went_with_the_message_id_it_asked_for(
    tmp_path: Path,
) -> None:
    outbox = _connected(tmp_path)
    made = new_message_id(uuid.UUID(int=8), BOX)
    outbox.write(BOX, "job-1", json.dumps(_job(message_id=made)).encode(), [])

    FakeFlow(tmp_path).run()

    assert outbox.receipts() == [Receipt(BOX.lower(), "job-1", "sent", made)]


def test_a_job_still_waiting_is_withdrawn_with_its_files_and_nothing_else(tmp_path: Path) -> None:
    outbox = _connected(tmp_path)
    outbox.write(BOX, "job-1", b"{}", [("a.pdf", b"x")])
    outbox.write(BOX, "job-2", b"{}", [("b.pdf", b"y")])

    assert outbox.withdraw(BOX, "job-1")

    folder = tmp_path / BOX.lower() / "outbox"
    assert not (folder / "job-1.json").exists() and not (folder / "files" / "job-1").exists()
    assert (folder / "job-2.json").exists() and (folder / "files" / "job-2" / "b.pdf").exists()
    # Only the other is left for the flow.
    assert FakeFlow(tmp_path).run() == 1


def test_a_job_the_flow_took_is_not_said_to_be_withdrawn_and_keeps_its_files(
    tmp_path: Path,
) -> None:
    """The flow reads the files after it took the job: they stay for it."""
    outbox = _connected(tmp_path)
    outbox.write(BOX, "job-1", b"{}", [("a.pdf", b"x")])
    (tmp_path / BOX.lower() / "outbox" / "job-1.json").unlink()

    assert not outbox.withdraw(BOX, "job-1")
    assert (tmp_path / BOX.lower() / "outbox" / "files" / "job-1" / "a.pdf").exists()


def test_a_share_that_is_not_there_withdraws_nothing_and_says_so(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        FolderOutbox(tmp_path / "unmounted").withdraw(BOX, "job-1")
