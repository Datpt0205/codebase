"""Org Admin grants and revokes membership within their tenant.

The authority split (ADR-001): an Org Admin administers *who is in their tenant*
and *what they may do there*, but is not a super admin. Two rails keep that true:

- Scope: every entry point requires ``platform.members.read`` / ``.write`` —
  an Org Admin has these, a plain member does not, a Platform Admin bypasses.
- Tenant: the repository runs under the caller's tenant RLS, so a grant lands in
  the admin's tenant and nowhere else. An Org Admin of Alpha cannot touch Beta.

A third rail stops privilege escalation: only a Platform Admin may grant an
*administrative* role — one carrying any ``platform.*`` scope (platform_admin,
org_admin). An Org Admin onboards business roles (sales, manager, AM…) in their
tenant but cannot mint another admin; without this, ``platform.members.write``
would be a route to platform_admin. The test is the role's own scopes, so a new
admin role added to the catalog is covered without touching this code.

The rail is about administrative roles, not about administrators
(2026-12-01, measured at the customer site: the company's admin could not give
themselves "Trưởng bộ phận"). A grant replaces the member's roles in the
workspace, and for anyone but a Platform Admin the result always keeps every
administrative role the member already holds there (`replaced_roles`, the rule
the tenant-wide save follows too); re-stating one already held is not an
escalation, only adding one is. So an Org Admin changes the work roles of any
member, another admin or themselves included, and no administrative role
appears or disappears by their hand. The member's roles are read and locked in
the transaction that writes them, so a Platform Admin's change made meanwhile
is neither undone nor re-granted.

The same rail holds a revoke (2026-10-27, Đạt): only a Platform Admin removes
an administrator or a service account (a ``service|`` subject, the account an
automated lane acts as), and nobody removes themselves. Before it, an Org
Admin could not mint an admin but could remove every other one, themselves
included, and a click on the service account's row stopped its lane. A
service account's roles, too, are changed by a Platform Admin only.

The grant/revoke and its audit record land in one transaction: the repository
writes both under the caller's tenant, so there is never a change without its
audit trail.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

from dw_kernel.errors import NotFoundError, PermissionDeniedError
from dw_kernel.ids import TenantId, UserId, WorkspaceId
from dw_kernel.ports import IdGenerator, UtcClock
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import PLATFORM_ADMIN_ROLE
from dw_platform.application.ports import AuthorizationPort
from dw_platform.domain.audit import AuditEvent

MEMBERS_READ = "platform.members.read"
MEMBERS_WRITE = "platform.members.write"

# Audit action verbs; the resource is the target user.
_ACTION_GRANT = "platform.membership.grant"
_ACTION_REVOKE = "platform.membership.revoke"
_RESOURCE = "membership"


# A role is administrative when it carries any scope under this prefix
# (platform_admin, org_admin). Read by `forbid_escalation` and by the
# per-workspace role replacement, which keeps administrative roles as they are.
ADMIN_SCOPE_PREFIX = "platform."


def is_administrative(scopes: frozenset[str]) -> bool:
    return any(scope.startswith(ADMIN_SCOPE_PREFIX) for scope in scopes)


def administrative_roles(catalog: Mapping[str, frozenset[str]]) -> frozenset[str]:
    """Every role key of the catalog that is administrative."""
    return frozenset(key for key, scopes in catalog.items() if is_administrative(scopes))


def replaced_roles(
    held: frozenset[str], asked: frozenset[str], administrative: frozenset[str]
) -> frozenset[str]:
    """The roles a member ends with in one workspace when ``asked`` replaces
    what they hold there: what was asked, plus every administrative role
    already held. Empty: no membership."""
    return (held & administrative) | asked


def forbid_escalation(context: AccessContext, granted_scopes: frozenset[str]) -> None:
    """Only a Platform Admin may hand out an administrative role."""
    if PLATFORM_ADMIN_ROLE in context.roles:
        return  # a super admin may grant anything
    administrative = {s for s in granted_scopes if s.startswith(ADMIN_SCOPE_PREFIX)}
    if administrative:
        raise PermissionDeniedError(
            "Chỉ Quản trị toàn quyền mới giao được vai quản trị.",
            details={"scopes": sorted(administrative)},
        )


@dataclass(frozen=True, slots=True)
class HeldMembership:
    """What a member holds in one workspace, as a revoke checks it."""

    role_keys: frozenset[str]
    # A ``service|`` subject: an account an automated lane acts as.
    service: bool


@dataclass(frozen=True, slots=True)
class UserRef:
    """A platform identity an admin can act on."""

    user_id: uuid.UUID
    email: str | None
    display_name: str


@dataclass(frozen=True, slots=True)
class GrantMembership:
    """Give an existing identity access to one workspace with a set of roles."""

    email: str
    workspace_id: uuid.UUID
    role_keys: frozenset[str]
    department: str = "general"


@dataclass(frozen=True, slots=True)
class RevokeMembership:
    """Remove an identity's access to one workspace of the caller's tenant."""

    user_id: uuid.UUID
    workspace_id: uuid.UUID


class MembershipAdminRepositoryPort(Protocol):
    """Reads/writes membership on the admin's tenant (under its RLS)."""

    async def find_user_by_email(self, email: str) -> UserRef | None:
        """Identity plane, no tenant scope: locate the user to be granted."""
        ...

    async def scopes_for_roles(self, role_keys: frozenset[str]) -> frozenset[str]:
        """The union of scopes the given roles carry."""
        ...

    async def role_catalog(self) -> dict[str, frozenset[str]]:
        """Every role key with its scopes."""
        ...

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
        """In one transaction: verify the workspace is in the caller's tenant
        (NotFoundError otherwise; RLS keeps the write there), read and lock
        what the member holds there, write the roles ``plan`` returns for it,
        and record ``audit`` of them. An error ``plan`` raises writes nothing."""
        ...

    async def held(
        self, context: AccessContext, *, user_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> HeldMembership | None:
        """The member's roles in the workspace and whether they are a service
        account, under the caller's tenant; None when there is no membership."""
        ...

    async def revoke(
        self,
        context: AccessContext,
        *,
        user_id: uuid.UUID,
        workspace_id: uuid.UUID,
        audit: AuditEvent,
    ) -> bool:
        """Remove the membership and, if there was one, record ``audit`` in the
        same transaction. Returns False if there was none to remove."""
        ...


@dataclass(frozen=True)
class GrantMembershipHandler:
    repo: MembershipAdminRepositoryPort
    authz: AuthorizationPort
    clock: UtcClock
    id_generator: IdGenerator

    async def handle(self, context: AccessContext, command: GrantMembership) -> UserRef:
        await self.authz.require(context=context, action=MEMBERS_WRITE, resource_type=_RESOURCE)
        if not command.role_keys:
            raise PermissionDeniedError("Mỗi thành viên cần ít nhất một vai.")

        catalog = await self.repo.role_catalog()
        unknown = command.role_keys - catalog.keys()
        if unknown:
            raise NotFoundError("Không có vai này.", details={"roles": sorted(unknown)})

        user = await self.repo.find_user_by_email(command.email)
        if user is None:
            # The person must have signed in once (identity created, default-deny)
            # before an admin can place them. Say what to do next.
            raise NotFoundError(
                "Chưa có ai đăng nhập DW bằng email này: người đó cần đăng nhập một lần trước rồi"
                " mới giao quyền được.",
                details={"email": command.email},
            )

        await self.repo.grant(
            context,
            user_id=user.user_id,
            workspace_id=command.workspace_id,
            plan=lambda held: granted_roles(context, catalog, held, command.role_keys),
            department=command.department,
            audit=lambda roles: self._event(
                context,
                _ACTION_GRANT,
                user.user_id,
                command.workspace_id,
                {"roles": sorted(roles), "department": command.department},
            ),
        )
        return user

    def _event(
        self,
        context: AccessContext,
        action: str,
        user_id: uuid.UUID,
        workspace_id: uuid.UUID,
        details: dict[str, object],
    ) -> AuditEvent:
        return AuditEvent(
            id=self.id_generator.new_uuid(),
            tenant_id=TenantId(context.tenant_id),
            workspace_id=WorkspaceId(workspace_id),
            actor_id=UserId(context.principal_id),
            action=action,
            resource_type=_RESOURCE,
            resource_id=str(user_id),
            occurred_at=self.clock.now(),
            details=details,
        )


def require_service_account_admin(context: AccessContext, *, service: bool) -> None:
    """403 for a change of a service account's roles by anyone but a Platform
    Admin, whichever route writes it: one workspace or several at once."""
    if service and PLATFORM_ADMIN_ROLE not in context.roles:
        raise PermissionDeniedError(
            "Chỉ Quản trị toàn quyền mới đổi được vai của tài khoản dịch vụ.",
            details={"rule": "grant_service_account"},
        )


def granted_roles(
    context: AccessContext,
    catalog: Mapping[str, frozenset[str]],
    held: HeldMembership | None,
    asked: frozenset[str],
) -> frozenset[str]:
    """The roles a grant writes over ``held`` (None: no membership yet).

    A Platform Admin's request is written as asked. Anyone else's may re-state
    an administrative role the member holds here but not add one
    (`forbid_escalation`), keeps every one held (`replaced_roles`), and
    changes no service account's roles.
    """
    if PLATFORM_ADMIN_ROLE in context.roles:
        return asked
    require_service_account_admin(context, service=held is not None and held.service)
    current = held.role_keys if held is not None else frozenset()
    forbid_escalation(context, frozenset(s for role in asked - current for s in catalog[role]))
    return replaced_roles(current, asked, administrative_roles(catalog))


@dataclass(frozen=True)
class RevokeMembershipHandler:
    repo: MembershipAdminRepositoryPort
    authz: AuthorizationPort
    clock: UtcClock
    id_generator: IdGenerator

    async def handle(self, context: AccessContext, command: RevokeMembership) -> None:
        await self.authz.require(context=context, action=MEMBERS_WRITE, resource_type=_RESOURCE)
        if command.user_id == context.principal_id:
            raise PermissionDeniedError(
                "Không tự gỡ mình khỏi không gian làm việc được: nhờ một quản trị viên khác gỡ.",
                details={"rule": "revoke_self"},
            )
        held = await self.repo.held(
            context, user_id=command.user_id, workspace_id=command.workspace_id
        )
        if held is None:
            raise NotFoundError(
                "Người này không còn là thành viên của công ty: tải lại trang.",
                details={"user_id": str(command.user_id)},
            )
        if PLATFORM_ADMIN_ROLE not in context.roles:
            if held.service:
                raise PermissionDeniedError(
                    "Chỉ Quản trị toàn quyền mới gỡ được tài khoản dịch vụ.",
                    details={"rule": "revoke_service_account"},
                )
            if is_administrative(await self.repo.scopes_for_roles(held.role_keys)):
                raise PermissionDeniedError(
                    "Chỉ Quản trị toàn quyền mới gỡ được một quản trị viên.",
                    details={"rule": "revoke_administrator"},
                )
        removed = await self.repo.revoke(
            context,
            user_id=command.user_id,
            workspace_id=command.workspace_id,
            audit=AuditEvent(
                id=self.id_generator.new_uuid(),
                tenant_id=TenantId(context.tenant_id),
                workspace_id=WorkspaceId(command.workspace_id),
                actor_id=UserId(context.principal_id),
                action=_ACTION_REVOKE,
                resource_type=_RESOURCE,
                resource_id=str(command.user_id),
                occurred_at=self.clock.now(),
            ),
        )
        if not removed:
            raise NotFoundError(
                "Người này không còn là thành viên của công ty: tải lại trang.",
                details={"user_id": str(command.user_id)},
            )
