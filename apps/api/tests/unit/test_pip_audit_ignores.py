"""The dated pip-audit ignores (`security/pip-audit-ignores.txt`): an
ignore is a decision with a date, and the scan fails again once it passes."""

from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[4]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "pip_audit_ignores", _ROOT / "scripts" / "pip_audit_ignores.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


m = _load()
TEXT = "# why\nPYSEC-1 2027-01-12 a reason\n\nPYSEC-2 2026-12-01 another\n"


def test_an_ignore_in_force_is_passed_and_comments_are_not() -> None:
    assert m.ignores("# c\nPYSEC-1 2027-01-12 why\n", date(2026, 12, 12)) == ["PYSEC-1"]


def test_an_ignore_past_its_date_fails_the_scan() -> None:
    with pytest.raises(SystemExit, match="PYSEC-2"):
        m.ignores(TEXT, date(2026, 12, 12))


def test_the_shipped_list_is_in_force_and_dated() -> None:
    text = (_ROOT / "security" / "pip-audit-ignores.txt").read_text(encoding="utf-8")
    assert m.ignores(text, date(2026, 12, 28))
