"""`make seed-dev` right after `make infra-up`: Keycloak refuses connections,
then answers 503 while it starts. The script waits; any other refusal ends it."""

from __future__ import annotations

import importlib.util
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import httpx
import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def script(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    path = Path(__file__).resolve().parents[4] / "scripts" / "keycloak_dev_users.py"
    spec = importlib.util.spec_from_file_location("keycloak_dev_users", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("KEYCLOAK_ADMIN", "admin")
    monkeypatch.setenv("KEYCLOAK_ADMIN_PASSWORD", "local-only")
    monkeypatch.setattr(module.time, "sleep", lambda _seconds: None)
    return module


def _client(answer: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    return httpx.Client(base_url="http://keycloak", transport=httpx.MockTransport(answer))


def test_it_waits_for_a_keycloak_that_is_still_starting(script: ModuleType) -> None:
    asked: list[int] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(1)
        if len(asked) == 1:
            raise httpx.ConnectError("refused", request=request)
        if len(asked) == 2:
            return httpx.Response(503)
        return httpx.Response(200, json={"access_token": "t"})

    assert script._admin_token(_client(answer)) == "t"
    assert len(asked) == 3


def test_a_wrong_password_ends_it_at_once(script: ModuleType) -> None:
    asked: list[int] = []

    def answer(_request: httpx.Request) -> httpx.Response:
        asked.append(1)
        return httpx.Response(401)

    with pytest.raises(httpx.HTTPStatusError):
        script._admin_token(_client(answer))
    assert len(asked) == 1


def test_it_gives_up_when_the_wait_runs_out(script: ModuleType) -> None:
    with pytest.raises(httpx.HTTPStatusError):
        script._admin_token(_client(lambda _r: httpx.Response(503)), wait_seconds=0)
