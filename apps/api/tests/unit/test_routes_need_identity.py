"""Every route asks who is calling, except the ones named here.

Asked of the running app rather than of the source: a route is called without a
token and has to be refused before its body is read. A context's router lands
in this list by being mounted, so a new one cannot forget it. The container is
the real one: a hand-made one wires no context, and the walk would miss them.
"""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from dw_api.bootstrap import build_container
from dw_api.main import create_app
from dw_api.settings import ApiSettings

pytestmark = pytest.mark.unit

# What answers before anybody signs in, and why.
OPEN_TO_ANYONE = {
    ("get", "/api/v1/health"): "liveness probe",
    ("get", "/api/v1/ready"): "readiness probe",
    # Mounted outside the deployed profiles only (`main.py`).
    ("get", "/api/v1/dev/demo-users"): "names the local sign-in offers",
    ("post", "/api/v1/dev/session"): "the local sign-in itself",
}


def test_a_request_without_a_token_is_refused_on_every_route() -> None:
    settings = ApiSettings(
        profile="test",
        dev_secret="unit-test-dev-secret-0123456789abcdef",
        # Nobody listens there: a refused request never opens a connection.
        database_url="postgresql+asyncpg://nobody@127.0.0.1:1/none",
        # Without a store the wiring stops before the contexts.
        s3_endpoint_url="http://127.0.0.1:1",
        s3_access_key="unused",
        s3_secret_key="unused",
        rate_limit_per_minute=0,
    )
    container = build_container(settings)
    assert container.runtime is not None, "the wiring stopped before the contexts"
    client = TestClient(create_app(container), raise_server_exceptions=False)
    operations = [
        (method, path)
        for path, methods in client.get("/api/openapi.json").json()["paths"].items()
        for method in methods
    ]
    assert len(operations) > 20, "the walk found no routes, so it would prove nothing"
    assert set(operations) >= OPEN_TO_ANYONE.keys(), "an entry names no route"

    answered = {
        (method, path): response.status_code
        for method, path in operations
        if (method, path) not in OPEN_TO_ANYONE
        and (response := client.request(method, re.sub(r"{[^}]+}", "x", path))).status_code != 401
    }

    assert answered == {}
