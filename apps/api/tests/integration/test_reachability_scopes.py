"""Reachability: the scopes code asks for against the scopes roles hold.

Two facts the repository owns, compared:

- the catalogue the migrations leave (`platform.roles` and
  `platform.permission_sets`, read from a freshly migrated database with no
  seed: what a deployment starts with, and what an admin grants from);
- the scopes code declares: the members of every `*Scopes` StrEnum, every
  module constant whose name says `SCOPE`, every `required_scope=` and
  `.require(action=...)` literal, and every `scope:` / `scopes:` /
  `required_scope:` value under `configs/`.

A scope code asks for that no role or set holds is a feature nobody can be
given (failure-modes.md #1); a scope a role holds that no source names is a
permission that guards nothing, which reads like a safeguard in review.

Integration, because the catalogue's truth is the migrated database, not the
migrations' text (failure-modes.md #0: a check over source cannot see what an
`UPDATE ... SET scopes = scopes || ...` leaves).

What it cannot see: a scope built at run time from pieces (`f"sales.{x}"`),
whether the code that names a held scope actually checks it (a name in a
constant is necessary, not sufficient), and which person holds which role.
"""

from __future__ import annotations

import ast
import asyncio
import os
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa
import yaml
from pg_test_db import database_urls, recreate_database, run_alembic
from reachability import REPO_ROOT, assert_reachable
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

pytestmark = pytest.mark.integration

TEST_DB = os.environ.get("DW_TEST_REACHABILITY_DB", "dw_test_reachability")
# A context's prefix may hold a digit (`buying2`): a shape without one
# never saw such a context's scopes at all (failure-modes.md #0, found 2026-12-11).
_SCOPE_SHAPE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$")


@pytest.fixture(scope="module")
def held() -> set[str]:
    urls = database_urls(TEST_DB)
    try:
        asyncio.run(recreate_database(urls.admin, TEST_DB))
    except (OSError, OperationalError, InterfaceError) as exc:
        pytest.fail(f"Postgres unreachable at {urls.admin!r}: run `make infra-up`. Error: {exc}")
    result = run_alembic(["upgrade", "head"], urls.migrator)
    if result.returncode != 0:
        pytest.fail(f"alembic upgrade head failed:\n{result.stdout}\n{result.stderr}")

    async def read() -> set[str]:
        engine = create_async_engine(urls.migrator, poolclass=NullPool)
        try:
            async with engine.connect() as conn:
                rows = await conn.execute(
                    sa.text(
                        "SELECT jsonb_array_elements_text(scopes) FROM platform.roles"
                        " UNION SELECT jsonb_array_elements_text(scopes)"
                        " FROM platform.permission_sets"
                    )
                )
                return {r[0] for r in rows}
        finally:
            await engine.dispose()

    return asyncio.run(read())


def _python() -> Iterator[ast.Module]:
    for path in (REPO_ROOT / "packages" / "python").rglob("*.py"):
        parts = set(path.relative_to(REPO_ROOT).parts)
        if "src" in parts and not parts & {"tests", "testing", "evals"}:
            yield ast.parse(path.read_text(encoding="utf-8"))
    for path in (REPO_ROOT / "apps").rglob("*.py"):
        parts = set(path.relative_to(REPO_ROOT).parts)
        if "src" in parts and "tests" not in parts:
            yield ast.parse(path.read_text(encoding="utf-8"))


def _literals(trees: list[ast.Module]) -> set[str]:
    return {
        n.value
        for tree in trees
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    }


def _names_a_scope(name: str) -> bool:
    """`GLOBAL_PUBLISH_SCOPE`, not `SUPPORT_SCOPE_SET_KEY` (a set's key)."""
    return "SCOPE" in name and not name.endswith("_KEY")


def _str(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _declared_in_code(trees: list[ast.Module]) -> dict[str, str]:
    declared: dict[str, str] = {}
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name.endswith("Scopes"):
                for item in node.body:
                    if isinstance(item, ast.Assign) and (value := _str(item.value)):
                        declared[value] = f"member of {node.name}"
            elif isinstance(node, ast.Assign) and (value := _str(node.value)):
                for target in node.targets:
                    if isinstance(target, ast.Name) and _names_a_scope(target.id):
                        declared[value] = f"constant {target.id}"
            elif isinstance(node, ast.AnnAssign) and (value := _str(node.value)):
                if isinstance(node.target, ast.Name) and _names_a_scope(node.target.id):
                    declared[value] = f"constant {node.target.id}"
            elif isinstance(node, ast.Call):
                for kw in node.keywords:
                    value = _str(kw.value)
                    if value and kw.arg == "required_scope":
                        declared[value] = "a required_scope= literal"
                    check = node.func.attr if isinstance(node.func, ast.Attribute) else None
                    if value and kw.arg == "action" and check in ("require", "is_allowed"):
                        declared[value] = f"a .{check}(action=...) literal"
    return {s: why for s, why in declared.items() if _SCOPE_SHAPE.match(s)}


def _config_values(node: object, key: str | None = None) -> Iterator[tuple[str, str]]:
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _config_values(v, str(k))
    elif isinstance(node, list):
        for v in node:
            yield from _config_values(v, key)
    elif isinstance(node, str) and key in ("scope", "scopes", "required_scope"):
        yield key, node


def _declared_in_configs() -> dict[str, str]:
    declared = {}
    for path in sorted((REPO_ROOT / "configs").rglob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue
        for key, value in _config_values(data):
            if _SCOPE_SHAPE.match(value):
                declared[value] = f"`{key}:` in {Path(path).relative_to(REPO_ROOT).as_posix()}"
    return declared


def test_every_scope_code_asks_for_is_held(held: set[str]) -> None:
    declared = {**_declared_in_configs(), **_declared_in_code(list(_python()))}
    orphans = {
        scope: f"declared as {why}; no role or permission set the migrations leave holds it"
        for scope, why in declared.items()
        if scope not in held
    }
    assert_reachable(
        "scopes_held",
        orphans,
        compares="the scopes code and configs ask for with platform.roles and permission_sets",
    )


def test_every_held_scope_is_named_by_code(held: set[str]) -> None:
    named = _literals(list(_python())) | set(_declared_in_configs())
    orphans = {
        scope: "held by a role or permission set; no source or config names it"
        for scope in held
        if scope not in named
    }
    assert_reachable(
        "scopes_checked",
        orphans,
        compares="platform.roles and permission_sets with the scope names in source and configs",
    )
