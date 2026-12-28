"""Print pip-audit's `--ignore-vuln` arguments from
`security/pip-audit-ignores.txt`, and fail when one is past its date: an
ignore is a dated decision, never a permanent one."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / "security" / "pip-audit-ignores.txt"


def ignores(text: str, today: date) -> list[str]:
    """The ids still in force; SystemExit naming any whose date passed."""
    kept: list[str] = []
    expired: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        vuln, until, *_ = line.split()
        (kept if date.fromisoformat(until) >= today else expired).append(vuln)
    if expired:
        raise SystemExit(f"pip-audit ignores past their date: {', '.join(expired)}")
    return kept


def main() -> None:
    ids = ignores(FILE.read_text(encoding="utf-8"), date.today())
    sys.stdout.write(" ".join(f"--ignore-vuln {i}" for i in ids))


if __name__ == "__main__":
    main()
