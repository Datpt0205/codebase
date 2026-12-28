"""The delivery record of a product (`docs/products/<product>/`), checked.

    uv run python scripts/sdlc.py new <product>     copy the templates
    uv run python scripts/sdlc.py status            where each product stands, and the next step
    uv run python scripts/sdlc.py check             fail on a broken link or an unearned status
    uv run python scripts/sdlc.py srs <product>     one document for the customer to read and sign

The chain it follows: a business rule (`BR-01`) or decision (`QD-01`) is the
source of a requirement (`BG-01.01`), a ticket covers it, a test case proves
it, a person accepts it. A status is a claim, and each claim has a price: see
`_claims`. The rules in words are `.claude/rules/sdlc.md`.

What it cannot see: whether a requirement says what the customer meant,
whether the test named proves the words beside it, and whether the name in
`approved_by` is a person who really agreed. People and the reviewing agents
read for those.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any, Final

import yaml

REPO: Final = Path(__file__).resolve().parents[1]
STATUSES: Final = ("draft", "reviewed", "approved", "verified", "accepted")
SPEC_KEYS: Final = (
    "id",
    "title",
    "status",
    "updated",
    "approved_by",
    "approved_on",
    "screens",
    "code",
    "adr",
    "related",
)
# The sections of a spec in their order; True: always there.
SPEC_SECTIONS: Final = {
    "Mục đích": True,
    "Phạm vi": True,
    "Luồng": True,
    "Yêu cầu": True,
    "Số liệu": False,
    "Trạng thái": False,
    "Khi thiếu hoặc lỗi": True,
    "Quyền": True,
    "Cấu hình": False,
    "Giới hạn khi sửa": False,
    "Cần hỏi": True,
}
MANUAL: Final = "tay"
NOT_YET: Final = "chưa"
PASSED: Final = "đạt"
DROPPED: Final = "Bỏ ("
PROPOSED: Final = "chờ duyệt"

_PRODUCT: Final = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
_SPEC_NAME: Final = re.compile(r"^([A-Z]{2,4}-\d{2})-[a-z0-9]+(?:-[a-z0-9]+)*\.spec\.md$")
_REQ: Final = re.compile(r"\b[A-Z]{2,4}-\d{2}\.\d{2}\b")
_SOURCE: Final = re.compile(r"\b(?:BR|QD|NFR)-\d{2}\b|docs/adr/[\w.-]+\.md")
_QUESTION: Final = re.compile(r"\bCH-\d{2}\b")
_TEST: Final = re.compile(r"`(?P<file>[\w.-]+)::(?P<name>[^`]+)`")
_FIELD: Final = re.compile(r"^\**(?P<key>Status|Covers):?\**:?\s*(?P<value>.*)$", re.MULTILINE)
_BLANK: Final = {"", "…", "..."}


def _split(text: str) -> tuple[dict[str, Any], str]:
    parts = text.split("---\n", 2)
    if len(parts) != 3 or parts[0].strip():
        return {}, text
    return yaml.safe_load(parts[1]) or {}, parts[2]


def _rows(text: str, first: str) -> list[list[str]]:
    """The table rows whose first cell matches; a pipe inside a cell is `\\|`."""
    found = []
    for line in text.splitlines():
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]]
        if cells and re.fullmatch(first, cells[0]):
            found.append(cells)
    return found


def _cell(row: list[str], index: int) -> str:
    return row[index] if index < len(row) else ""


@dataclass(frozen=True)
class Spec:
    path: Path
    head: dict[str, Any]
    body: str

    @property
    def id(self) -> str:
        return str(self.head.get("id", ""))

    @property
    def status(self) -> str:
        return str(self.head.get("status", ""))

    def at_least(self, status: str) -> bool:
        return self.status in STATUSES[STATUSES.index(status) :]

    @cached_property
    def rows(self) -> list[list[str]]:
        return _rows(self.body, _REQ.pattern)

    @cached_property
    def live(self) -> list[str]:
        """Requirement ids still wanted: a dropped one keeps its row and its id."""
        return [r[0] for r in self.rows if not _cell(r, 2).startswith(DROPPED)]


@dataclass
class Product:
    root: Path
    plans: Path
    repo: Path
    problems: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.root.name

    def _read(self, name: str) -> tuple[dict[str, Any], str]:
        path = self.root / name
        return _split(path.read_text(encoding="utf-8")) if path.is_file() else ({}, "")

    @cached_property
    def discovery(self) -> tuple[dict[str, Any], str]:
        return self._read("discovery.md")

    @cached_property
    def srs(self) -> tuple[dict[str, Any], str]:
        return self._read("srs.md")

    @cached_property
    def plan(self) -> tuple[dict[str, Any], str]:
        return self._read("plan.md")

    @cached_property
    def specs(self) -> list[Spec]:
        return [
            Spec(p, *_split(p.read_text(encoding="utf-8")))
            for p in sorted((self.root / "specs").glob("*.md"))
        ]

    @cached_property
    def sources(self) -> set[str]:
        known = {r[0] for r in _rows(self.discovery[1], r"(?:BR|QD)-\d{2}")}
        return known | {r[0] for r in _rows(self.srs[1], r"NFR-\d{2}")}

    @cached_property
    def proposed(self) -> set[str]:
        """Decisions nobody has made yet: a default an agent chose, no name on it."""
        return {
            r[0] for r in _rows(self.discovery[1], r"QD-\d{2}") if PROPOSED in _cell(r, 2).lower()
        }

    @cached_property
    def questions(self) -> dict[str, bool]:
        """Each question, and whether it is open AND blocks: asked, not answered."""
        return {
            r[0]: _cell(r, 3).lower().startswith("có") and _cell(r, 4) in _BLANK
            for r in _rows(self.discovery[1], _QUESTION.pattern)
        }

    @cached_property
    def tickets(self) -> list[tuple[Path, str, list[str]]]:
        found = []
        for path in sorted((self.plans / self.name).rglob("issues/*.md")):
            fields = {
                m["key"]: m["value"] for m in _FIELD.finditer(path.read_text(encoding="utf-8"))
            }
            covers = _REQ.findall(fields.get("Covers", ""))
            found.append((path, fields.get("Status", "").strip(), covers))
        return found

    @cached_property
    def cases(self) -> list[list[str]]:
        return _rows(self._read("test-cases.md")[1], r"TC-\d{3}")

    @cached_property
    def uat(self) -> list[list[str]]:
        return _rows(self._read("uat.md")[1], r"UAT-\d{2,3}")

    def cases_of(self, req: str) -> list[list[str]]:
        return [c for c in self.cases if req in _REQ.findall(_cell(c, 1))]

    def uat_of(self, req: str) -> list[list[str]]:
        return [u for u in self.uat if req in _REQ.findall(_cell(u, 1))]

    # ------------------------------------------------------------ the checks --

    def _say(self, where: Path | str, what: str) -> None:
        self.problems.append(f"{self.name}: {Path(where).name}: {what}")

    def check(self) -> list[str]:
        self.problems = []
        self._shape()
        self._links()
        for spec in self.specs:
            if spec.status in STATUSES:
                self._claims(spec)
        if self.plan[0].get("status") == "approved":
            self._plan_claims()
        return self.problems

    def _shape(self) -> None:
        if not _PRODUCT.match(self.name):
            self._say(self.root, "a product folder is lowercase-with-dashes")
        seen: set[str] = set()
        for spec in self.specs:
            named = _SPEC_NAME.match(spec.path.name)
            if not named or named[1] != spec.id:
                self._say(spec.path, "the name is <ID>-<slug>.spec.md and carries the spec's id")
            if tuple(spec.head) != SPEC_KEYS:
                self._say(spec.path, f"front matter keys, in this order: {', '.join(SPEC_KEYS)}")
            if spec.status not in STATUSES:
                self._say(spec.path, f"status is one of {', '.join(STATUSES)}")
            titles = re.findall(r"^## (.+)$", spec.body, re.MULTILINE)
            if titles != [s for s in SPEC_SECTIONS if s in titles]:
                self._say(spec.path, "a section is unknown, repeated or out of order")
            for section, always in SPEC_SECTIONS.items():
                if always and section not in titles:
                    self._say(spec.path, f"section missing: {section}")
            if not spec.rows:
                self._say(spec.path, "no requirement")
            for row in spec.rows:
                if row[0] in seen:
                    self._say(spec.path, f"{row[0]} is used twice")
                seen.add(row[0])
                if not row[0].startswith(f"{spec.id}."):
                    self._say(spec.path, f"{row[0]} belongs to another spec")

    def _links(self) -> None:
        known = {r[0] for spec in self.specs for r in spec.rows}
        for spec in self.specs:
            for row in spec.rows:
                cited = _SOURCE.findall(_cell(row, 3))
                if not cited:
                    self._say(spec.path, f"{row[0]} names no source (BR-, QD-, NFR- or an ADR)")
                for source in cited:
                    there = (
                        (self.repo / source).is_file() if "/" in source else source in self.sources
                    )
                    if not there:
                        self._say(spec.path, f"{row[0]} cites {source}, which does not exist")
            for question in set(_QUESTION.findall(spec.body)) - set(self.questions):
                self._say(spec.path, f"{question} is not in discovery.md")
        for path, status, covers in self.tickets:
            if not covers and status != "ready-for-human":
                self._say(path, "a ticket names the requirements it covers (Covers:)")
            if status == "claimed":
                self._ready(path, {req.split(".")[0] for req in covers})
            # Not the spec's own approval: a changed requirement clears that one,
            # and the work it had already passed stays done.
            if status == "resolved" and covers and not self.plan[0].get("approved_on"):
                self._say(path, "resolved while plan.md was never approved (gate B)")
            for req in set(covers) - known:
                self._say(path, f"covers {req}, which no spec has")
        for name, rows in (("test-cases.md", self.cases), ("uat.md", self.uat)):
            for row in rows:
                named = set(_REQ.findall(_cell(row, 1)))
                if not named:
                    self._say(name, f"{row[0]} names no requirement")
                for req in named - known:
                    self._say(name, f"{row[0]} names {req}, which no spec has")
        for case in self.cases:
            how = _cell(case, 5)
            if how in (MANUAL, NOT_YET):
                continue
            tests = list(_TEST.finditer(how))
            if not tests:
                self._say("test-cases.md", f"{case[0]}: write `file::test`, {MANUAL} or {NOT_YET}")
            for test in tests:
                if not self._test_exists(test["file"], test["name"]):
                    self._say("test-cases.md", f"{case[0]}: no test {test['file']}::{test['name']}")

    def _ready(self, ticket: Path, wanted: set[str]) -> None:
        """Work starts after both gates."""
        for spec in self.specs:
            if spec.id in wanted and not spec.at_least("approved"):
                self._say(ticket, f"claimed while {spec.id} is not approved (gate A)")
        if self.plan[0].get("status") != "approved":
            self._say(ticket, "claimed while plan.md is not approved (gate B)")

    def _test_exists(self, file: str, name: str) -> bool:
        for root in ("packages", "apps", "tests"):
            for path in (self.repo / root).rglob(file):
                if "node_modules" in path.parts:
                    continue
                text = path.read_text(encoding="utf-8")
                wanted = (
                    [f"def {name}("] if file.endswith(".py") else [f"{q}{name}{q}" for q in "\"'`"]
                )
                if any(w in text for w in wanted):
                    return True
        return False

    def _passed(self, review: str) -> bool:
        return str(self._read(f"reviews/{review}.md")[0].get("verdict")) == "pass"

    def _claims(self, spec: Spec) -> None:
        """What each status costs. A later one also pays for those before it."""
        say = self._say
        if spec.at_least("reviewed") and not self._passed(f"{spec.id}-po"):
            say(spec.path, f"{spec.status} without a passing reviews/{spec.id}-po.md")
        if not spec.at_least("approved") and spec.head.get("approved_by"):
            say(spec.path, f"{spec.status} with a name in approved_by: clear it until gate A")
        if spec.at_least("approved"):
            if not (spec.head.get("approved_by") and spec.head.get("approved_on")):
                say(spec.path, f"{spec.status} without approved_by and approved_on")
            for question in sorted(set(_QUESTION.findall(spec.body))):
                if self.questions.get(question):
                    say(spec.path, f"{spec.status} while {question} blocks and has no answer")
            cited = {s for row in spec.rows for s in _SOURCE.findall(_cell(row, 3))}
            for decision in sorted(cited & self.proposed):
                say(spec.path, f"{spec.status} while {decision} is a default nobody adopted")
            for row in spec.rows:
                if any(_cell(row, i) in _BLANK for i in (1, 2)):
                    say(spec.path, f"{spec.status} while {row[0]} is not written")
        if spec.at_least("verified"):
            for review in ("verify", "security"):
                if not self._passed(f"{spec.id}-{review}"):
                    say(spec.path, f"{spec.status} without a passing reviews/{spec.id}-{review}.md")
            for path, status, covers in self.tickets:
                if set(covers) & set(spec.live) and status != "resolved":
                    say(spec.path, f"{spec.status} while ticket {path.name} is {status or 'open'}")
            for req in spec.live:
                cases = self.cases_of(req)
                if not cases:
                    say(spec.path, f"{spec.status} while {req} has no test case")
                for case in cases:
                    if _cell(case, 5) == NOT_YET:
                        say(spec.path, f"{spec.status} while {case[0]} ({req}) has not run")
        if spec.at_least("accepted"):
            for req in spec.live:
                rows = self.uat_of(req)
                if not rows:
                    say(spec.path, f"accepted while {req} is on no UAT row")
                for row in rows:
                    if _cell(row, 4).lower() != PASSED or _cell(row, 5) in _BLANK:
                        say(spec.path, f"accepted while {row[0]} ({req}) has no signed result")

    def _plan_claims(self) -> None:
        head = self.plan[0]
        if not (head.get("approved_by") and head.get("approved_on")):
            self._say("plan.md", "approved without approved_by and approved_on")
        if not self._passed("plan-tech-lead"):
            self._say("plan.md", "approved without a passing reviews/plan-tech-lead.md")
        by_id = {s.id: s for s in self.specs}
        covered = {req for _, _, covers in self.tickets for req in covers}
        if not head.get("specs"):
            self._say("plan.md", "approved without naming its specs")
        for spec_id in head.get("specs") or []:
            spec = by_id.get(spec_id)
            if spec is None or not spec.at_least("approved"):
                self._say("plan.md", f"approved while spec {spec_id} is not")
                continue
            for req in spec.live:
                if req not in covered:
                    self._say("plan.md", f"approved while no ticket covers {req}")
                if not self.cases_of(req):
                    self._say("plan.md", f"approved while {req} has no test case")

    # -------------------------------------------------------------- the view --

    def next_step(self) -> str:
        """The first thing missing, in the order of `.claude/rules/sdlc.md`."""
        if self.discovery[0].get("status") != "approved":
            return "1 discovery: skill ba-discovery, then the person confirms discovery.md"
        if not self.specs:
            return "2 requirements: skill ba-spec"
        for spec in self.specs:
            if spec.status == "draft":
                return f"3 PO review of {spec.id}: agent po-reviewer"
            if spec.status == "reviewed":
                return f"3 GATE A, {spec.id}: a person approves the spec"
        planned = set(self.plan[0].get("specs") or [])
        if self.plan[0].get("status") != "approved" or {s.id for s in self.specs} - planned:
            return (
                "4-6 screens, plan, tickets, test cases: skills ux-brief, sa-plan, plan-tickets,"
                " qa-test-design; agent tech-lead; then GATE B, a person approves plan.md"
            )
        waiting = [p.name for p, status, _ in self.tickets if status != "resolved"]
        if waiting:
            return f"7 build: skill dev-ticket, {len(waiting)} ticket(s) left, first {waiting[0]}"
        for spec in self.specs:
            if spec.status == "approved":
                return f"8 verify {spec.id}: agents spec-verifier, qa-reviewer, security-reviewer"
            if spec.status == "verified":
                return f"9 GATE C, {spec.id}: skills ops-release, uat-handover; customer accepts"
        return "10 lessons: skill sdlc-retro"

    def summary(self) -> str:
        lines = [f"{self.name}: next is {self.next_step()}"]
        for spec in self.specs:
            covered = sum(any(r in c for _, _, c in self.tickets) for r in spec.live)
            tested = sum(bool(self.cases_of(r)) for r in spec.live)
            lines.append(
                f"  {spec.id} {spec.head.get('title')}: {spec.status};"
                f" {len(spec.live)} requirements, {covered} in tickets, {tested} with test cases"
            )
        return "\n".join(lines)


def products(
    repo: Path = REPO, root: Path | None = None, plans: Path | None = None
) -> list[Product]:
    """Every product folder; one starting with `_` is a template."""
    root = root or repo / "docs" / "products"
    plans = plans or repo / ".claude" / "plans"
    if not root.is_dir():
        return []
    return [
        Product(p, plans, repo)
        for p in sorted(root.iterdir())
        if p.is_dir() and not p.name.startswith("_")
    ]


def new(name: str, repo: Path = REPO) -> Path:
    if not _PRODUCT.match(name):
        raise SystemExit("A product name is lowercase-with-dashes, for example leave-requests.")
    root = repo / "docs" / "products"
    if (root / name).exists():
        raise SystemExit(f"{root / name} exists already; nothing was changed.")
    shutil.copytree(root / "_template", root / name)
    return root / name


def srs(product: Product) -> str:
    """The SRS with every spec behind it: generated, so the two cannot differ."""
    head, body = product.srs
    parts = [f"# {head.get('title', product.name)}\n", body.strip()]
    for spec in product.specs:
        text = re.sub(r"^# .+\n", "", spec.body.strip(), count=1)
        # Notes for whoever edits the code; a customer signs the rest.
        text = re.sub(r"^## Giới hạn khi sửa\n.*?(?=^## |\Z)", "", text, flags=re.M | re.S)
        text = re.sub(r"^## ", "### ", text, flags=re.M)
        parts.append(f"## {spec.id} {spec.head.get('title')}\n\n{text.strip()}")
    return "\n\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("new").add_argument("product")
    commands.add_parser("status")
    commands.add_parser("check")
    export = commands.add_parser("srs")
    export.add_argument("product")
    export.add_argument("--docx", action="store_true", help="also a Word file (needs pandoc)")
    args = parser.parse_args(argv)

    if args.command == "new":
        made = new(args.product)
        print(f"Created {made.relative_to(REPO).as_posix()}. Next: skill ba-discovery.")
        return 0
    if args.command == "status":
        print("\n".join(p.summary() for p in products()) or "No product yet: `sdlc.py new <name>`.")
        return 0
    if args.command == "check":
        found = products()
        problems = [line for p in found for line in p.check()]
        print("\n".join(problems) if problems else f"OK: {len(found)} product(s), links whole.")
        return 1 if problems else 0

    product = next((p for p in products() if p.name == args.product), None)
    if product is None:
        raise SystemExit(f"No product {args.product}.")
    out = REPO / "build" / "srs" / f"{product.name}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(srs(product), encoding="utf-8", newline="\n")
    print(out)
    if args.docx:
        subprocess.run(["pandoc", str(out), "-o", str(out.with_suffix(".docx"))], check=True)
        print(out.with_suffix(".docx"))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
