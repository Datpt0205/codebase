"""The admin's mailbox page route, over the real service
with in-memory members, holders, watch states and sends: the scope, the
shape the page reads, and that only the caller's own tenant and workspace
are ever asked.

The tables under RLS (the watch state, each context's sends) are covered on
PostgreSQL by `test_mailbox_sends_db.py` in `dw_platform`'s integration
suite.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime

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
from dw_platform.application.directory import WorkspaceMember
from dw_platform.application.entitlement import DEFAULT_PLANS, PlanEntitlementService
from dw_platform.application.identity import DbAccessContextFactory, MembershipAccess
from dw_platform.application.mail_folder_watch import FolderState
from dw_platform.application.mailbox_status import MailboxSends, MailboxStatus
from dw_platform.application.membership_admin import MEMBERS_READ, MEMBERS_WRITE

pytestmark = pytest.mark.unit

SECRET = "unit-test-secret-0123456789abcdef"
TENANT, WORKSPACE, PRINCIPAL = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
LAN = uuid.uuid4()
READS = frozenset({"sales.inbox.process"})
T = datetime(2026, 11, 27, 3, tzinfo=UTC)


class FakeMembershipLookup:
    def __init__(self, scopes: frozenset[str]) -> None:
        self._scopes = scopes

    async def find_access(
        self, subject: str, issuer: str, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> MembershipAccess | None:
        if tenant_id != TENANT or workspace_id != WORKSPACE:
            return None
        return MembershipAccess(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            principal_id=PRINCIPAL,
            roles=frozenset({"org_admin"}),
            scopes=self._scopes,
            groups=frozenset(),
            clearance="internal",
            plan_id="professional",
            feature_flags=frozenset(),
        )


@dataclass
class World:
    """Answers only for (TENANT, WORKSPACE); records every pair it is asked."""

    asked: list[tuple[uuid.UUID, uuid.UUID]] = field(default_factory=list)

    def _ask(self, tenant_id: uuid.UUID, workspace_id: uuid.UUID) -> bool:
        self.asked.append((tenant_id, workspace_id))
        return (tenant_id, workspace_id) == (TENANT, WORKSPACE)

    async def list_members(self, context: AccessContext) -> list[WorkspaceMember]:
        if not self._ask(context.tenant_id, context.workspace_id):
            return []
        return [
            WorkspaceMember(
                user_id=LAN,
                display_name="Lan",
                email="lan@a.example",
                role_keys=(),
                permission_set_keys=(),
                department="",
            )
        ]

    async def holding(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, scopes: frozenset[str]
    ) -> list[uuid.UUID]:
        return [LAN] if self._ask(tenant_id, workspace_id) and scopes & READS else []

    async def states(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> Mapping[str, FolderState]:
        if not self._ask(tenant_id, workspace_id):
            return {}
        state = FolderState(
            "lan@a.example", T, last_file_at=T, quiet_since=T, outbox_connected=False
        )
        return {"lan@a.example": state}

    async def sends(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> Mapping[str, MailboxSends]:
        if not self._ask(tenant_id, workspace_id):
            return {}
        return {
            "lan@a.example": MailboxSends(
                last_sent_at=T, last_failed_at=T, last_failed="not_connected"
            )
        }


def make_container(world: World, scopes: frozenset[str]) -> ApiContainer:
    async def ok_probe() -> CheckState:
        return "ok"

    authz = ScopeAuthorizationService()
    return ApiContainer(
        settings=ApiSettings(profile="test", dev_secret=SECRET),
        engine=None,
        health_service=HealthService(probes={"database": ok_probe}),
        token_verifier=DevTokenVerifier(SECRET),
        access_context_factory=DbAccessContextFactory(FakeMembershipLookup(scopes)),
        identity_bootstrap=None,
        uow_factory=None,
        authorization=authz,
        entitlement=PlanEntitlementService(DEFAULT_PLANS),
        mailbox_status=MailboxStatus(
            authz=authz,
            members=world,
            holders=world,
            watch=world,
            readers={"sales": READS},
            sends={"sales": world},
        ),
    )


async def _get(container: ApiContainer, *, tenant: uuid.UUID = TENANT) -> httpx.Response:
    token = DevTokenVerifier(SECRET).issue("dev|admin", email="admin@example.com")
    app = create_app(container)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get(
                "/api/v1/admin/mailboxes",
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-Tenant-Id": str(tenant),
                    "X-Workspace-Id": str(WORKSPACE),
                },
            )


async def test_each_mailbox_says_its_folders_and_last_sends_and_nothing_of_any_mail() -> None:
    response = await _get(make_container(World(), frozenset({MEMBERS_WRITE})))

    assert response.status_code == 200
    assert response.json() == [
        {
            "user_id": str(LAN),
            "display_name": "Lan",
            "mailbox": "lan@a.example",
            "read_by": ["sales"],
            "watched_since": "2026-11-27T03:00:00Z",
            "last_mail_at": "2026-11-27T03:00:00Z",
            "quiet_since": "2026-11-27T03:00:00Z",
            "outbox_connected": False,
            "sends": [
                {
                    "context": "sales",
                    "last_sent_at": "2026-11-27T03:00:00Z",
                    "last_failed_at": "2026-11-27T03:00:00Z",
                    "last_failed": "not_connected",
                }
            ],
        }
    ]


@pytest.mark.parametrize("scopes", [frozenset(), frozenset({MEMBERS_READ}), READS])
async def test_refused_without_the_member_admin_scope(scopes: frozenset[str]) -> None:
    world = World()
    response = await _get(make_container(world, scopes))

    assert response.status_code == 403
    assert world.asked == []


async def test_another_tenants_mailboxes_are_never_read() -> None:
    """The tenant comes from the verified membership: a caller naming a
    tenant they are no member of is refused before anything is asked."""
    world = World()
    response = await _get(make_container(world, frozenset({MEMBERS_WRITE})), tenant=uuid.uuid4())
    assert response.status_code in (401, 403, 404)
    assert world.asked == []


async def test_without_a_database_the_page_says_so() -> None:
    container = make_container(World(), frozenset({MEMBERS_WRITE}))
    container.mailbox_status = None
    response = await _get(container)
    assert response.status_code == 503
