"""The temporary grant routes, over the real service with a
fake repository.

The service's own `authz.require` is what refuses: each call goes straight to
the route with a caller who lacks the scope, no page in front of it. Only the
database is faked, and the fake refuses as the SQL repository does.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from asgi_lifespan import LifespanManager

from dw_api.bootstrap import ApiContainer
from dw_api.health import CheckState, HealthService
from dw_api.main import create_app
from dw_api.settings import ApiSettings
from dw_kernel.errors import NotFoundError
from dw_kernel.ports import SystemClock, Uuid4Generator
from dw_platform.adapters.identity.dev_token import DevTokenVerifier
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.entitlement import DEFAULT_PLANS, PlanEntitlementService
from dw_platform.application.identity import DbAccessContextFactory, MembershipAccess
from dw_platform.application.membership_grants import (
    MembershipGrantsService,
    NewGrant,
    PersonRef,
    StoredGrant,
)
from dw_platform.domain.audit import AuditEvent
from dw_platform.domain.membership_grant import GrantWindow

pytestmark = pytest.mark.unit

SECRET = "unit-test-secret-0123456789abcdef"
TENANT = uuid.uuid4()
WORKSPACE = uuid.uuid4()
PRINCIPAL = uuid.uuid4()
GRANTEE = uuid.uuid4()
AWAY = uuid.uuid4()
WRITE = frozenset({"platform.members.read", "platform.members.write"})
SETS = {
    "sales_quote_approver": frozenset({"sales.quote.approve"}),
    "admin_set": frozenset({"platform.members.write"}),
}


class FakeLookup:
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
            principal_id=PRINCIPAL,
            roles=frozenset({"org_admin"}),
            scopes=self.scopes,
            groups=frozenset(),
            clearance="internal",
            plan_id="professional",
            feature_flags=frozenset(),
        )


@dataclass
class FakeRepo:
    """In memory, refusing as `SqlMembershipGrantsRepository` does: an
    unknown grantee is not found, a revoke of no open grant is False."""

    members: frozenset[uuid.UUID] = frozenset({PRINCIPAL, GRANTEE, AWAY})
    grants: dict[uuid.UUID, StoredGrant] = field(default_factory=dict)
    audits: list[AuditEvent] = field(default_factory=list)

    async def list_grants(self, context: AccessContext) -> list[StoredGrant]:
        return list(self.grants.values())

    async def permission_set_scopes(self, key: str) -> frozenset[str] | None:
        return SETS.get(key)

    async def is_member(self, context: AccessContext, user_id: uuid.UUID) -> bool:
        return user_id in self.members

    async def grant(self, context: AccessContext, grant: NewGrant, audit: AuditEvent) -> None:
        if grant.user_id not in self.members:
            raise NotFoundError("Không tìm thấy thành viên này trong không gian làm việc.")
        self.grants[grant.id] = StoredGrant(
            id=grant.id,
            grantee=PersonRef(grant.user_id, "Bình"),
            permission_set_key=grant.permission_set_key,
            permission_set_name="Duyệt báo giá",
            window=grant.window,
            on_behalf_of=(
                None if grant.on_behalf_of is None else PersonRef(grant.on_behalf_of, "An")
            ),
            reason=grant.reason,
            granted_by=PersonRef(context.principal_id, "Quản trị"),
            created_at=datetime.now(UTC),
            revoked_at=None,
        )
        self.audits.append(audit)

    async def revoke(self, context: AccessContext, grant_id: uuid.UUID, audit: AuditEvent) -> bool:
        stored = self.grants.get(grant_id)
        if stored is None or stored.revoked_at is not None:
            return False
        self.grants[grant_id] = replace(stored, revoked_at=datetime.now(UTC))
        self.audits.append(audit)
        return True


def make_container(repo: FakeRepo, scopes: frozenset[str]) -> ApiContainer:
    async def ok_probe() -> CheckState:
        return "ok"

    authz = ScopeAuthorizationService()
    return ApiContainer(
        settings=ApiSettings(profile="test", dev_secret=SECRET),
        engine=None,
        health_service=HealthService(probes={"database": ok_probe}),
        token_verifier=DevTokenVerifier(SECRET),
        access_context_factory=DbAccessContextFactory(FakeLookup(scopes)),
        identity_bootstrap=None,
        uow_factory=None,
        authorization=authz,
        entitlement=PlanEntitlementService(DEFAULT_PLANS),
        membership_grants=MembershipGrantsService(repo, authz, SystemClock(), Uuid4Generator()),
    )


def headers() -> dict[str, str]:
    token = DevTokenVerifier(SECRET).issue("dev|admin", email="admin@example.com")
    return {
        "Authorization": f"Bearer {token}",
        "X-Tenant-Id": str(TENANT),
        "X-Workspace-Id": str(WORKSPACE),
    }


async def _call(
    container: ApiContainer, method: str, path: str, body: object | None = None
) -> httpx.Response:
    app = create_app(container)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(
                method, f"/api/v1/admin/member-grants{path}", json=body, headers=headers()
            )


def _body(**overrides: object) -> dict[str, object]:
    start = datetime.now(UTC) + timedelta(days=1)
    body: dict[str, object] = {
        "user_id": str(GRANTEE),
        "permission_set_key": "sales_quote_approver",
        "valid_from": start.isoformat(),
        "valid_until": (start + timedelta(days=7)).isoformat(),
        "reason": "An nghỉ phép",
        "on_behalf_of": str(AWAY),
    }
    body.update(overrides)
    return body


async def test_an_admin_gives_a_grant_for_a_time_and_it_is_listed() -> None:
    repo = FakeRepo()
    container = make_container(repo, WRITE)
    created = await _call(container, "POST", "", _body())
    assert created.status_code == 201, created.text
    grant_id = uuid.UUID(created.json()["id"])
    assert [a.action for a in repo.audits] == ["platform.membership_grant.granted"]

    listed = await _call(container, "GET", "")
    assert listed.status_code == 200
    (row,) = listed.json()
    assert row["id"] == str(grant_id)
    assert row["state"] == "upcoming"
    assert row["on_behalf_of"]["user_id"] == str(AWAY)

    revoked = await _call(container, "POST", f"/{grant_id}/revoke")
    assert revoked.status_code == 204
    again = await _call(container, "POST", f"/{grant_id}/revoke")
    assert again.status_code == 404


@pytest.mark.parametrize(
    "scopes",
    [frozenset(), frozenset({"platform.members.read"})],
    ids=["no-scope", "read-only"],
)
async def test_a_caller_without_the_member_admin_scope_is_refused_directly(
    scopes: frozenset[str],
) -> None:
    repo = FakeRepo()
    container = make_container(repo, scopes)
    given = await _call(container, "POST", "", _body())
    assert given.status_code == 403
    assert repo.grants == {}

    repo.grants[uuid.uuid4()] = StoredGrant(
        id=(existing := uuid.uuid4()),
        grantee=PersonRef(GRANTEE, "Bình"),
        permission_set_key="sales_quote_approver",
        permission_set_name="Duyệt báo giá",
        window=GrantWindow(datetime.now(UTC), datetime.now(UTC) + timedelta(days=1)),
        on_behalf_of=None,
        reason="An nghỉ phép",
        granted_by=None,
        created_at=datetime.now(UTC),
        revoked_at=None,
    )
    revoked = await _call(container, "POST", f"/{existing}/revoke")
    assert revoked.status_code == 403
    assert repo.audits == []


async def test_listing_needs_the_members_read_scope() -> None:
    response = await _call(make_container(FakeRepo(), frozenset()), "GET", "")
    assert response.status_code == 403


async def test_nobody_grants_to_themselves() -> None:
    repo = FakeRepo()
    response = await _call(make_container(repo, WRITE), "POST", "", _body(user_id=str(PRINCIPAL)))
    assert response.status_code == 403
    assert response.json()["details"]["reason_code"] == "grant_to_self"
    assert repo.grants == {}


async def test_an_administrative_set_is_given_by_a_platform_admin_only() -> None:
    repo = FakeRepo()
    response = await _call(
        make_container(repo, WRITE), "POST", "", _body(permission_set_key="admin_set")
    )
    assert response.status_code == 403
    assert repo.grants == {}


@pytest.mark.parametrize(
    "overrides",
    [
        {"valid_until": (datetime.now(UTC) + timedelta(days=120)).isoformat()},
        {"valid_until": (datetime.now(UTC) - timedelta(days=1)).isoformat()},
        {"reason": "   "},
    ],
    ids=["too-long", "already-over", "blank-reason"],
)
async def test_a_grant_an_admin_may_not_give_is_refused(overrides: dict[str, object]) -> None:
    repo = FakeRepo()
    response = await _call(make_container(repo, WRITE), "POST", "", _body(**overrides))
    assert response.status_code == 422
    assert repo.grants == {}


async def test_a_person_not_a_member_here_is_not_found() -> None:
    repo = FakeRepo()
    response = await _call(
        make_container(repo, WRITE), "POST", "", _body(user_id=str(uuid.uuid4()))
    )
    assert response.status_code == 404
    response = await _call(
        make_container(repo, WRITE), "POST", "", _body(on_behalf_of=str(uuid.uuid4()))
    )
    assert response.status_code == 404
    assert repo.grants == {}
