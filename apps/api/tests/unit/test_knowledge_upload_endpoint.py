"""The knowledge upload refuses a classification off the clearance ladder.

`knowledge.ingest_jobs.classification` holds the ladder (CHECK, migration
0d8f03566652). Without the check (EnqueueIngestCommand's, which the route
builds before staging) an off-ladder value is staged in object storage and
then refused by the database as a 500; with it, the caller gets a validation
error and nothing is staged.

The job store is real but bound to no database: a value the route lets through
reaches staging and then fails at the first query, which is enough to tell
"refused before staging" from "let through".
"""

import uuid

import httpx
import pytest
from asgi_lifespan import LifespanManager
from sqlalchemy.ext.asyncio import async_sessionmaker

from dw_api.bootstrap import ApiContainer
from dw_api.bootstrap.paths import ATTACHMENT_POLICY
from dw_api.errors import status_for
from dw_api.health import CheckState, HealthService
from dw_api.main import create_app
from dw_api.settings import ApiSettings
from dw_kernel.errors import ErrorCode
from dw_kernel.ports import SystemClock, Uuid4Generator
from dw_knowledge.attachment_policy import load_attachment_policy
from dw_knowledge.contracts import CLASSIFICATIONS
from dw_knowledge.gateway import GLOBAL_PUBLISH_SCOPE
from dw_knowledge.ingest_jobs import IngestJobStore
from dw_platform.adapters.identity.dev_token import DevTokenVerifier
from dw_platform.application.authorization import (
    PLATFORM_ADMIN_ROLE,
    PLATFORM_ADMIN_SCOPE,
    ScopeAuthorizationService,
)
from dw_platform.application.entitlement import DEFAULT_PLANS, PlanEntitlementService
from dw_platform.application.identity import DbAccessContextFactory, MembershipAccess

pytestmark = pytest.mark.unit

SECRET = "unit-test-secret-0123456789abcdef"
TENANT = uuid.uuid4()
WORKSPACE = uuid.uuid4()


class FakeMembershipLookup:
    def __init__(
        self,
        roles: frozenset[str] = frozenset({"member"}),
        scopes: frozenset[str] = frozenset({"knowledge.write"}),
    ) -> None:
        self.roles = roles
        self.scopes = scopes

    async def find_access(
        self, subject: str, issuer: str, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> MembershipAccess | None:
        if tenant_id != TENANT or workspace_id != WORKSPACE:
            return None
        return MembershipAccess(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            principal_id=uuid.uuid4(),
            roles=self.roles,
            scopes=self.scopes,
            groups=frozenset(),
            clearance="internal",
            plan_id="professional",
            feature_flags=frozenset(),
        )


class FakeStorage:
    def __init__(self) -> None:
        self.staged: list[str] = []

    async def put_object(self, key: str, data: bytes, content_type: str) -> str:
        self.staged.append(key)
        return key

    async def get_object(self, key: str) -> bytes:
        raise NotImplementedError("not exercised by the upload route")

    async def list_objects(self, prefix: str) -> list[str]:
        raise NotImplementedError("not exercised by the upload route")

    async def delete_object(self, key: str) -> None:
        raise NotImplementedError("not exercised by the upload route")


def _container(
    storage: FakeStorage, membership: FakeMembershipLookup | None = None
) -> ApiContainer:
    async def ok_probe() -> CheckState:
        return "ok"

    return ApiContainer(
        settings=ApiSettings(profile="test", dev_secret=SECRET),
        engine=None,
        health_service=HealthService(probes={"database": ok_probe}),
        token_verifier=DevTokenVerifier(SECRET),
        access_context_factory=DbAccessContextFactory(membership or FakeMembershipLookup()),
        identity_bootstrap=None,
        uow_factory=None,
        authorization=ScopeAuthorizationService(),
        entitlement=PlanEntitlementService(DEFAULT_PLANS),
        grant_membership=None,
        revoke_membership=None,
        ingest_job_store=IngestJobStore(
            session_factory=async_sessionmaker(),
            clock=SystemClock(),
            id_generator=Uuid4Generator(),
        ),
        object_storage=storage,
        # A deployment with no file-reading model and no transcription.
        knowledge_files=load_attachment_policy(ATTACHMENT_POLICY).readable(
            file_api=False, transcription=False
        ),
    )


async def _upload(
    storage: FakeStorage,
    classification: str,
    *,
    scope: str = "tenant",
    membership: FakeMembershipLookup | None = None,
    filename: str = "bien-ban.txt",
) -> httpx.Response:
    token = DevTokenVerifier(SECRET).issue("dev|member", email="member@example.com")
    app = create_app(_container(storage, membership))
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(
                "/api/v1/knowledge/documents",
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-Tenant-Id": str(TENANT),
                    "X-Workspace-Id": str(WORKSPACE),
                },
                data={"title": "Biên bản", "classification": classification, "scope": scope},
                files={"file": (filename, b"Noi dung.", "text/plain")},
            )


async def test_a_classification_off_the_ladder_is_refused_before_anything_is_staged() -> None:
    storage = FakeStorage()

    response = await _upload(storage, "public")

    assert response.status_code == status_for(ErrorCode.VALIDATION_FAILED)
    assert storage.staged == []


@pytest.mark.parametrize("classification", CLASSIFICATIONS)
async def test_every_rung_of_the_ladder_gets_past_the_check(classification: str) -> None:
    storage = FakeStorage()

    await _upload(storage, classification)

    assert len(storage.staged) == 1


@pytest.mark.parametrize("filename", ["bao-gia.xlsx", "scan.png", "hop.mp3", "x.exe", "khong-duoi"])
async def test_a_file_nothing_here_reads_is_refused_by_its_kind_before_staging(
    filename: str,
) -> None:
    storage = FakeStorage()

    response = await _upload(storage, "internal", filename=filename)

    assert response.status_code == status_for(ErrorCode.VALIDATION_FAILED)
    message = response.json()["message"]
    assert ("." + filename.partition(".")[2] if "." in filename else "không có đuôi") in message
    assert ".txt" in message and ".xlsx" not in message.partition("Loại đọc được")[2]
    assert storage.staged == []


# ------------------------------------------------- a global document (audit 18) --


@pytest.mark.parametrize(
    "roles",
    [frozenset({"member"}), frozenset({"org_admin"}), frozenset({"sales_head"})],
    ids=["a-member", "the-org-admin", "a-head"],
)
async def test_only_the_publish_global_scope_publishes_a_global_document(
    roles: frozenset[str],
) -> None:
    """Every tenant of the deployment reads a global document: whoever writes
    their own company's knowledge (admins and heads since c507e60f10d8) still
    may not seed one, and nothing is staged."""
    storage = FakeStorage()

    response = await _upload(
        storage,
        "internal",
        scope="global",
        membership=FakeMembershipLookup(roles, frozenset({"knowledge.write"})),
    )

    assert response.status_code == status_for(ErrorCode.PERMISSION_DENIED)
    assert response.json()["details"]["action"] == GLOBAL_PUBLISH_SCOPE
    assert storage.staged == []


@pytest.mark.parametrize(
    ("roles", "scopes"),
    [
        (frozenset({"member"}), frozenset({"knowledge.write", GLOBAL_PUBLISH_SCOPE})),
        (frozenset({PLATFORM_ADMIN_ROLE}), frozenset({PLATFORM_ADMIN_SCOPE, GLOBAL_PUBLISH_SCOPE})),
    ],
    ids=["the-scope", "the-platform-admin"],
)
async def test_the_publish_global_scope_gets_a_global_document_staged(
    roles: frozenset[str], scopes: frozenset[str]
) -> None:
    """Decided by `authorization.require` on the scope the queue stamps and the
    gateway checks; `platform_admin` holds it on its row (c507e60f10d8)."""
    storage = FakeStorage()

    await _upload(
        storage, "internal", scope="global", membership=FakeMembershipLookup(roles, scopes)
    )

    assert len(storage.staged) == 1


async def test_a_pic_without_knowledge_write_cannot_upload() -> None:
    """Company knowledge is written under `knowledge.write`, held by admins and
    heads alone since 2b5a9c3d77fa: a sales case owner, who reads it, is refused the
    upload at the route, before anything is staged."""
    storage = FakeStorage()

    response = await _upload(
        storage,
        "internal",
        membership=FakeMembershipLookup(
            frozenset({"sales_pic"}), frozenset({"knowledge.read", "sales.case.read"})
        ),
    )

    assert response.status_code == status_for(ErrorCode.PERMISSION_DENIED)
    assert response.json()["details"]["action"] == "knowledge.write"
    assert storage.staged == []
