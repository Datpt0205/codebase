"""One migration head. Two revisions written on the same parent leave alembic
two heads, and `alembic upgrade head` refuses the tree on the server: on
2026-12-07 MR !18's `0bf81b1811aa` and MR !19's `1e3642372797` both continued
`598c06fee07e` and were merged with CI off. Read from the scripts alone, no
database, so the unit run catches it before a deploy does."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[4]


def test_the_migrations_have_exactly_one_head() -> None:
    script = ScriptDirectory.from_config(Config(str(REPO / "db" / "alembic.ini")))
    heads = script.get_heads()
    assert len(heads) == 1, f"several heads, add a merge revision: {sorted(heads)}"
