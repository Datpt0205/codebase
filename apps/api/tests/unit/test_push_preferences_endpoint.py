"""The push choices routes over the real service with a
fake store: no scope beyond membership, the caller's own choices only, a
kind no context declares not found, a required kind refused off, and quiet
hours that are not a time span or a zone refused before they are stored.

Whose rows a statement may touch is the database's decision, covered by
`dw_platform`'s `test_notification_preferences.py`.
"""

import uuid
from typing import Any

import httpx
import pytest
from asgi_lifespan import LifespanManager

from dw_api.bootstrap import ApiContainer
from dw_api.health import CheckState, HealthService
from dw_api.main import create_app
from dw_api.settings import ApiSettings
from dw_kernel.ports import SystemClock
from dw_platform.adapters.identity.dev_token import DevTokenVerifier
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.entitlement import DEFAULT_PLANS, PlanEntitlementService
from dw_platform.application.identity import DbAccessContextFactory, MembershipAccess
from dw_platform.application.notification_preferences import NotificationPreferences
from dw_platform.domain.notification_preferences import (
    NotificationKind,
    NotificationKinds,
    PushChoices,
    QuietHours,
)

pytestmark = pytest.mark.unit

SECRET = "unit-test-secret-0123456789abcdef"
TENANT = uuid.uuid4()
WORKSPACE = uuid.uuid4()
PRINCIPAL = uuid.uuid4()
KINDS = NotificationKinds(
    (
        NotificationKind("sales.case.assigned"),
        NotificationKind("purchasing.approval.asked", "approval"),
    )
)


class FakeMembershipLookup:
    async def find_access(
        self, subject: str, issuer: str, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> MembershipAccess | None:
        if tenant_id != TENANT or workspace_id != WORKSPACE:
            return None
        return MembershipAccess(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            principal_id=PRINCIPAL,
            roles=frozenset({"member"}),
            scopes=frozenset(),
            groups=frozenset(),
            clearance="internal",
            plan_id="professional",
            feature_flags=frozenset(),
        )


class FakeStore:
    def __init__(self) -> None:
        self.off: set[str] = set()
        self.quiet: QuietHours | None = None
        self.writers: list[tuple[uuid.UUID, uuid.UUID, uuid.UUID]] = []

    async def choices(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> PushChoices:
        return PushChoices(off=frozenset(self.off), quiet=self.quiet)

    async def received_kinds(self, context: AccessContext) -> frozenset[str]:
        return frozenset({"sales.case.assigned", "purchasing.approval.asked"})

    async def set_push(self, context: AccessContext, kind: str, push: bool) -> None:
        self._wrote(context)
        (self.off.discard if push else self.off.add)(kind)

    async def set_quiet(self, context: AccessContext, quiet: QuietHours | None) -> None:
        self._wrote(context)
        self.quiet = quiet

    def _wrote(self, context: AccessContext) -> None:
        self.writers.append((context.tenant_id, context.workspace_id, context.principal_id))


def make_container(store: FakeStore) -> ApiContainer:
    async def ok_probe() -> CheckState:
        return "ok"

    return ApiContainer(
        settings=ApiSettings(profile="test", dev_secret=SECRET),
        engine=None,
        health_service=HealthService(probes={"database": ok_probe}),
        token_verifier=DevTokenVerifier(SECRET),
        access_context_factory=DbAccessContextFactory(FakeMembershipLookup()),
        identity_bootstrap=None,
        uow_factory=None,
        authorization=ScopeAuthorizationService(),
        entitlement=PlanEntitlementService(DEFAULT_PLANS),
        notification_preferences=NotificationPreferences(
            kinds=KINDS, store=store, clock=SystemClock()
        ),
    )


async def _call(
    store: FakeStore, method: str, path: str, body: Any = None, tenant: uuid.UUID = TENANT
) -> httpx.Response:
    token = DevTokenVerifier(SECRET).issue("dev|member", email="member@example.com")
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Tenant-Id": str(tenant),
        "X-Workspace-Id": str(WORKSPACE),
    }
    app = create_app(make_container(store))
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, f"/api/v1/push{path}", headers=headers, json=body)


async def test_a_member_reads_their_choices_with_no_scope_at_all() -> None:
    store = FakeStore()
    store.off.add("sales.case.assigned")

    response = await _call(store, "GET", "/preferences")

    assert response.status_code == 200
    assert response.json() == {
        "kinds": [
            {"code": "purchasing.approval.asked", "push": True, "required": "approval"},
            {"code": "sales.case.assigned", "push": False, "required": None},
        ],
        "quiet": None,
    }


async def test_a_kind_is_turned_off_and_on_for_the_caller_only() -> None:
    store = FakeStore()

    off = await _call(store, "PUT", "/preferences/kinds/sales.case.assigned", {"push": False})
    assert off.status_code == 204 and store.off == {"sales.case.assigned"}
    on = await _call(store, "PUT", "/preferences/kinds/sales.case.assigned", {"push": True})
    assert on.status_code == 204 and store.off == set()
    assert store.writers == [(TENANT, WORKSPACE, PRINCIPAL)] * 2


async def test_a_required_kind_is_refused_off_and_an_unknown_one_not_found() -> None:
    store = FakeStore()

    required = await _call(
        store, "PUT", "/preferences/kinds/purchasing.approval.asked", {"push": False}
    )
    unknown = await _call(store, "PUT", "/preferences/kinds/made.up", {"push": False})

    assert required.status_code == 409
    assert unknown.status_code == 404
    assert store.writers == []


async def test_quiet_hours_are_set_refused_when_misshapen_and_removed() -> None:
    store = FakeStore()
    night = {"starts": "22:00", "ends": "07:00", "time_zone": "Asia/Ho_Chi_Minh"}

    assert (await _call(store, "PUT", "/quiet-hours", night)).status_code == 204
    assert store.quiet == QuietHours.model_validate(night)
    for bad in (
        {**night, "ends": "22:00"},
        {**night, "time_zone": "Mars/Olympus"},
        {**night, "starts": "25:00"},
    ):
        assert (await _call(store, "PUT", "/quiet-hours", bad)).status_code == 422, bad
    assert (await _call(store, "DELETE", "/quiet-hours")).status_code == 204
    assert store.quiet is None


async def test_someone_outside_the_workspace_is_refused() -> None:
    store = FakeStore()

    response = await _call(store, "GET", "/preferences", tenant=uuid.uuid4())

    assert response.status_code in (401, 403)
    assert store.writers == []
