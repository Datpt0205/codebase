"""One business question, one owner: the part of that rule a machine can hold.

Rule: `.claude/rules/00-one-answer-per-question.md`. It was written down long
before it was kept, because nothing measured it. This measures it:

- how big files, classes and functions are, against the ceilings of
  `quality/structure.yaml`;
- how often code outside a decision's owner compares a status, in Python and
  on the web, because each such line is one more place that decides;
- `docs/questions.yaml` of each context: every question names one owner that
  exists, and the places that still answer it beside the owner.

What is over today is in `quality/structure-baseline.json` and may only go
down. `--write` records a drop; a rise needs `--reason`, which stays in the
file for the reviewer.

    uv run python scripts/check_structure.py                  # the whole tree
    uv run python scripts/check_structure.py --staged         # staged files only
    uv run python scripts/check_structure.py --base origin/dev
    uv run python scripts/check_structure.py --write [--reason "..."]

It cannot see a rule restated in SQL, in a prompt or under another name: that
is what the register of questions and the reviewer are for.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = "quality/structure.yaml"
BASELINE = "quality/structure-baseline.json"
QUESTIONS = "packages/python/*/docs/questions.yaml"
RULE = ".claude/rules/00-one-answer-per-question.md"
SIZES = ("file_lines", "class_lines", "function_lines")
STATUS = "status_checks"

Counts = dict[str, dict[str, int]]

# A status compared with a word of its own, or looked up in a set of them. An
# HTTP answer's `status === 404` is a number and is not one.
_WEB_STATUS = re.compile(
    r"\bstatus\s*[!=]==?\s*[\"'`]"
    r"|[\"'`]\s*[!=]==?\s*[\w.?!\[\]]*\bstatus\b"
    r"|\.(?:has|includes)\(\s*[\w.?!\[\]]*\bstatus\b"
    r"|\bswitch\s*\(\s*[\w.?!\[\]]*\bstatus\b"
)


@dataclass(frozen=True)
class Settings:
    include: tuple[str, ...]
    exclude: tuple[str, ...]
    ceilings: Mapping[str, int]
    owners: tuple[str, ...]
    not_enforced: tuple[str, ...]

    @classmethod
    def load(cls, root: Path) -> Settings:
        raw = yaml.safe_load((root / SETTINGS).read_text(encoding="utf-8"))
        return cls(
            include=tuple(raw["include"]),
            exclude=tuple(raw["exclude"]),
            ceilings=raw["ceilings"],
            owners=tuple(raw["decision_owners"]),
            not_enforced=tuple(entry["path"] for entry in raw["not_enforced"]),
        )

    def measured(self, path: str) -> bool:
        return (
            any(fnmatch(path, p) for p in self.include)
            and not any(fnmatch(path, p) for p in self.exclude)
            and not any(fnmatch(path, p) for p in self.not_enforced)
        )


def _is_status(node: ast.expr, enums: set[str]) -> bool:
    if isinstance(node, ast.Attribute):
        if node.attr == "status" or (node.attr == "value" and _is_status(node.value, enums)):
            return True
        return isinstance(node.value, ast.Name) and node.value.id in enums
    return isinstance(node, ast.Name) and node.id == "status"


def _status_enums(tree: ast.Module) -> set[str]:
    """`OrderStatus`, however it is imported, and a short name given to it."""
    names = {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if alias.name.endswith("Status")
    }
    names |= {
        n.name for n in tree.body if isinstance(n, ast.ClassDef) and n.name.endswith("Status")
    }
    for node in tree.body:
        if (
            isinstance(node, ast.Assign | ast.AnnAssign)
            and isinstance(node.value, ast.Name)
            and node.value.id in names
        ):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names |= {t.id for t in targets if isinstance(t, ast.Name)}
    return names


def _status_checks(tree: ast.Module) -> int:
    enums = _status_enums(tree)
    found = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Match):
            found += _is_status(node.subject, enums)
        elif isinstance(node, ast.Compare):
            sides = [node.left, *node.comparators]
            number = any(isinstance(s, ast.Constant) and isinstance(s.value, int) for s in sides)
            found += not number and any(_is_status(s, enums) for s in sides)
    return found


def _definitions(body: Iterable[ast.stmt], prefix: str = "") -> Iterator[tuple[str, str, int]]:
    for node in body:
        if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            name = prefix + node.name
            kind = "class_lines" if isinstance(node, ast.ClassDef) else "function_lines"
            yield kind, name, (node.end_lineno or node.lineno) - node.lineno + 1
            yield from _definitions(node.body, f"{name}.")


def measure_file(path: str, text: str, settings: Settings) -> Iterator[tuple[str, str, int]]:
    """What one file adds to the baseline: (measure, key, number)."""
    ceilings = settings.ceilings
    if (lines := text.count("\n")) > ceilings["file_lines"]:
        yield "file_lines", path, lines
    if path.endswith(".py"):
        tree = ast.parse(text)
        for kind, name, size in _definitions(tree.body):
            if size > ceilings[kind]:
                yield kind, f"{path}::{name}", size
        checks = _status_checks(tree)
    else:
        checks = len(_WEB_STATUS.findall(text))
    if checks and not any(fnmatch(path, owner) for owner in settings.owners):
        yield STATUS, path, checks


def measure(root: Path, paths: Iterable[str], settings: Settings) -> Counts:
    counts: Counts = {name: {} for name in (*SIZES, STATUS)}
    for path in paths:
        if settings.measured(path) and (root / path).is_file():
            text = (root / path).read_text(encoding="utf-8")
            for kind, key, number in measure_file(path, text, settings):
                # Two definitions of one name (an overload) count as the larger.
                counts[kind][key] = max(number, counts[kind].get(key, 0))
    return counts


def _allowed(settings: Settings, held: Counts, kind: str, key: str) -> int:
    ceiling = 0 if kind == STATUS else settings.ceilings[kind]
    return held.get(kind, {}).get(key, ceiling)


def rises(settings: Settings, now: Counts, held: Counts) -> list[tuple[str, str, int, int]]:
    return [
        (kind, key, _allowed(settings, held, kind, key), number)
        for kind, keys in now.items()
        for key, number in sorted(keys.items())
        if number > _allowed(settings, held, kind, key)
    ]


def _symbols(path: Path) -> set[str]:
    if path.suffix != ".py":
        return set(re.findall(r"\b(?:function|const|class)\s+(\w+)", path.read_text("utf-8")))
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = {name for _, name, _ in _definitions(tree.body)}
    for node in tree.body:
        targets = (
            node.targets
            if isinstance(node, ast.Assign)
            else [node.target]
            if isinstance(node, ast.AnnAssign)
            else []
        )
        names |= {t.id for t in targets if isinstance(t, ast.Name)}
    return names


def _missing(root: Path, place: str) -> str | None:
    """Why ``place`` (`path` or `path::symbol`) is not there; None: it is."""
    path, _, symbol = place.partition("::")
    if not (root / path).is_file():
        return f"no file {path}"
    if symbol and symbol not in _symbols(root / path):
        return f"no {symbol} in {path}"
    return None


def _short(place: str) -> str:
    """What `found:` calls a place: `Case.waits` is `waits`, a file its name."""
    path, _, symbol = place.partition("::")
    return symbol.rpartition(".")[2] or path.rpartition("/")[2]


def question_problems(
    root: Path, registers: Mapping[str, Any], before: Mapping[str, Any]
) -> list[str]:
    """What is wrong in the registers of questions, and which answer was added.

    ``before``: the same registers on the base commit, where one is given."""
    problems: list[str] = []
    for register, entries in registers.items():
        was = {e["id"]: e for e in before.get(register) or ()}
        seen: set[str] = set()
        for entry in entries or ():
            name = f"{register}: {entry['id']}"
            if entry["id"] in seen:
                problems.append(f"{name}: listed twice")
            seen.add(entry["id"])
            also = entry.get("also_answered_by") or []
            if entry["owner"] is None and not also:
                problems.append(f"{name}: no owner and nobody answers it")
            for place in [entry["owner"], *also]:
                if place is not None and (why := _missing(root, place)):
                    problems.append(f"{name}: {why}; correct the entry in the change that moved it")
            if (old := was.get(entry["id"])) is not None:
                added = set(also) - set(old.get("also_answered_by") or ()) - {old["owner"]}
                # A place found late is honest; one written today is the defect.
                # Each is named: a date alone excused every later one too.
                found = str(entry.get("found") or "")
                unsaid = sorted(
                    place
                    for place in added
                    if not re.search(rf"(?<!\w){re.escape(_short(place))}(?!\w)", found)
                )
                if unsaid:
                    problems.append(
                        f"{name}: answered in one more place ({', '.join(unsaid)}). Read the"
                        " owner instead; a place that was there before is named in `found:`"
                    )
    return problems


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", check=False
    )
    return done.stdout if done.returncode == 0 else ""


def _registers(root: Path, base: str | None = None) -> dict[str, Any]:
    paths = [p.relative_to(root).as_posix() for p in sorted(root.glob(QUESTIONS))]
    if base is None:
        return {p: yaml.safe_load((root / p).read_text(encoding="utf-8")) for p in paths}
    return {p: yaml.safe_load(_git(root, "show", f"{base}:{p}") or "[]") for p in paths}


def _baseline(text: str) -> tuple[Counts, dict[str, str]]:
    raw = json.loads(text) if text else {}
    return {k: v for k, v in raw.items() if k != "raised"}, raw.get("raised", {})


def _said(rise: tuple[str, str, int, int]) -> str:
    kind, key, allowed, number = rise
    return f"{kind}: {key} is {number}, allowed {allowed}"


def write(root: Path, settings: Settings, now: Counts, reason: str | None) -> list[str]:
    path = root / BASELINE
    first = not path.exists()
    held, raised = _baseline("" if first else path.read_text(encoding="utf-8"))
    up = [] if first else rises(settings, now, held)
    if up and not reason:
        return [f"{_said(r)}: a rise needs --reason" for r in up]
    raised = {k: v for k, v in raised.items() if k in {key for m in now.values() for key in m}}
    raised |= {key: reason or "" for _, key, _, _ in up}
    held = {kind: dict(sorted(keys.items())) for kind, keys in now.items()}
    text = json.dumps(
        {**held, "raised": dict(sorted(raised.items()))}, indent=1, ensure_ascii=False
    )
    path.write_text(text + "\n", encoding="utf-8", newline="\n")
    return []


def check(root: Path, settings: Settings, now: Counts, base: str | None) -> list[str]:
    held, raised = _baseline((root / BASELINE).read_text(encoding="utf-8"))
    problems = [_said(r) for r in rises(settings, now, held)]
    before: Mapping[str, Any] = {}
    if base is not None:
        before = _registers(root, base)
        was, _ = _baseline(_git(root, "show", f"{base}:{BASELINE}"))
        if was:
            problems += [
                f"{_said(r)} on {base}: the baseline was raised with no reason in `raised`"
                for r in rises(settings, held, was)
                if not raised.get(r[1])
            ]
    return problems + question_problems(root, _registers(root), before)


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--staged", action="store_true", help="measure staged files only")
    parser.add_argument("--base", help="commit the baseline and the questions are compared with")
    parser.add_argument("--write", action="store_true", help="record today's numbers")
    parser.add_argument("--reason", help="why a number had to rise")
    args = parser.parse_args(argv)
    settings = Settings.load(root)
    listing = (
        ("diff", "--cached", "--name-only")
        if args.staged
        else ("ls-files", "-co", "--exclude-standard")
    )
    now = measure(root, _git(root, *listing).splitlines(), settings)
    problems = (
        write(root, settings, now, args.reason)
        if args.write
        else check(root, settings, now, args.base)
    )
    for problem in problems:
        print(problem)
    if not (args.write or args.staged):
        held, _ = _baseline((root / BASELINE).read_text(encoding="utf-8"))
        if lower := sum(
            n > now[k].get(key, 0) for k, keys in held.items() for key, n in keys.items()
        ):
            print(f"{lower} number(s) went down: record them with --write, or they can grow back.")
    totals = ", ".join(f"{kind} {len(keys)}" for kind, keys in now.items())
    print(f"{len(problems)} structure problem(s). Over the ceiling now: {totals}.")
    if problems:
        print(f"Move the code to the owner of its question, or split it: {RULE}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
