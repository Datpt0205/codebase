"""A response names the model steps it sent to the model while answering,
`ok` or the error each fell back on, and the browser may read that header
."""

import httpx
import pytest
from fastapi import FastAPI

from dw_agent_runtime.model.notices import OK, record
from dw_api.bootstrap import ApiContainer
from dw_api.health import HealthService
from dw_api.middleware.model_notices import MODEL_NOTICE_HEADER, ModelNoticeMiddleware
from dw_api.settings import ApiSettings
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.entitlement import DEFAULT_PLANS, PlanEntitlementService

pytestmark = pytest.mark.unit

# Named, not read from the settings: `make` exports the local `.env` (as
# `test_cors.py` says).
WEB_ORIGIN = "http://localhost:3000"


def _app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(ModelNoticeMiddleware)

    @app.get("/fell-back")
    async def fell_back() -> dict[str, str]:
        record("fsodw2nvl_request_reading", "InfrastructureError")
        record("fsodw2nvl_request_reading", "InfrastructureError")
        record("fsodw2nvl_draft_revision", "CircuitOpenError")
        return {}

    @app.get("/fell-back-sync")
    def fell_back_sync() -> dict[str, str]:
        # A sync route runs in a worker thread: the context still reaches it.
        record("fsodw2nvl_quote_reading", "BudgetExceededError")
        return {}

    @app.get("/answered")
    async def answered() -> dict[str, str]:
        record("fsodw2nvl_quote_reading", OK)
        record("fsodw2nvl_draft_revision", "InfrastructureError")
        return {}

    @app.get("/ran")
    async def ran() -> dict[str, str]:
        return {}

    @app.get("/not-ascii")
    async def not_ascii() -> dict[str, str]:
        record("MỚI-03", "InfrastructureError")
        return {}

    return app


async def _get(app: FastAPI, path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path, headers={"Origin": WEB_ORIGIN})


async def test_a_fallback_is_named_once_per_step_and_reason() -> None:
    response = await _get(_app(), "/fell-back")
    assert response.headers[MODEL_NOTICE_HEADER] == (
        "fsodw2nvl_request_reading=InfrastructureError, fsodw2nvl_draft_revision=CircuitOpenError"
    )


async def test_a_sync_route_is_collected_too() -> None:
    response = await _get(_app(), "/fell-back-sync")
    assert response.headers[MODEL_NOTICE_HEADER] == "fsodw2nvl_quote_reading=BudgetExceededError"


async def test_an_answer_is_named_beside_a_fallback() -> None:
    response = await _get(_app(), "/answered")
    assert response.headers[MODEL_NOTICE_HEADER] == (
        "fsodw2nvl_quote_reading=ok, fsodw2nvl_draft_revision=InfrastructureError"
    )


async def test_no_model_call_no_header() -> None:
    assert MODEL_NOTICE_HEADER not in (await _get(_app(), "/ran")).headers


async def test_a_value_a_header_cannot_carry_is_left_out() -> None:
    assert MODEL_NOTICE_HEADER not in (await _get(_app(), "/not-ascii")).headers


def test_recording_outside_a_request_is_nothing() -> None:
    record("fsodw2nvl_request_reading", "InfrastructureError")  # no collection open: no error


async def test_the_browser_may_read_the_header() -> None:
    from dw_api.main import create_app

    app = create_app(
        ApiContainer(
            settings=ApiSettings(profile="test", public_web_url=WEB_ORIGIN),
            engine=None,
            health_service=HealthService(probes={}),
            token_verifier=None,
            access_context_factory=None,
            identity_bootstrap=None,
            uow_factory=None,
            authorization=ScopeAuthorizationService(),
            entitlement=PlanEntitlementService(DEFAULT_PLANS),
        )
    )
    response = await _get(app, "/api/v1/health")
    exposed = response.headers["access-control-expose-headers"].lower()
    assert MODEL_NOTICE_HEADER.lower() in exposed
