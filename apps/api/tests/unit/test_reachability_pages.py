"""Reachability: every web page against the links that lead to it.

Two facts the repository owns, compared:

- the pages, `apps/web/app/**/page.tsx`, each a URL (route groups `(x)`
  dropped, a dynamic segment `[id]` matching one segment; a folder the web
  shows under another address, `apps/web/lib/nav/public-paths.json` (a whole
  subtree) or `shared-paths.json` (one exact address), read as that address,
  since `next.config.ts` sends the folder's own on to it);
- every path string the web writes outside that page itself: the nav
  registry's `href`s, `<Link href>`, `router.push`/`replace`, `redirect`, a
  template literal with `${...}` for one segment.

A page nothing links to is a screen nobody finds (failure-modes.md #1).

What it cannot see: whether the page linking to it is itself reachable (a
link is a string, not a walk from the sidebar), whether the link is shown to
the role the page is for (nav scopes are display, not authorization), and a
path written in pieces that are not one string.
"""

from __future__ import annotations

import json
import re

import pytest
from reachability import REPO_ROOT, assert_reachable

pytestmark = pytest.mark.unit

_APP = REPO_ROOT / "apps" / "web" / "app"
# Shown address: route folder. The owner `next.config.ts` rewrites from.
_SHOWN = REPO_ROOT / "apps" / "web" / "lib" / "nav" / "public-paths.json"
# Shown address: the one folder's page served there, nothing under it (Purchasing's shared pages).
_SHARED = REPO_ROOT / "apps" / "web" / "lib" / "nav" / "shared-paths.json"
_LINKED_FROM = ("apps/web/app", "apps/web/components", "apps/web/lib", "packages/typescript/ui/src")
_PATH = re.compile(r"[\"'`](/[A-Za-z0-9\-_/\[\]${}.()]*)")


def _shown(url: str, shown: dict[str, str], shared: dict[str, str]) -> str:
    """The address a person opens the page at: the folder's, or its shown one."""
    for address, folder in shared.items():
        if url == folder:
            return address
    for address, folder in shown.items():
        if url == folder or url.startswith(folder + "/"):
            return address + url[len(folder) :]
    return url


def _pages() -> dict[str, str]:
    shown = json.loads(_SHOWN.read_text(encoding="utf-8"))
    shared = json.loads(_SHARED.read_text(encoding="utf-8"))
    pages = {}
    for path in sorted(_APP.rglob("page.tsx")):
        parts = path.relative_to(_APP).parts[:-1]
        url = "/" + "/".join(p for p in parts if not (p.startswith("(") and p.endswith(")")))
        pages[_shown(url, shown, shared)] = path.relative_to(REPO_ROOT).as_posix()
    return pages


def _links() -> list[tuple[str, re.Pattern[str]]]:
    links = []
    for base in _LINKED_FROM:
        for path in (REPO_ROOT / base).rglob("*.ts*"):
            if "__tests__" in path.parts or path.name.endswith((".test.ts", ".test.tsx")):
                continue
            rel = path.relative_to(REPO_ROOT).as_posix()
            for match in _PATH.finditer(path.read_text(encoding="utf-8")):
                written = match.group(1)
                if written.startswith("/api/"):
                    continue
                pieces = re.split(r"(\$\{[^}]*\})", written)
                regex = "".join("[^/]+" if p.startswith("${") else re.escape(p) for p in pieces)
                links.append((rel, re.compile(regex + "/?$")))
    return links


def _orphans() -> dict[str, str]:
    links = _links()
    orphans = {}
    for url, file in _pages().items():
        if url == "/":
            continue
        concrete = re.sub(r"\[[^\]]+\]", "x", url)
        if not any(rel != file and link.match(concrete) for rel, link in links):
            orphans[url] = f"{file} exists; no nav entry, link or redirect outside it names {url}"
    return orphans


def test_every_page_is_linked() -> None:
    assert_reachable(
        "web_pages_linked",
        _orphans(),
        compares="apps/web/app/**/page.tsx with the paths the web links to",
    )
