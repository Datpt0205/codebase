"""Reachability: every lane the worker can host runs in the deployed profile.

Two facts the repository owns, compared: the lanes `dw_worker.main` can
register, read from its source, and the lanes `build_registry` registers when
built with the deployed profile and the integrations compose forwards to
`worker` (placeholder hosts and secrets; nothing connects while a registry is
built). A lane is skipped when its infrastructure is absent, so one can be
written, tested with a fake, and never run because the condition it waits on is
one the deployment never meets (failure-modes.md #1).

What it cannot see: whether a deployment's `.env` fills those variables, and
what a registered lane does when its tick runs.
"""

from __future__ import annotations

import ast
import uuid
from pathlib import Path
from typing import Any

import pytest
import qdrant_client
from pydantic import AliasChoices
from reachability import REPO_ROOT, forwarded

from dw_platform.adapters.web_push import new_vapid_private_key
from dw_platform.application.served_workspace import ServedWorkspace
from dw_worker import main
from dw_worker.main import build_registry
from dw_worker.settings import WorkerSettings

pytestmark = pytest.mark.unit

TENANT, WORKSPACE = uuid.UUID(int=0xA00), uuid.UUID(int=0xA01)
_MAIN = REPO_ROOT / "apps" / "worker" / "src" / "dw_worker" / "main.py"
# Registered only when a context names a folder scope at the seam in `main.py`.
NEEDS_A_CONTEXT = {main.MAIL_FOLDER_WATCH_LANE}

DEPLOYED: dict[str, object] = {
    "profile": "production",
    "database_url": "postgresql+asyncpg://dw_app:placeholder@postgres:5432/dw",
    "redis_url": "redis://valkey:6379/0",
    "qdrant_url": "http://qdrant:6333",
    "s3_endpoint_url": "http://s3:8333",
    "s3_access_key": "placeholder",
    "s3_secret_key": "placeholder",
    "embedding_provider": "openai_compatible",
    "model_profile": "onprem",
    "model_provider": "onprem",
    "onprem_model_base_url": "http://dw-host:8080/v1",
    "onprem_embedding_base_url": "http://dw-host:11434/v1",
    "malware_scan": "clamd",
    "outbound_allowed_hosts": ["dw-host", "qdrant", "s3"],
    "web_push_enabled": True,
    "web_push_vapid_private_key": new_vapid_private_key(),
    "web_push_subject": "mailto:it@site.example",
    "mail_drop_dir": str(Path(__file__).parent),
    "outbox_dir": str(Path(__file__).parent),
}


def _written() -> set[str]:
    """Each `registry.register(<name>, ...)` in `dw_worker.main`, its name
    evaluated in the module's namespace (a literal or a `*_LANE` constant)."""
    names = set()
    for node in ast.walk(ast.parse(_MAIN.read_text(encoding="utf-8"))):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "register"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "registry"
        ):
            expression = ast.Expression(node.args[0])
            names.add(str(eval(compile(expression, str(_MAIN), "eval"), vars(main))))
    return names


class _OfflineQdrant(qdrant_client.AsyncQdrantClient):
    def __init__(self, **kwargs: Any) -> None:
        super().__init__(check_compatibility=False, **kwargs)


def test_every_lane_runs_where_deployed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(qdrant_client, "AsyncQdrantClient", _OfflineQdrant)
    settings = WorkerSettings(**DEPLOYED)  # type: ignore[arg-type]
    registered = set(build_registry(settings.serving(ServedWorkspace(TENANT, WORKSPACE))).all())
    assert _written() - registered - NEEDS_A_CONTEXT == set()


def test_the_lane_list_is_read_from_the_source() -> None:
    """`_written` can fail: it finds the outbox lane, which every database
    has, and a lane registered under a constant (`OUTBOX_ALARMS_LANE`)."""
    assert {"outbox", main.OUTBOX_ALARMS_LANE} <= _written()


def _env_names(field: str) -> set[str]:
    alias = WorkerSettings.model_fields[field].validation_alias
    if isinstance(alias, AliasChoices):
        return {str(c) for c in alias.choices}
    if isinstance(alias, str):
        return {alias}
    return {f"DW_WORKER_{field}".upper()}


def test_every_setting_the_deployed_build_names_is_forwarded_by_compose() -> None:
    names = forwarded("worker")
    missing = {f: sorted(_env_names(f)) for f in DEPLOYED if not _env_names(f) & names}
    assert missing == {}
