"""Reachability: every API route against the web's calls to it.

Two facts the repository owns, compared:

- the OpenAPI snapshot (`contracts/openapi/openapi.json`), every route the
  API serves, by method;
- the web's TypeScript (`apps/web`, `packages/typescript`, tests and the
  generated `.d.ts` excluded): every `/api/v1/...` string it builds, with the
  method the call names (`this.request("GET", ...)`, `this.post<...>(...)`,
  `method: "DELETE"`).

A route no call reaches is a feature with no screen (failure-modes.md #1).
Two hops, because the web calls through `@dw/api-client`: a route is reached
when a call outside the client names it, or when the client method that
names it is itself called (`.method(`) from outside the client.

What it cannot see: a call made with a path assembled out of pieces that are
not one string (`${BASE}` is resolved from a `const BASE = "/api/v1/..."` in
the same file; anything else interpolated matches one path segment), a page
that calls the method and is itself reachable by nobody (`test_reachability_
pages` asks that), and whether the screen shows what the route answers.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from reachability import REPO_ROOT, assert_reachable

pytestmark = pytest.mark.unit

_METHODS = ("get", "post", "put", "patch", "delete")
_CLIENT = "packages/typescript/api-client/"
_START = re.compile(r"/api/v1/|\$\{BASE\}")
_VERB = re.compile(
    r'"(GET|POST|PUT|PATCH|DELETE)"|\.(get|post|put|patch|delete)\w*<|method:\s*"(\w+)"',
    re.IGNORECASE,
)
# A class member of the client: two spaces, a name, its parameters.
_MEMBER = re.compile(r"^  (?:async\s+)?(\w+)\s*(?:<[^\n]*?>)?\(", re.MULTILINE)


@dataclass(frozen=True)
class _Call:
    file: str
    offset: int
    method: str | None
    pattern: re.Pattern[str]


def _routes() -> list[tuple[str, str]]:
    spec = json.loads((REPO_ROOT / "contracts/openapi/openapi.json").read_text(encoding="utf-8"))
    return [(m.upper(), p) for p, ops in spec["paths"].items() for m in ops if m in _METHODS]


def _sources() -> dict[str, str]:
    found = {}
    for base in ("apps/web", "packages/typescript"):
        for path in sorted((REPO_ROOT / base).rglob("*.ts*")):
            rel = path.relative_to(REPO_ROOT).as_posix()
            parts = path.relative_to(REPO_ROOT).parts
            if (
                path.suffix not in (".ts", ".tsx")
                or path.name.endswith((".test.ts", ".test.tsx", ".spec.ts", ".d.ts"))
                or any(p in ("node_modules", "generated", "__tests__", "e2e") for p in parts)
                or any(p.startswith(".next") for p in parts)
            ):
                continue
            found[rel] = path.read_text(encoding="utf-8")
    return found


def _template_at(text: str, i: int) -> str:
    """The path written from ``i`` to the string's end, `${...}` kept whole."""
    out, depth = [], 0
    while i < len(text):
        if text.startswith("${", i):
            depth += 1
            out.append("${")
            i += 2
            continue
        c = text[i]
        if c == "}" and depth:
            depth -= 1
        elif depth == 0 and (c in "\"'`?#,)" or c.isspace()):
            break
        out.append(c)
        i += 1
    return "".join(out)


def _calls(sources: dict[str, str]) -> Iterator[_Call]:
    for file, text in sources.items():
        consts = dict(re.findall(r'const (\w+) = "(/api/v1[^"]*)"', text))
        for start in _START.finditer(text):
            template = _template_at(text, start.start())
            for name, value in consts.items():
                template = template.replace("${" + name + "}", value)
            if not template.startswith("/api/v1/"):
                continue
            pieces = re.split(r"(\$\{[^}]*\}|\{[A-Za-z_]+\})", template)
            regex = "".join("[^/]*" if p.startswith(("${", "{")) else re.escape(p) for p in pieces)
            verbs = [
                next(g for g in v.groups() if g)
                for v in _VERB.finditer(text, max(0, start.start() - 160), start.start())
            ]
            yield _Call(
                file, start.start(), verbs[-1].upper() if verbs else None, re.compile(regex + "$")
            )


def _member_at(text: str, offset: int) -> str | None:
    names = [m.group(1) for m in _MEMBER.finditer(text) if m.start() < offset]
    return names[-1] if names else None


def _orphans() -> dict[str, str]:
    sources = _sources()
    calls = list(_calls(sources))
    outside = "\n".join(t for f, t in sources.items() if not f.startswith(_CLIENT))
    orphans = {}
    for method, path in _routes():
        concrete = re.sub(r"\{[^}]+\}", "x", path)
        hits = [c for c in calls if c.method in (method, None) and c.pattern.match(concrete)]
        what = f"{method} {path}"
        if not hits:
            orphans[what] = "in the OpenAPI snapshot; no web source builds this method and path"
            continue
        members = set()
        for call in hits:
            if not call.file.startswith(_CLIENT):
                break
            member = _member_at(sources[call.file], call.offset)
            members.add(member)
            if member and re.search(rf"\.{member}\b", outside):
                break
        else:
            orphans[what] = (
                f"called only by @dw/api-client's {sorted(m for m in members if m)}, "
                "which no page or component calls"
            )
    return orphans


def test_every_route_is_called_by_the_web() -> None:
    assert_reachable(
        "api_routes_called",
        _orphans(),
        compares="contracts/openapi/openapi.json with the web's calls",
    )
