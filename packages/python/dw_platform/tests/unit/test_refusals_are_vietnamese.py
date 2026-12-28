"""A refusal a person can cause on the platform's own pages says why in
Vietnamese (spec NT-03): the page shows the server's sentence only where it is,
and a general one in its place, which tells nobody what to do."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

import dw_platform

pytestmark = pytest.mark.unit

SOURCE = Path(dw_platform.__file__).parent
VIETNAMESE = re.compile(r"[à-ỹđĐ]", re.IGNORECASE)
REFUSALS = {"ConflictError", "PermissionDeniedError", "DomainError", "NotFoundError"}
# The services behind "Duyệt", "Quyền hỗ trợ", the members and the bell. What
# only code can cause (a stamp, a rule version's own bookkeeping) is not here.
READ = (
    "application/admin_console.py",
    "application/approval_handover.py",
    "application/background_failures.py",
    "application/entitlement.py",
    "application/notifications.py",
    "application/provisioning.py",
    "application/support_access.py",
    "adapters/persistence/admin_console_repo.py",
    "adapters/persistence/provisioning_repo.py",
    "adapters/persistence/repositories.py",
    "adapters/persistence/tenant_members.py",
)


def _sentences(path: Path) -> list[tuple[int, str]]:
    """Each refusal's first words, where they are written on the spot."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in REFUSALS
            and node.args
        ):
            words = node.args[0]
            parts = words.values if isinstance(words, ast.JoinedStr) else [words]
            text = "".join(str(p.value) for p in parts if isinstance(p, ast.Constant))
            if text:
                found.append((node.lineno, text))
    return found


@pytest.mark.parametrize("name", READ)
def test_a_refusal_of_the_platforms_pages_is_in_vietnamese(name: str) -> None:
    said = _sentences(SOURCE / name)
    assert [f"{name}:{line} {text}" for line, text in said if not VIETNAMESE.search(text)] == []


def test_the_scan_finds_refusals_to_read() -> None:
    assert sum(len(_sentences(SOURCE / name)) for name in READ) > 30
