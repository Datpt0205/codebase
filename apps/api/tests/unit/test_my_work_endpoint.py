"""`GET /v1/my-work` over HTTP, over the real composer, a
context's source and the platform's approvals source, each on a fake store:
each source's rows merged, a source the caller holds nothing for contributes
nothing, one that fails is named while the rest still show, and no amount of
the approval's payload reaches the JSON.

Another tenant's rows are the database's to refuse: `dw_platform`'s
`test_my_work_db.py` covers the approvals source against PostgreSQL.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import TracebackType
from typing import Any

import httpx
import pytest
from asgi_lifespan import LifespanManager

from dw_api.bootstrap import ApiContainer
from dw_api.health import CheckState, HealthService
from dw_api.main import create_app
from dw_api.settings import ApiSettings
from dw_kernel.ids import TenantId, UserId, WorkspaceId
from dw_kernel.pagination import Page, PageRequest
from dw_platform.adapters.identity.dev_token import DevTokenVerifier
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ApprovalAudience, ScopeAuthorizationService
from dw_platform.application.entitlement import DEFAULT_PLANS, PlanEntitlementService
from dw_platform.application.identity import DbAccessContextFactory, MembershipAccess
from dw_platform.application.my_work import (
    APPROVALS,
    NOTHING,
    MyWork,
    PendingApprovalsWork,
    WorkItem,
    WorkItems,
)
from dw_platform.domain.approval import ApprovalRequest

pytestmark = pytest.mark.unit

SECRET = "unit-test-secret-0123456789abcdef"
TENANT, WORKSPACE = uuid.UUID(int=0xA1), uuid.UUID(int=0xA2)
BUYER = uuid.UUID(int=0x0C)
OTHER = uuid.UUID(int=0x0B)
AMOUNT = 987654321


class _Lookup:
    def __init__(self, scopes: frozenset[str]) -> None:
        self.scopes = scopes

    async def find_access(
        self, subject: str, issuer: str, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> MembershipAccess | None:
        if (tenant_id, workspace_id) != (TENANT, WORKSPACE):
            return None
        return MembershipAccess(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            principal_id=BUYER,
            roles=frozenset({"member"}),
            scopes=self.scopes,
            groups=frozenset(),
            clearance="internal",
            plan_id="professional",
            feature_flags=frozenset(),
        )


class _Approvals:
    async def list_pending(
        self, request: PageRequest, *, workspace_id: uuid.UUID, audience: ApprovalAudience
    ) -> Page[ApprovalRequest]:
        return Page(
            items=(
                ApprovalRequest(
                    id=uuid.UUID(int=0xAA),
                    tenant_id=TenantId(TENANT),
                    workspace_id=WorkspaceId(WORKSPACE),
                    approval_type="sales.rules",
                    requested_by=UserId(OTHER),
                    reason=f"Hạn mức mới {AMOUNT} VND",
                    payload={"makers": [str(OTHER)], "limit": AMOUNT},
                    created_at=datetime(2026, 11, 27, tzinfo=UTC),
                ),
            ),
            next_cursor=None,
        )


class _Uow:
    approvals = _Approvals()

    async def __aenter__(self) -> _Uow:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None


class _Broken:
    async def items(self, context: AccessContext) -> WorkItems:
        raise RuntimeError("down")


class _Cases:
    """A context's source: one case waiting on a caller who may read it,
    nothing for anyone else, as each context's own source answers."""

    async def items(self, context: AccessContext) -> WorkItems:
        if "sales.case.read" not in context.scopes:
            return NOTHING
        return WorkItems(
            items=(
                WorkItem(
                    kind="order",
                    id="o-1",
                    action="cross_check",
                    subject="PO 4500123",
                    due=None,
                    late=False,
                    since=datetime(2026, 11, 2, tzinfo=UTC),
                    link="/sales?item=order:o-1",
                ),
            )
        )


def _container(scopes: frozenset[str], *, broken: bool = False) -> ApiContainer:
    async def ok_probe() -> CheckState:
        return "ok"

    def uow(context: AccessContext) -> Any:
        return _Uow()

    authorization = ScopeAuthorizationService()
    sources: dict[str, Any] = {
        APPROVALS: PendingApprovalsWork(uow, authorization),
        "sales": _Cases(),
    }
    if broken:
        sources["other"] = _Broken()
    return ApiContainer(
        settings=ApiSettings(profile="test", dev_secret=SECRET),
        engine=None,
        health_service=HealthService(probes={"database": ok_probe}),
        token_verifier=DevTokenVerifier(SECRET),
        access_context_factory=DbAccessContextFactory(_Lookup(scopes)),
        identity_bootstrap=None,
        uow_factory=None,
        authorization=authorization,
        entitlement=PlanEntitlementService(DEFAULT_PLANS),
        my_work=MyWork(sources),
    )


async def _get(container: ApiContainer) -> httpx.Response:
    token = DevTokenVerifier(SECRET).issue("dev|buyer", email="buyer@example.com")
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Tenant-Id": str(TENANT),
        "X-Workspace-Id": str(WORKSPACE),
    }
    app = create_app(container)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/api/v1/my-work", headers=headers)


DECIDER = frozenset({"sales.case.read", "approvals.read", "approvals.decide"})


async def test_every_source_merged_with_no_amount_in_the_json() -> None:
    response = await _get(_container(DECIDER))

    assert response.status_code == 200
    body = response.json()
    assert [(i["source"], i["action"], i["link"]) for i in body["items"]] == [
        ("sales", "cross_check", "/sales?item=order:o-1"),
        (APPROVALS, "decide", f"/approvals/{uuid.UUID(int=0xAA)}"),
    ]
    assert body["unanswered"] == [] and body["more"] == []
    assert str(AMOUNT) not in response.text


async def test_a_context_the_caller_reads_nothing_in_contributes_nothing() -> None:
    body = (await _get(_container(frozenset({"approvals.read", "approvals.decide"})))).json()

    assert {i["source"] for i in body["items"]} == {APPROVALS}


async def test_a_failing_source_is_named_and_the_rest_still_show() -> None:
    body = (await _get(_container(DECIDER, broken=True))).json()

    assert body["unanswered"] == ["other"]
    assert {i["source"] for i in body["items"]} == {"sales", APPROVALS}


async def test_another_workspace_is_refused_before_any_source_is_asked() -> None:
    container = _container(DECIDER)
    token = DevTokenVerifier(SECRET).issue("dev|buyer", email="buyer@example.com")
    app = create_app(container)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get(
                "/api/v1/my-work",
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-Tenant-Id": str(uuid.UUID(int=0xB1)),
                    "X-Workspace-Id": str(uuid.UUID(int=0xB2)),
                },
            )

    assert response.status_code in (403, 404)
