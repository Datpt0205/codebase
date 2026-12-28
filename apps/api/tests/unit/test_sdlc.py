"""`scripts/sdlc.py`: a broken link in a product's record is said by name, and
a status is refused until its evidence exists.

Each refusal starts from the worked example (`docs/sdlc/example`), which
passes, and breaks one thing: so a check that stops looking turns a test red.
"""

from __future__ import annotations

import importlib.util
import re
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[4]
SPEC = "products/leave-requests/specs/NP-01-nhan-va-duyet-don.spec.md"
CASES = "products/leave-requests/test-cases.md"
UAT = "products/leave-requests/uat.md"
FIND = "products/leave-requests/discovery.md"
PLAN = "products/leave-requests/plan.md"
TICKET = "plans/leave-requests/basic/issues/01-don-tu-thu-toi-so.md"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("sdlc", REPO / "scripts" / "sdlc.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["sdlc"] = module
    spec.loader.exec_module(module)
    return module


sdlc = _load()


@pytest.fixture
def record(tmp_path: Path) -> Path:
    shutil.copytree(REPO / "docs" / "sdlc" / "example", tmp_path / "x")
    return tmp_path / "x"


def _product(record: Path, repo: Path = REPO) -> Any:
    [product] = sdlc.products(repo, record / "products", record / "plans")
    return product


def _edit(record: Path, file: str, old: str, new: str) -> None:
    path = record / file
    # Without the padding prettier gives a table, which moves with its widest cell.
    text = re.sub(r" +\|", " |", path.read_text(encoding="utf-8"))
    assert old in text, f"{file} no longer holds {old!r}: the test would prove nothing"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _row(record: Path, file: str, first: str, change: Callable[[list[str]], None]) -> None:
    path = record / file
    lines = path.read_text(encoding="utf-8").splitlines()
    [at] = [i for i, line in enumerate(lines) if line.startswith(f"| {first} ")]
    cells = [c.strip() for c in lines[at].strip()[1:-1].split("|")]
    change(cells)
    lines[at] = "| " + " | ".join(cells) + " |"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _set(index: int, value: str) -> Callable[[list[str]], None]:
    def change(cells: list[str]) -> None:
        cells[index] = value

    return change


def _said(record: Path, repo: Path = REPO) -> str:
    return "\n".join(_product(record, repo).check())


def test_the_products_of_this_repository_hold() -> None:
    assert [line for p in sdlc.products() for line in p.check()] == []


def test_the_worked_example_holds_and_is_not_empty(record: Path) -> None:
    product = _product(record)
    assert product.check() == []
    assert len(product.specs[0].live) == 9
    assert len(product.tickets) == 3
    assert product.next_step().startswith("7 build")


@pytest.mark.parametrize(
    ("file", "old", "new", "said"),
    [
        (SPEC, "| BR-02 |", "| trưởng nhóm nói |", "NP-01.03 names no source"),
        (SPEC, "| BR-02 |", "| BR-09 |", "NP-01.03 cites BR-09, which does not exist"),
        (SPEC, "| QD-01 |", "| docs/adr/9999-none.md |", "cites docs/adr/9999-none.md"),
        (SPEC, "- CH-01 (", "- CH-07 (", "CH-07 is not in discovery.md"),
        (SPEC, "## Quyền", "## Phân quyền", "section missing: Quyền"),
        (SPEC, "id: NP-01", "id: NP-02", "carries the spec's id"),
        (SPEC, "status: approved", "status: done", "status is one of"),
        (SPEC, "| NP-01.02 |", "| NP-01.01 |", "NP-01.01 is used twice"),
        (SPEC, "approved_by: Người ký trong ví dụ", "approved_by:", "without approved_by"),
        (TICKET, "NP-01.05", "NP-01.55", "covers NP-01.55, which no spec has"),
        (
            TICKET,
            "Covers: NP-01.01, NP-01.03, NP-01.04, NP-01.05, NP-01.09",
            "",
            "names the requirements it covers",
        ),
        (TICKET, ", NP-01.05", "", "no ticket covers NP-01.05"),
        (CASES, "| TC-008 | NP-01.06 |", "| TC-008 | NP-01.01 |", "NP-01.06 has no test case"),
        (UAT, "NP-01.03", "NP-01.33", "UAT-02 names NP-01.33"),
        (PLAN, "specs: [NP-01]", "specs: []", "without naming its specs"),
        (PLAN, "specs: [NP-01]", "specs: [NP-02]", "approved while spec NP-02 is not"),
        (PLAN, "approved_on: 2026-12-28", "approved_on:", "plan.md: approved without"),
        (SPEC, "status: approved", "status: reviewed", "approved while spec NP-01 is not"),
        (SPEC, "status: approved", "status: draft", "draft with a name in approved_by"),
    ],
)
def test_a_broken_link_is_said(record: Path, file: str, old: str, new: str, said: str) -> None:
    _edit(record, file, old, new)
    assert said in _said(record)


@pytest.mark.parametrize("review", ["NP-01-po", "plan-tech-lead"])
@pytest.mark.parametrize("how", ["missing", "failed"])
def test_a_status_needs_its_judge(record: Path, review: str, how: str) -> None:
    path = record / "products/leave-requests/reviews" / f"{review}.md"
    if how == "missing":
        path.unlink()
    else:
        _edit(record, f"products/leave-requests/reviews/{review}.md", "pass", "fail")
    assert f"without a passing reviews/{review}.md" in _said(record)


def test_a_blocking_question_holds_the_approval_until_it_is_answered(record: Path) -> None:
    _row(record, FIND, "CH-01", _set(3, "có"))
    assert "while CH-01 blocks and has no answer" in _said(record)
    _row(record, FIND, "CH-01", _set(4, "Nhân sự duyệt thay"))
    assert _said(record) == ""


def test_a_default_nobody_adopted_holds_the_approval(record: Path) -> None:
    _row(record, FIND, "QD-01", _set(2, "mặc định, chờ duyệt"))
    assert "approved while QD-01 is a default nobody adopted" in _said(record)
    _row(record, FIND, "QD-01", _set(2, "Nhân sự C"))
    assert _said(record) == ""


def test_only_a_persons_ticket_may_cover_no_requirement(record: Path) -> None:
    path = record / TICKET
    bare = re.sub(r"^Covers:.*$", "Covers:", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
    path.write_text(bare, encoding="utf-8")
    assert "a ticket names the requirements it covers" in _said(record)
    human = re.sub(r"^Status:.*$", "Status: ready-for-human", bare, flags=re.MULTILINE)
    path.write_text(human, encoding="utf-8")
    assert "a ticket names the requirements it covers" not in _said(record)


@pytest.mark.parametrize(
    ("file", "said"),
    [(SPEC, "claimed while NP-01 is not approved"), (PLAN, "claimed while plan.md is not")],
)
def test_nobody_builds_before_the_gates(record: Path, file: str, said: str) -> None:
    path = record / TICKET
    text = path.read_text(encoding="utf-8")
    path.write_text(re.sub(r"(?m)^Status:.*$", "Status: claimed", text), encoding="utf-8")
    assert "claimed while" not in _said(record)
    _edit(record, file, "status: approved", "status: draft")
    assert said in _said(record)


def test_work_cannot_be_finished_around_the_gates(record: Path) -> None:
    said = "resolved while plan.md was never approved"
    ticket = record / TICKET
    done = re.sub(r"(?m)^Status:.*$", "Status: resolved", ticket.read_text(encoding="utf-8"))
    ticket.write_text(done, encoding="utf-8")
    _edit(record, PLAN, "status: approved", "status: draft")
    assert said not in _said(record)
    path = record / PLAN
    text = path.read_text(encoding="utf-8")
    path.write_text(re.sub(r"(?m)^approved_on:.*$", "approved_on:", text), encoding="utf-8")
    assert said in _said(record)


def test_a_named_test_must_exist(record: Path, tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "test_leave.py").write_text("def test_two_days() -> None: ...\n")
    _row(record, CASES, "TC-001", _set(5, "`test_leave.py::test_two_days`"))
    assert _said(record, repo) == ""
    _row(record, CASES, "TC-001", _set(5, "`test_leave.py::test_three_days`"))
    assert "TC-001: no test test_leave.py::test_three_days" in _said(record, repo)
    _row(record, CASES, "TC-001", _set(5, "xong"))
    assert "TC-001: write `file::test`" in _said(record, repo)


def _finish(record: Path, status: str) -> None:
    """The example taken to the end, everything a status costs paid."""
    _edit(record, SPEC, "status: approved", f"status: {status}")
    for review in ("verify", "security"):
        (record / f"products/leave-requests/reviews/NP-01-{review}.md").write_text(
            "---\nverdict: pass\n---\n", encoding="utf-8"
        )
    for ticket in (record / "plans").rglob("*.md"):
        text = ticket.read_text(encoding="utf-8")
        ticket.write_text(text.replace("ready-for-agent", "resolved"), encoding="utf-8")
    for number in range(1, 12):
        _row(record, CASES, f"TC-{number:03}", _set(5, "tay"))
    _row(record, UAT, "UAT-02", _set(1, ", ".join(f"NP-01.0{n}" for n in range(2, 10))))
    for row in ("UAT-01", "UAT-02"):
        _row(record, UAT, row, _set(4, "đạt"))
        _row(record, UAT, row, _set(5, "Nhân sự C, 2026-12-28"))


def test_verified_and_accepted_can_be_earned(record: Path) -> None:
    _finish(record, "verified")
    assert _said(record) == ""
    assert _product(record).next_step().startswith("9 GATE C")
    _edit(record, SPEC, "status: verified", "status: accepted")
    assert _said(record) == ""
    assert _product(record).next_step().startswith("10 lessons")


def test_verified_is_refused_without_its_evidence(record: Path) -> None:
    _finish(record, "verified")
    _row(record, CASES, "TC-004", _set(5, "chưa"))
    _edit(record, TICKET, "resolved", "claimed")
    (record / "products/leave-requests/reviews/NP-01-security.md").unlink()
    said = _said(record)
    assert "while TC-004 (NP-01.04) has not run" in said
    assert "while ticket 01-don-tu-thu-toi-so.md is claimed" in said
    assert "without a passing reviews/NP-01-security.md" in said


@pytest.mark.parametrize(
    ("cell", "value"), [(4, "không đạt"), (4, ""), (5, "")], ids=["failed", "not run", "unsigned"]
)
def test_accepted_needs_a_signed_pass(record: Path, cell: int, value: str) -> None:
    _finish(record, "accepted")
    _row(record, UAT, "UAT-01", _set(cell, value))
    assert "accepted while UAT-01 (NP-01.01) has no signed result" in _said(record)


def test_accepted_needs_every_requirement_on_a_uat_row(record: Path) -> None:
    _finish(record, "accepted")
    _row(record, UAT, "UAT-02", _set(1, "NP-01.03"))
    assert "accepted while NP-01.05 is on no UAT row" in _said(record)


def test_a_dropped_requirement_keeps_its_row_and_asks_for_nothing(record: Path) -> None:
    _row(record, SPEC, "NP-01.05", _set(2, "Bỏ (2026-12-28, Nhân sự C, không cần)"))
    _edit(record, TICKET, ", NP-01.05", "")
    for case in ("TC-006", "TC-009"):
        _row(record, CASES, case, _set(1, "NP-01.01"))
    assert _said(record) == ""


def test_the_srs_holds_every_requirement_and_no_editor_notes(record: Path) -> None:
    _edit(record, SPEC, "## Cần hỏi", "## Giới hạn khi sửa\n\nghi chú nội bộ\n\n## Cần hỏi")
    text = sdlc.srs(_product(record))
    assert set(re.findall(r"NP-01\.\d\d", text)) == {f"NP-01.0{n}" for n in range(1, 10)}
    assert "ghi chú nội bộ" not in text
    assert "### Cần hỏi" in text


def test_a_new_product_starts_from_the_templates_and_never_overwrites(tmp_path: Path) -> None:
    template = REPO / "docs" / "products" / "_template"
    shutil.copytree(template, tmp_path / "docs" / "products" / "_template")
    made = sdlc.new("invoice-check", tmp_path)
    assert (made / "discovery.md").is_file()
    [product] = sdlc.products(tmp_path)
    assert product.check() == []
    assert product.next_step().startswith("1 discovery")
    with pytest.raises(SystemExit, match="exists already"):
        sdlc.new("invoice-check", tmp_path)
    with pytest.raises(SystemExit, match="lowercase"):
        sdlc.new("../escape", tmp_path)


def test_the_spec_template_carries_the_keys_and_sections_the_check_wants(tmp_path: Path) -> None:
    template = REPO / "docs/products/_template/specs/_spec.md.template"
    specs = tmp_path / "docs/products/one/specs"
    specs.mkdir(parents=True)
    shutil.copy(template, specs / "XX-01-one.spec.md")
    [product] = sdlc.products(tmp_path)
    assert product.check() == ["one: XX-01-one.spec.md: XX-01.01 cites BR-01, which does not exist"]


def test_every_skill_and_agent_the_steps_name_exists() -> None:
    rule = (REPO / ".claude/rules/sdlc.md").read_text(encoding="utf-8")
    table = "\n".join(line for line in rule.splitlines() if line.startswith("|"))
    named = set(re.findall(r"`([a-z]+(?:-[a-z]+)+)`", table)) - {"code-review"}
    assert len(named) >= 12
    here = {p.parent.name for p in (REPO / ".claude/skills").glob("*/SKILL.md")}
    here |= {p.stem for p in (REPO / ".claude/agents").glob("*.md")}
    assert named - here == set()


def test_a_judge_holds_no_edit_tool() -> None:
    for name in ("po-reviewer", "tech-lead", "spec-verifier", "security-reviewer", "qa-reviewer"):
        text = (REPO / f".claude/agents/{name}.md").read_text(encoding="utf-8")
        [tools] = re.findall(r"^tools: (.+)$", text, re.MULTILINE)
        assert not {"Write", "Edit", "NotebookEdit"} & {t.strip() for t in tools.split(",")}
