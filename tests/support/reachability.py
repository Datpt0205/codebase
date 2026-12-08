"""The reachability allowlist, read by every `test_reachability_*` module.

failure-modes.md #1 ("Declared, and nobody reads it", found 10x) as a test
rather than a question: each reachability test compares two facts the
repository already owns (a contract and its server, a route and the web's
calls, a port and the deployed composition, a scope and the roles that hold
it, a setting and its readers, a page and the links to it) and fails on an
orphan that `tests/reachability-allowlist.yaml` does not explain.

An entry also fails once it explains nothing: the orphan it named is wired,
or gone, and the entry goes with it. So the file is always today's list of
what is declared and not reachable, never a history of it.

What none of these tests can see is whether a person can USE the thing on
their screen against the deployed profile's real sources. That is the
`checking-reachability` skill's question (`.claude/skills/`), asked by
opening the page.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
ALLOWLIST = REPO_ROOT / "tests" / "reachability-allowlist.yaml"
_KINDS = frozenset({"gap", "by_design"})
_REQUIRED = frozenset({"what", "kind", "why", "decided_by"})
_ALLOWED = _REQUIRED | {"until"}


# What a hosted production runs: the base, production's overlay and the
# hosting overlay applied last (`scripts/deploy.sh`, ADR 0009). A product that
# deploys with more overlays lists them here.
COMPOSE_FILES = (
    "docker-compose.yml",
    "docker-compose.prod.yml",
    "docker-compose.host.yml",
)


def forwarded(service: str) -> set[str]:
    """The environment variables the production compose hands ``service``."""
    names: set[str] = set()
    for file in COMPOSE_FILES:
        compose = yaml.safe_load((REPO_ROOT / "infra" / "compose" / file).read_text("utf-8"))
        names |= set((compose["services"].get(service) or {}).get("environment") or {})
    return names


@dataclass(frozen=True)
class Entry:
    what: str
    kind: str
    why: str
    decided_by: str
    until: str | None


def allowlist(section: str) -> dict[str, Entry]:
    """The entries of one section. A malformed entry fails here, not as a
    silent pass: an entry with no reason or no decider is not an
    explanation."""
    data = yaml.safe_load(ALLOWLIST.read_text(encoding="utf-8")) or {}
    rows = data.get(section)
    if rows is None:
        raise AssertionError(f"{ALLOWLIST.name} has no section {section!r}")
    entries: dict[str, Entry] = {}
    for row in rows or ():
        if not isinstance(row, dict) or not _REQUIRED <= row.keys() <= _ALLOWED:
            raise AssertionError(
                f"[{section}] an entry needs {sorted(_REQUIRED)} (and optionally `until`): {row!r}"
            )
        what = str(row["what"])
        if row["kind"] not in _KINDS:
            raise AssertionError(f"[{section}] {what}: kind is one of {sorted(_KINDS)}")
        if not str(row["why"]).strip() or not str(row["decided_by"]).strip():
            raise AssertionError(f"[{section}] {what}: `why` and `decided_by` must say something")
        if what in entries:
            raise AssertionError(f"[{section}] {what} is listed twice")
        until = row.get("until")
        entries[what] = Entry(
            what,
            row["kind"],
            str(row["why"]),
            str(row["decided_by"]),
            None if until is None else str(until),
        )
    return entries


def assert_reachable(section: str, orphans: Mapping[str, str], *, compares: str) -> None:
    """Fail on an orphan no entry of ``section`` explains, and on an entry
    that explains no orphan. ``orphans`` maps each orphan to the sentence
    naming the two facts that disagree about it; ``compares`` says which
    two facts the whole test compares. An entry's ``what`` may be a glob
    (`fnmatch`), for fields one name pattern reads."""
    entries = allowlist(section)

    def explained(orphan: str) -> bool:
        return any(fnmatchcase(orphan, what) for what in entries)

    unexplained = sorted(o for o in orphans if not explained(o))
    stale = sorted(w for w in entries if not any(fnmatchcase(o, w) for o in orphans))
    problems: list[str] = []
    if unexplained:
        problems.append(
            "Orphans no allowlist entry explains:\n"
            + "\n".join(f"  - {o}: {orphans[o]}" for o in unexplained)
        )
    if stale:
        problems.append(
            "Allowlist entries that explain no orphan any more (delete them):\n"
            + "\n".join(f"  - {w}" for w in stale)
        )
    assert not problems, (
        f"[{section}] compares {compares}.\n"
        + "\n".join(problems)
        + f"\nWire it or delete it; or add an entry under `{section}` in "
        "tests/reachability-allowlist.yaml with `kind`, `why` and `decided_by` "
        "(.claude/skills/checking-reachability/SKILL.md)."
    )
