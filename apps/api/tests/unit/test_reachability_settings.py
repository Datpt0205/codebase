"""Reachability: every setting a process declares against the code that reads it.

Two facts the repository owns, compared:

- the fields of `ApiSettings` and `WorkerSettings`, each one an environment
  variable an operator may set;
- the attribute reads in non-test Python source (`packages/python/*/src`,
  `apps/*/src`, `scripts`), parsed, not grepped: a name in a comment or a
  string reads nothing.

A field is read when some file other than its settings module reads an
attribute by its name, or when a method of the settings class that some other
file reads (a property, a builder method) reads it.
`validate_*` methods do not count: a value only checked for its shape is a
value nobody uses (failure-modes.md #1: `autonomy_level` was declared,
validated and read by nothing).

What it cannot see: an attribute read is matched by name alone, so a field
named like an attribute of something else (`port`, `profile`) passes on that
other read; and `getattr(self, f"...")` reads no name at all, which is why a
field read that way is allowlisted by pattern.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from pydantic import AliasChoices
from pydantic_settings import BaseSettings
from reachability import REPO_ROOT, assert_reachable, forwarded

from dw_api.settings import ApiSettings
from dw_worker.settings import WorkerSettings

pytestmark = pytest.mark.unit

_SETTINGS: tuple[tuple[type[BaseSettings], str], ...] = (
    (ApiSettings, "apps/api/src/dw_api/settings.py"),
    (WorkerSettings, "apps/worker/src/dw_worker/settings.py"),
)


def _sources() -> dict[str, ast.Module]:
    roots = [REPO_ROOT / "packages" / "python", REPO_ROOT / "apps", REPO_ROOT / "scripts"]
    trees = {}
    for root in roots:
        for path in root.rglob("*.py"):
            rel = path.relative_to(REPO_ROOT).as_posix()
            parts = set(Path(rel).parts)
            if parts & {"tests", "testing", ".venv", "node_modules"}:
                continue
            if root.name != "scripts" and "src" not in parts:
                continue
            trees[rel] = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
    return trees


def _attributes(tree: ast.AST) -> set[str]:
    return {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}


def _self_reads_by_method(tree: ast.Module, class_name: str) -> dict[str, set[str]]:
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return {
                item.name: {
                    a.attr
                    for a in ast.walk(item)
                    if isinstance(a, ast.Attribute)
                    and isinstance(a.value, ast.Name)
                    and a.value.id in ("self", "cls")
                }
                for item in node.body
                if isinstance(item, ast.FunctionDef)
            }
    raise AssertionError(f"no class {class_name}")


def _orphans() -> dict[str, str]:
    trees = _sources()
    orphans = {}
    for cls, module in _SETTINGS:
        outside: set[str] = set()
        for rel, tree in trees.items():
            if rel != module:
                outside |= _attributes(tree)
        methods = _self_reads_by_method(trees[module], cls.__name__)
        through = set().union(
            *(
                reads
                for name, reads in methods.items()
                if name in outside and not name.startswith("validate")
            )
        )
        for field in cls.model_fields:
            if field not in outside and field not in through:
                orphans[f"{cls.__name__}.{field}"] = (
                    f"declared in {module}; no source outside it reads `.{field}`, "
                    "and no method of the class that others call reads it"
                )
    return orphans


def _aliases(cls: type[BaseSettings]) -> set[str]:
    prefix = str(cls.model_config.get("env_prefix", ""))
    names = set()
    for field, info in cls.model_fields.items():
        alias = info.validation_alias
        if isinstance(alias, AliasChoices):
            names |= {str(c).upper() for c in alias.choices}
        elif isinstance(alias, str):
            names.add(alias.upper())
        else:
            names.add(f"{prefix}{field}".upper())
    return names


def _env_orphans() -> dict[str, str]:
    """Variables the production compose hands a process that neither its
    settings nor any `os.environ` read in source names."""
    literals = {
        node.value
        for tree in _sources().values()
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    orphans = {}
    for service, cls in (
        ("api", ApiSettings),
        ("worker", WorkerSettings),
    ):
        read = _aliases(cls)
        names = forwarded(service)
        for name in sorted(names):
            if name.upper() not in read and name not in literals:
                orphans[f"{service}:{name}"] = (
                    f"the production compose forwards {name} to `{service}`; "
                    f"{cls.__name__} has no field reading it and no source names it"
                )
    return orphans


def test_every_variable_compose_forwards_is_read() -> None:
    assert_reachable(
        "compose_env_read",
        _env_orphans(),
        compares="the environment the production compose forwards with the settings that read it",
    )


def test_every_setting_is_read() -> None:
    assert_reachable(
        "settings_read",
        _orphans(),
        compares="each settings class's fields with the attribute reads in non-test source",
    )
