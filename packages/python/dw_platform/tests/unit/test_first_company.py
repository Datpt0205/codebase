"""The first company, made at first setup: through the same
provisioning service as /platform, only where no company exists, and its
claimer the org admin of that company and of no other."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

from dw_kernel.ports import Uuid4Generator
from dw_platform.application.entitlement import DEFAULT_PLANS
from dw_platform.application.provisioning import (
    FIRST_COMPANY_PLAN,
    ORG_ADMIN_ROLE,
    ProvisioningContext,
    ProvisioningService,
    TenantSummary,
    slug_from_name,
)

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 7, 9, 0, tzinfo=UTC)
CLAIMER = uuid.uuid4()


class FixedClock:
    def now(self) -> datetime:
        return NOW


class Repo:
    """The provisioning tables in memory, for the calls the first company
    makes; any other is not exercised here."""

    def __init__(self, *tenants: TenantSummary) -> None:
        self.tenants = list(tenants)
        self.created: list[dict[str, Any]] = []
        self.granted: list[dict[str, Any]] = []
        self.audits: list[dict[str, Any]] = []

    async def list_tenants(self) -> list[TenantSummary]:
        return list(self.tenants)

    async def plan_exists(self, plan_id: str) -> bool:
        # The rows `platform.plans` holds (0001's three, 0bf81b1811aa's).
        return plan_id in {"basic", "professional", "enterprise", "unlimited"}

    async def slug_exists(self, slug: str) -> bool:
        return any(t.slug == slug for t in self.tenants)

    async def create_tenant(self, **kw: Any) -> bool:
        self.created.append(kw)
        self.tenants.append(
            TenantSummary(
                kw["tenant_id"], kw["slug"], kw["name"], "active", kw["plan_id"], 1, 0, NOW
            )
        )
        return len(self.tenants) == 1  # the first company is served by itself

    async def grant_role(self, **kw: Any) -> None:
        self.granted.append(kw)

    async def record_audit(self, **kw: Any) -> None:
        self.audits.append(kw)

    def __getattr__(self, name: str) -> Any:
        raise NotImplementedError(f"{name} is not exercised by the first company")


def _service(repo: Repo) -> ProvisioningService:
    return ProvisioningService(repo=repo, clock=FixedClock(), ids=Uuid4Generator())


async def test_the_first_company_is_made_and_its_claimer_is_its_org_admin() -> None:
    repo = Repo()

    made = await _service(repo).create_first_company(
        ProvisioningContext(CLAIMER), name="Công ty Minh Long Việt Nam"
    )

    assert made is not None
    (created,) = repo.created
    assert (created["slug"], created["name"], created["plan_id"]) == (
        "cong-ty-minh-long-viet-nam",
        "Công ty Minh Long Việt Nam",
        FIRST_COMPANY_PLAN,
    )
    # No daily run limit: a known plan without one.
    assert FIRST_COMPANY_PLAN == "unlimited"
    assert "runs_per_day" not in DEFAULT_PLANS[FIRST_COMPANY_PLAN].quotas
    assert created["served_by"] == CLAIMER
    (grant,) = repo.granted
    assert grant["user_id"] == CLAIMER and grant["role"] == ORG_ADMIN_ROLE
    # The company just made, and its main workspace: no other tenant's.
    assert (grant["tenant_id"], grant["workspace_id"]) == (made.tenant_id, made.workspace_id)
    assert [(a["action"], a["actor_id"]) for a in repo.audits] == [
        ("platform.tenant.create", CLAIMER),
        ("platform.org_admin.assign", CLAIMER),
    ]
    assert repo.audits[1]["details"] == {
        "tenant_id": str(made.tenant_id),
        "workspace_id": str(made.workspace_id),
    }


async def test_where_a_company_exists_nothing_is_made_or_granted() -> None:
    existing = TenantSummary(uuid.uuid4(), "fdx", "Alpha", "locked", "professional", 1, 3, NOW)
    repo = Repo(existing)

    made = await _service(repo).create_first_company(ProvisioningContext(CLAIMER), name="Minh Long")

    assert made is None
    assert (repo.created, repo.granted, repo.audits) == ([], [], [])


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("Minh Long", "minh-long"),
        ("Đại Phát  JSC.", "dai-phat-jsc"),
        ("  --Hitachi Cable (VN)--  ", "hitachi-cable-vn"),
        ("日立", "cong-ty"),
        ("x" * 39 + " y", "x" * 39),
    ],
)
def test_a_slug_nobody_typed_is_one_platform_takes(name: str, slug: str) -> None:
    made = slug_from_name(name)
    assert made == slug
    assert 1 <= len(made) <= 40
