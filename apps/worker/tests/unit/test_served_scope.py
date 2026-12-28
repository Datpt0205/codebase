"""The company this deployment serves: named DW_TENANT_ID / DW_WORKSPACE_ID, a
blank line unset, and compose handing it to both processes."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
import yaml

from dw_api.settings import ApiSettings
from dw_worker.settings import WorkerSettings

pytestmark = pytest.mark.unit

TENANT, WORKSPACE = str(uuid.uuid4()), str(uuid.uuid4())
NAMES = ("DW_TENANT_ID", "DW_WORKSPACE_ID")


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("settings", [ApiSettings, WorkerSettings])
def test_both_processes_serve_the_named_tenant(
    monkeypatch: pytest.MonkeyPatch, settings: type
) -> None:
    monkeypatch.setenv("DW_TENANT_ID", TENANT)
    monkeypatch.setenv("DW_WORKSPACE_ID", WORKSPACE)
    monkeypatch.setenv("DW_API_PROFILE", "uat")
    assert settings().served_scope() == (uuid.UUID(TENANT), uuid.UUID(WORKSPACE))


@pytest.mark.parametrize("settings", [ApiSettings, WorkerSettings])
def test_a_blank_line_names_no_tenant(monkeypatch: pytest.MonkeyPatch, settings: type) -> None:
    monkeypatch.setenv("DW_TENANT_ID", "")
    monkeypatch.setenv("DW_WORKSPACE_ID", "")
    monkeypatch.setenv("DW_API_PROFILE", "uat")
    assert settings().served_scope() is None


def test_compose_hands_the_served_tenant_to_the_api_and_the_worker() -> None:
    compose = Path(__file__).resolve().parents[4] / "infra" / "compose" / "docker-compose.yml"
    services = yaml.safe_load(compose.read_text(encoding="utf-8"))["services"]
    for name in ("api", "worker"):
        env = services[name]["environment"]
        assert "DW_TENANT_ID" in env and "DW_WORKSPACE_ID" in env, name
