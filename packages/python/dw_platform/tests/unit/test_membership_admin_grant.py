"""Unit: a grant replaces work roles and keeps administrative ones.

Measured at the customer site: the company's admin (org_admin, not platform_admin)
could not give themselves "Trưởng bộ phận". The rail is about
administrative roles: anyone but a Platform Admin may change the work roles of
any member, themselves and other admins included, re-state an administrative
role the member already holds there, and never add or drop one. (Whether a
member admin may also hold sales_head is separation of duties, decided by the
database; the integration test shows it.)
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime

import pytest

from dw_kernel.errors import NotFoundError, PermissionDeniedError
from dw_kernel.ports import Uuid4Generator
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.membership_admin import (
    MEMBERS_WRITE,
    GrantMembership,
    GrantMembershipHandler,
    HeldMembership,
    UserRef,
    replaced_roles,
)
from dw_platform.application.tenant_members import plan_memberships
from dw_platform.domain.audit import AuditEvent

pytestmark = pytest.mark.unit

TENANT, OTHER_TENANT = uuid.uuid4(), uuid.uuid4()
WS, OTHER_WS = uuid.uuid4(), uuid.uuid4()
ME, COLLEAGUE, CLERK, LANE, NEWCOMER = (uuid.uuid4() for _ in range(5))
EMAILS = {
    "me@prv.vn": ME,
    "colleague@prv.vn": COLLEAGUE,
    "clerk@prv.vn": CLERK,
    "lane@prv.vn": LANE,
    "new@prv.vn": NEWCOMER,
}
CATALOG = {
    "member": frozenset({"directory.read"}),
    "sales_viewer": frozenset({"sales.case.read", "sales.overview.read"}),
    "sales_staff": frozenset({"sales.case.read"}),
    "org_admin": frozenset({"platform.members.write", "platform.members.read"}),
    "platform_admin": frozenset({"platform.tenants.write"}),
}


class FixedClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 1, 8, 0, tzinfo=UTC)


class MemoryRepo:
    """The SQL repository's contract over dicts: a workspace outside the
    caller's tenant is not found, what ``plan`` raises writes nothing, and the
    audit records the roles written."""

    def __init__(self) -> None:
        self.workspaces = {WS: TENANT, OTHER_WS: OTHER_TENANT}
        self.memberships: dict[tuple[uuid.UUID, uuid.UUID], HeldMembership] = {
            (ME, WS): HeldMembership(frozenset({"org_admin"}), service=False),
            (COLLEAGUE, WS): HeldMembership(frozenset({"org_admin", "sales_staff"}), service=False),
            (CLERK, WS): HeldMembership(frozenset({"sales_staff"}), service=False),
            (LANE, WS): HeldMembership(frozenset({"sales_staff"}), service=True),
        }
        self.audits: list[AuditEvent] = []

    async def find_user_by_email(self, email: str) -> UserRef | None:
        user_id = EMAILS.get(email)
        return None if user_id is None else UserRef(user_id, email, email)

    async def scopes_for_roles(self, role_keys: frozenset[str]) -> frozenset[str]:
        return frozenset(s for role in role_keys for s in CATALOG.get(role, frozenset()))

    async def role_catalog(self) -> dict[str, frozenset[str]]:
        return dict(CATALOG)

    async def grant(
        self,
        context: AccessContext,
        *,
        user_id: uuid.UUID,
        workspace_id: uuid.UUID,
        plan: Callable[[HeldMembership | None], frozenset[str]],
        department: str,
        audit: Callable[[frozenset[str]], AuditEvent],
    ) -> None:
        if self.workspaces.get(workspace_id) != context.tenant_id:
            raise NotFoundError("Không tìm thấy không gian làm việc này trong công ty.")
        held = self.memberships.get((user_id, workspace_id))
        roles = plan(held)
        self.memberships[(user_id, workspace_id)] = HeldMembership(
            roles, service=held.service if held else False
        )
        self.audits.append(audit(roles))

    async def held(
        self, context: AccessContext, *, user_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> HeldMembership | None:
        if self.workspaces.get(workspace_id) != context.tenant_id:
            return None
        return self.memberships.get((user_id, workspace_id))

    async def revoke(self, context: AccessContext, **_: object) -> bool:
        raise NotImplementedError("not exercised by the grant tests")

    def roles(self, user_id: uuid.UUID, workspace_id: uuid.UUID = WS) -> frozenset[str]:
        return self.memberships[(user_id, workspace_id)].role_keys


def _context(
    role: str = "org_admin", tenant: uuid.UUID = TENANT, workspace: uuid.UUID = WS
) -> AccessContext:
    return AccessContext(
        tenant_id=tenant,
        workspace_id=workspace,
        principal_id=ME,
        roles=frozenset({role}),
        scopes=frozenset({MEMBERS_WRITE}),
        plan_id="professional",
    )


async def _grant(
    repo: MemoryRepo,
    email: str,
    roles: set[str],
    *,
    context: AccessContext | None = None,
    workspace: uuid.UUID = WS,
) -> None:
    handler = GrantMembershipHandler(
        repo, ScopeAuthorizationService(), FixedClock(), Uuid4Generator()
    )
    await handler.handle(
        context or _context(),
        GrantMembership(email=email, workspace_id=workspace, role_keys=frozenset(roles)),
    )


# ---- what an Org Admin may now do -------------------------------------------


async def test_an_org_admin_gives_themselves_a_work_role_and_stays_admin() -> None:
    repo = MemoryRepo()

    # As the members screen sends it: the held admin role re-stated.
    await _grant(repo, "me@prv.vn", {"org_admin", "sales_viewer"})

    assert repo.roles(ME) == {"org_admin", "sales_viewer"}
    assert repo.audits[-1].details["roles"] == ["org_admin", "sales_viewer"]


async def test_a_grant_that_leaves_out_a_held_admin_role_keeps_it() -> None:
    repo = MemoryRepo()

    await _grant(repo, "me@prv.vn", {"sales_viewer"})

    assert repo.roles(ME) == {"org_admin", "sales_viewer"}
    # The audit says what was written, not what was asked.
    assert repo.audits[-1].details["roles"] == ["org_admin", "sales_viewer"]


async def test_an_org_admin_changes_another_admins_work_roles() -> None:
    repo = MemoryRepo()

    await _grant(repo, "colleague@prv.vn", {"org_admin", "sales_viewer"})

    assert repo.roles(COLLEAGUE) == {"org_admin", "sales_viewer"}


# ---- what they still may not ------------------------------------------------


async def test_omitting_another_admins_admin_role_does_not_remove_it() -> None:
    repo = MemoryRepo()

    await _grant(repo, "colleague@prv.vn", {"member"})

    assert repo.roles(COLLEAGUE) == {"org_admin", "member"}


@pytest.mark.parametrize(
    ("email", "asked"),
    [
        ("clerk@prv.vn", {"sales_staff", "org_admin"}),
        ("clerk@prv.vn", {"platform_admin"}),
        ("new@prv.vn", {"org_admin"}),
        # Holding org_admin is not holding platform_admin.
        ("me@prv.vn", {"org_admin", "platform_admin"}),
        ("colleague@prv.vn", {"org_admin", "platform_admin", "sales_staff"}),
    ],
    ids=["clerk-org-admin", "clerk-platform-admin", "newcomer", "self-up", "colleague-up"],
)
async def test_an_org_admin_adds_no_administrative_role(email: str, asked: set[str]) -> None:
    repo = MemoryRepo()
    before = dict(repo.memberships)

    with pytest.raises(PermissionDeniedError, match="mới giao được"):
        await _grant(repo, email, asked)

    assert repo.memberships == before
    assert repo.audits == []


async def test_an_admin_role_held_in_another_tenant_is_not_held_here() -> None:
    """Held means held in the workspace written, under the caller's tenant:
    the colleague's org_admin in TENANT lets nobody re-state it elsewhere."""
    repo = MemoryRepo()

    with pytest.raises(PermissionDeniedError, match="mới giao được"):
        await _grant(
            repo,
            "colleague@prv.vn",
            {"org_admin", "sales_staff"},
            context=_context(tenant=OTHER_TENANT, workspace=OTHER_WS),
            workspace=OTHER_WS,
        )
    assert (COLLEAGUE, OTHER_WS) not in repo.memberships


async def test_a_workspace_of_another_tenant_is_not_found() -> None:
    repo = MemoryRepo()

    with pytest.raises(NotFoundError):
        await _grant(repo, "clerk@prv.vn", {"sales_viewer"}, workspace=OTHER_WS)

    assert (CLERK, OTHER_WS) not in repo.memberships
    assert repo.audits == []


async def test_an_org_admin_changes_no_service_accounts_roles() -> None:
    repo = MemoryRepo()

    with pytest.raises(PermissionDeniedError) as refused:
        await _grant(repo, "lane@prv.vn", {"sales_viewer"})

    assert refused.value.details["rule"] == "grant_service_account"
    assert repo.roles(LANE) == {"sales_staff"}


# ---- a Platform Admin, unchanged --------------------------------------------


async def test_a_platform_admin_grants_and_removes_admin_roles_as_asked() -> None:
    repo = MemoryRepo()
    platform = _context("platform_admin")

    await _grant(repo, "clerk@prv.vn", {"org_admin"}, context=platform)
    await _grant(repo, "colleague@prv.vn", {"sales_viewer"}, context=platform)
    await _grant(repo, "lane@prv.vn", {"member"}, context=platform)

    assert repo.roles(CLERK) == {"org_admin"}
    assert repo.roles(COLLEAGUE) == {"sales_viewer"}
    assert repo.roles(LANE) == {"member"}


# ---- one rule, both saves ---------------------------------------------------


def test_the_tenant_wide_save_keeps_admin_roles_by_the_same_rule() -> None:
    admin = frozenset({"org_admin"})
    held = frozenset({"org_admin", "sales_staff"})

    assert replaced_roles(held, frozenset({"sales_viewer"}), admin) == {"org_admin", "sales_viewer"}
    assert plan_memberships({WS: held}, {WS: frozenset({"sales_viewer"})}, admin) == {
        WS: replaced_roles(held, frozenset({"sales_viewer"}), admin)
    }
