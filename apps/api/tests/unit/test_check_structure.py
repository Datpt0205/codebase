"""`scripts/check_structure.py`: one business question, one place that answers it.

Each test breaks what the check guards, in a small repository of its own, and
sees it said.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[4]
CASE = "packages/python/dw_x/src/dw_x/domain/case.py"
OWNER = "packages/python/dw_x/src/dw_x/application/next_steps.py"
WEB = "apps/web/app/x/step.ts"
REGISTER = "packages/python/dw_x/docs/questions.yaml"
SETTINGS = f"""
ceilings: {{file_lines: 40, class_lines: 20, function_lines: 8}}
include: ["packages/python/*/src/*.py", "apps/web/*.ts"]
exclude: ["*/__tests__/*"]
decision_owners: ["{OWNER}"]
not_enforced: [{{path: "packages/python/dw_other/*", why: w, decided_by: d}}]
"""


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_structure", REPO / "scripts" / "check_structure.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


structure = _load()


class Tree:
    """A repository of its own, with a baseline taken from what it holds."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.git("init", "-q")
        self.put("quality/structure.yaml", SETTINGS)
        self.put(CASE, "def waits(case):\n    return case.status is CaseStatus.OPEN\n")
        self.put(OWNER, "def next_step(status):\n    return status == 'open'\n")
        self.put(WEB, 'export const waits = (c) => c.status === "open";\n')
        self.questions(also=[f"{CASE}::waits"])
        assert self.run("--write") == 0
        self.commit()

    def git(self, *args: str) -> None:
        who = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
        subprocess.run(["git", *who, *args], cwd=self.root, check=True, capture_output=True)

    def put(self, path: str, text: str) -> None:
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text, encoding="utf-8", newline="\n")

    def add(self, path: str, text: str) -> None:
        self.put(path, (self.root / path).read_text(encoding="utf-8") + text)

    def questions(self, *, also: list[str], owner: str | None = None, **more: str) -> None:
        entry = {"id": "next-step", "question": "Whom does it wait for?"}
        entry |= {"owner": owner or f"{OWNER}::next_step", "also_answered_by": also, **more}  # type: ignore[dict-item]
        self.put(REGISTER, json.dumps([entry]))

    def commit(self) -> None:
        self.git("add", "-A")
        self.git("commit", "-qm", "x", "--no-verify")

    def run(self, *args: str) -> int:
        return int(structure.main(list(args), root=self.root))


@pytest.fixture
def tree(tmp_path: Path) -> Tree:
    return Tree(tmp_path)


def test_a_tree_as_its_baseline_has_it_passes(tree: Tree) -> None:
    assert tree.run() == 0
    assert tree.run("--base", "HEAD") == 0


@pytest.mark.parametrize(
    ("path", "text"),
    [
        (CASE, "def late(case):\n    return case.status in {CaseStatus.OPEN}\n"),
        (CASE, "def late(case):\n    match case.status:\n        case _:\n            return 1\n"),
        (WEB, "export const late = (c) => OPEN.has(c.status);\n"),
        (WEB, "export const late = (c) => 'open' !== c.status;\n"),
    ],
)
def test_one_more_place_that_reads_the_status_is_said(
    tree: Tree, path: str, text: str, capsys: pytest.CaptureFixture[str]
) -> None:
    tree.add(path, text)
    assert tree.run() == 1
    assert f"status_checks: {path} is 2, allowed 1" in capsys.readouterr().out


def test_a_short_name_of_the_status_hides_nothing(tree: Tree) -> None:
    new = CASE.replace("case.py", "other.py")
    tree.put(new, "from dw_x.s import CaseStatus\n_S = CaseStatus\nOPEN = lambda x: x is _S.OPEN\n")
    assert tree.run() == 1


def test_the_owner_an_http_number_and_a_test_are_not_counted(tree: Tree) -> None:
    tree.add(OWNER, "def head(status):\n    return status == 'priced'\n")
    tree.add(CASE, "def answered(response):\n    return response.status == 200\n")
    tree.add(WEB, "export const missing = (r) => r.status === 404;\n")
    tree.put("apps/web/app/x/__tests__/a.ts", 'c.status === "open";\n')
    tree.put("packages/python/dw_other/src/dw_other/a.py", "x = case.status == 'open'\n")
    assert tree.run() == 0


def test_code_past_a_ceiling_is_said(tree: Tree, capsys: pytest.CaptureFixture[str]) -> None:
    new = CASE.replace("case.py", "big.py")
    body = "".join(f"        self.a{i} = {i}\n" for i in range(45))
    tree.put(new, f"class Big:\n    def __init__(self):\n{body}")
    assert tree.run() == 1
    said = capsys.readouterr().out
    assert f"file_lines: {new} is" in said
    assert f"class_lines: {new}::Big is" in said
    assert f"function_lines: {new}::Big.__init__ is" in said


def test_a_rise_is_recorded_with_a_reason_only(tree: Tree) -> None:
    tree.add(CASE, "def late(case):\n    return case.status == 'open'\n")
    assert tree.run("--write") == 1
    assert tree.run() == 1
    assert tree.run("--write", "--reason", "built before the rule") == 0
    assert tree.run("--base", "HEAD") == 0
    held = json.loads((tree.root / "quality/structure-baseline.json").read_text("utf-8"))
    assert held["raised"] == {CASE: "built before the rule"}


def test_a_baseline_raised_by_hand_is_said(tree: Tree) -> None:
    path = tree.root / "quality/structure-baseline.json"
    held = json.loads(path.read_text("utf-8"))
    held["status_checks"][CASE] = 9
    path.write_text(json.dumps(held), encoding="utf-8")
    assert tree.run() == 0  # nothing to compare it with
    assert tree.run("--base", "HEAD") == 1


def test_a_drop_recorded_cannot_grow_back(tree: Tree) -> None:
    tree.put(CASE, "def waits(case):\n    return next_step(case)\n")
    assert tree.run("--write") == 0
    tree.add(CASE, "OPEN = case.status == 'open'\n")
    assert tree.run() == 1


def test_a_question_answered_in_one_more_place_is_said(tree: Tree) -> None:
    tree.questions(also=[f"{CASE}::waits", f"{WEB}::waits"])
    assert tree.run("--base", "HEAD") == 1
    tree.questions(also=[f"{CASE}::waits", f"{WEB}::waits"], found="2026-12-30")
    assert tree.run("--base", "HEAD") == 1  # which place it was is not said
    tree.questions(
        also=[f"{CASE}::waits", f"{WEB}::waits"], found="2026-12-30, waits: there before"
    )
    assert tree.run("--base", "HEAD") == 0
    tree.questions(also=[])  # one place fewer
    assert tree.run("--base", "HEAD") == 0


@pytest.mark.parametrize("gone", [f"{CASE}::moved", "packages/python/dw_x/src/dw_x/gone.py"])
def test_a_register_naming_what_is_not_there_is_said(tree: Tree, gone: str) -> None:
    tree.questions(also=[gone])
    assert tree.run() == 1
    tree.questions(also=[], owner=gone)
    assert tree.run() == 1


def test_the_gate_measures_what_is_staged(tree: Tree) -> None:
    tree.add(CASE, "def late(case):\n    return case.status == 'open'\n")
    assert tree.run("--staged") == 0
    tree.git("add", CASE)
    assert tree.run("--staged") == 1
