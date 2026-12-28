"""The mail signature routes over the real service with a
fake store: no scope beyond membership, the caller's own signature only,
blank removes it, too long or with a control character refused before it is
stored, and someone outside the workspace refused.

Whose row a statement may touch is the database's decision, covered by
`dw_platform`'s `test_mail_signatures.py`.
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
from dw_platform.adapters.identity.dev_token import DevTokenVerifier
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.entitlement import DEFAULT_PLANS, PlanEntitlementService
from dw_platform.application.identity import DbAccessContextFactory, MembershipAccess
from dw_platform.application.mail_signatures import MailSignatures
from dw_platform.domain.mail_signature import SEPARATOR, SIGNATURE_MAX

pytestmark = pytest.mark.unit

SECRET = "unit-test-secret-0123456789abcdef"
TENANT = uuid.uuid4()
WORKSPACE = uuid.uuid4()
PRINCIPAL = uuid.uuid4()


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
        self.held: dict[tuple[uuid.UUID, uuid.UUID, uuid.UUID], str] = {}
        self.writers: list[tuple[uuid.UUID, uuid.UUID, uuid.UUID]] = []

    async def signature(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> str | None:
        return self.held.get((tenant_id, workspace_id, user_id))

    async def set(self, context: AccessContext, signature: str | None) -> None:
        key = (context.tenant_id, context.workspace_id, context.principal_id)
        self.writers.append(key)
        if signature is None:
            self.held.pop(key, None)
        else:
            self.held[key] = signature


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
        mail_signatures=MailSignatures(store),
    )


async def _call(
    store: FakeStore, method: str, body: Any = None, tenant: uuid.UUID = TENANT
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
            return await client.request(
                method, "/api/v1/me/mail-signature", headers=headers, json=body
            )


async def test_a_member_with_no_scope_sets_and_reads_their_own() -> None:
    store = FakeStore()

    saved = await _call(store, "PUT", {"signature": "Lan\r\n<b>Phòng KD</b>\n"})
    read = await _call(store, "GET")

    want = {
        "signature": "Lan\n<b>Phòng KD</b>",
        "appended": f"{SEPARATOR}Lan\n<b>Phòng KD</b>",
        "max_length": SIGNATURE_MAX,
    }
    assert saved.status_code == 200 and saved.json() == want
    assert read.status_code == 200 and read.json() == want
    assert store.writers == [(TENANT, WORKSPACE, PRINCIPAL)]


async def test_none_set_reads_as_nothing_appended() -> None:
    response = await _call(FakeStore(), "GET")

    assert response.json() == {"signature": None, "appended": "", "max_length": SIGNATURE_MAX}


async def test_blank_removes_it() -> None:
    store = FakeStore()
    await _call(store, "PUT", {"signature": "Lan"})

    removed = await _call(store, "PUT", {"signature": "  \n "})

    assert removed.status_code == 200
    assert removed.json() == {"signature": None, "appended": "", "max_length": SIGNATURE_MAX}
    assert store.held == {}


@pytest.mark.parametrize(
    "body",
    [
        {"signature": "x" * (SIGNATURE_MAX + 1)},
        {"signature": "Lan\u0000"},
        {"signature": "Lan", "user_id": str(uuid.uuid4())},
        {},
    ],
)
async def test_a_misshapen_signature_is_refused_and_nothing_stored(body: Any) -> None:
    store = FakeStore()

    response = await _call(store, "PUT", body)

    assert response.status_code == 422, body
    assert store.writers == []


async def test_someone_outside_the_workspace_is_refused() -> None:
    store = FakeStore()

    response = await _call(store, "PUT", {"signature": "Lan"}, tenant=uuid.uuid4())

    assert response.status_code in (401, 403)
    assert store.writers == []
