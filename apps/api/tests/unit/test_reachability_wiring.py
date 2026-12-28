"""Reachability: every port the API receives as optional, in the deployed profile.

Two facts the repository owns, compared:

- the API's composition (`build_container`), built here with the deployed
  profile and every integration compose forwards to the `api`
  service named (placeholder hosts and secrets; nothing is connected:
  engines and clients connect on first use, the served company is stubbed,
  Qdrant's version check is off);
- the object graph that composition returns: every public attribute of a
  `dw_*` object reachable from the container that is `None` and is not
  annotated as a plain value (`str | None`, `int | None`, ...).

A `None` there is a port the deployed process runs without: a feature that
works in a test that hands in a fake and answers "not connected" where it is deployed
(failure-modes.md #1). A second test holds the first one honest: every
setting it names is an environment variable the deployed compose
(`COMPOSE_FILES`, what a hosted production runs) forwards
to `api`, so this test cannot wire what the deployment cannot receive.

What it cannot see: whether a deployment's `.env` fills those variables (it is
not in git), a port held in a closure or a private attribute (`_x`), and
whether the adapter behind a port that IS wired answers. The worker's lanes
are `apps/worker/tests/unit/test_reachability_lanes.py`.
"""

from __future__ import annotations

import inspect
import re
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
import qdrant_client
from pydantic import AliasChoices
from qdrant_client import AsyncQdrantClient
from reachability import assert_reachable, forwarded

from dw_api.bootstrap import wiring
from dw_api.settings import ApiSettings
from dw_platform.application.served_workspace import ServedWorkspace

pytestmark = pytest.mark.unit

TENANT, WORKSPACE = uuid.UUID(int=0xA00), uuid.UUID(int=0xA01)
_DB = "postgresql+asyncpg://dw_app:placeholder@postgres:5432/dw"

# Compose's `api` environment, its placeholders filled.
DEPLOYED: dict[str, object] = {
    "profile": "production",
    "database_url": _DB,
    "provisioner_database_url": _DB.replace("dw_app", "dw_provisioner"),
    "redis_url": "redis://valkey:6379/0",
    "auth_mode": "oidc",
    "oidc_issuer_url": "https://dw-auth.example/realms/dw",
    "oidc_jwks_url": "http://keycloak:8080/realms/dw/protocol/openid-connect/certs",
    "accounts_admin_url": "http://keycloak:8080",
    "accounts_client_secret": "k" * 40,
    "public_web_url": "https://dw.example",
    "model_provider": "onprem",
    "model_profile": "onprem",
    "onprem_model_base_url": "http://dw-host:8080/v1",
    "decision_base_url": "http://dw-host:10101/v1",
    "onprem_embedding_base_url": "http://model:11434/v1",
    "embedding_provider": "openai_compatible",
    "rerank_provider": "cohere_compatible",
    "rerank_base_url": "http://rerank:8080",
    "qdrant_url": "http://qdrant:6333",
    "qdrant_collection": "dw_knowledge_bge_m3",
    "s3_endpoint_url": "http://s3:8333",
    "s3_access_key": "placeholder",
    "s3_secret_key": "placeholder",
    "otel_endpoint": "http://tempo:4318/v1/traces",
    "outbound_allowed_hosts": [
        "dw-host",
        "model",
        "rerank",
        "qdrant",
        "keycloak",
        "s3",
        "dw-auth.example",
    ],
}
# The compose spells these from secrets or literals this test cannot
# reproduce (a URL with the password interpolated, a CORS list from .env).
_NOT_FROM_COMPOSE = {"cors_origins", "s3_access_key", "s3_secret_key"}

_SCALARS = re.compile(
    r"^(None|str|int|float|bool|bytes|Decimal|date|datetime|timedelta|UUID|uuid\.UUID"
    r"|Path|SecretStr|Literal\[.*\]|tuple\[.*\]|list\[.*\]|dict\[.*\]|frozenset\[.*\]"
    r"|Optional\[(str|int|float|bool)\])$"
)


class _OfflineQdrant(AsyncQdrantClient):
    def __init__(self, **kwargs: Any) -> None:
        super().__init__(check_compatibility=False, **kwargs)


def _container(monkeypatch: pytest.MonkeyPatch) -> object:
    # `wiring` imports the client by name; `runtime` and `knowledge` import
    # it inside a function, from the package.
    monkeypatch.setattr(wiring, "AsyncQdrantClient", _OfflineQdrant)
    monkeypatch.setattr(qdrant_client, "AsyncQdrantClient", _OfflineQdrant)
    monkeypatch.setattr(wiring, "resolve_served", lambda _s: ServedWorkspace(TENANT, WORKSPACE))
    settings = ApiSettings(
        **DEPLOYED,  # type: ignore[arg-type]
        cors_origins=["https://dw.example"],
    )
    return wiring.build_container(settings)


def _annotation(owner: type, name: str) -> str | None:
    for cls in owner.__mro__:
        found = inspect.get_annotations(cls).get(name)
        if found is not None:
            return found if isinstance(found, str) else getattr(found, "__name__", str(found))
    return None


def _is_value(annotation: str | None) -> bool:
    """A plain value left unset, not a port: every alternative a scalar."""
    if annotation is None:
        return False
    return all(_SCALARS.match(part.strip()) for part in annotation.split("|"))


def _public(obj: object) -> Iterator[tuple[str, object]]:
    if hasattr(obj, "__dict__"):
        yield from ((k, v) for k, v in vars(obj).items() if not k.startswith("_"))
        return
    for cls in type(obj).__mro__:
        for slot in getattr(cls, "__slots__", ()):
            if not slot.startswith("_") and hasattr(obj, slot):
                yield slot, getattr(obj, slot)


def unwired(root: object, name: str) -> dict[str, str]:
    """Every `None` port reachable from ``root``, by attribute path."""
    seen: set[int] = set()
    found: dict[str, str] = {}

    def walk(obj: object, path: str) -> None:
        if id(obj) in seen:
            return
        seen.add(id(obj))
        for attr, value in _public(obj):
            if attr == "settings":
                continue
            where = f"{path}.{attr}"
            if value is None:
                if not _is_value(_annotation(type(obj), attr)):
                    found[where] = (
                        f"{type(obj).__qualname__}.{attr} is None in the API built "
                        "with the deployed profile and every forwarded integration named"
                    )
            elif type(value).__module__.startswith("dw_"):
                walk(value, where)

    walk(root, name)
    return found


def test_every_optional_port_is_wired_where_deployed(monkeypatch: pytest.MonkeyPatch) -> None:
    assert_reachable(
        "api_ports_wired",
        unwired(_container(monkeypatch), "api"),
        compares="the API container built with deployed settings with the ports it holds as None",
    )


def _env_names(field: str) -> set[str]:
    info = ApiSettings.model_fields[field]
    alias = info.validation_alias
    if isinstance(alias, AliasChoices):
        return {str(c) for c in alias.choices}
    if isinstance(alias, str):
        return {alias}
    return {f"DW_API_{field}".upper()}


def test_every_setting_the_deployed_build_names_is_forwarded_by_compose() -> None:
    names = forwarded("api")
    missing = {
        field: sorted(_env_names(field))
        for field in DEPLOYED
        if field not in _NOT_FROM_COMPOSE and not _env_names(field) & names
    }
    assert missing == {}, (
        "DEPLOYED names settings the deployed compose never forwards to `api`, so the "
        f"wiring test above would wire what the deployment cannot receive: {missing}"
    )
