"""Permission sets given for a time while someone is away.

Option A: a member admin gives a colleague one permission
set of the catalogue, from one instant to another, with a reason and,
optionally, the person they stand in for. The colleague decides as themselves:
the set's scopes join their own wherever scopes resolve
(`membership_lookup.effective_scopes`), by date, so authorization, "who should
be handed this work", separation of duties and the stamped `required_scope`
stay one answer.

The rails, each where it belongs:

- **Who grants:** a holder of `platform.members.write` (the members page's
  scope), never for themselves (here and `ck_membership_grants_not_self`). An
  administrative set (a `platform.*` scope) only by a Platform Admin, the rule
  that guards administrative roles (`forbid_escalation`).
- **Where:** the caller's tenant and workspace (RLS), to a member of it (the
  table's foreign key to the membership).
- **Separation of duties:** the database refuses a grant that would join both
  sides of a rule with what the grantee already holds, by the function that
  judges memberships; read back here as a 409.
- **When:** `new_window` (the end after the start and after now, at most
  `MAX_GRANT_SPAN`); the table's CHECK says the same.
- **ERP writes and strict types** are refused where the decision is made
  (`holds_stamped_scope`, `ApproveAndResumeService`), not here.

Every grant and revocation writes its audit event in the same transaction.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from dw_kernel.errors import NotFoundError, PermissionDeniedError
from dw_kernel.ids import TenantId, UserId, WorkspaceId
from dw_kernel.ports import IdGenerator, UtcClock
from dw_platform.application.access_context import AccessContext
from dw_platform.application.membership_admin import (
    MEMBERS_READ,
    MEMBERS_WRITE,
    forbid_escalation,
)
from dw_platform.application.ports import AuthorizationPort
from dw_platform.domain.audit import AuditEvent
from dw_platform.domain.membership_grant import (
    GrantState,
    GrantWindow,
    grant_reason,
    new_window,
)

RESOURCE = "membership_grant"
GRANTED_ACTION = "platform.membership_grant.granted"
REVOKED_ACTION = "platform.membership_grant.revoked"


@dataclass(frozen=True, slots=True)
class PersonRef:
    user_id: uuid.UUID
    display_name: str


@dataclass(frozen=True, slots=True)
class StoredGrant:
    """A grant as the repository reads it."""

    id: uuid.UUID
    grantee: PersonRef
    permission_set_key: str
    permission_set_name: str
    window: GrantWindow
    on_behalf_of: PersonRef | None
    reason: str
    granted_by: PersonRef | None
    created_at: datetime
    revoked_at: datetime | None


@dataclass(frozen=True, slots=True)
class MembershipGrantView:
    grant: StoredGrant
    # At the service clock's time, by the window's own `state`.
    state: GrantState


@dataclass(frozen=True, slots=True)
class GrantForATime:
    user_id: uuid.UUID
    permission_set_key: str
    valid_from: datetime
    valid_until: datetime
    reason: str
    on_behalf_of: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class NewGrant:
    """What the repository writes: the command, checked."""

    id: uuid.UUID
    user_id: uuid.UUID
    permission_set_key: str
    window: GrantWindow
    reason: str
    on_behalf_of: uuid.UUID | None


class MembershipGrantsRepositoryPort(Protocol):
    """The grants of the caller's workspace, under its tenant's RLS."""

    async def list_grants(self, context: AccessContext) -> list[StoredGrant]:
        """Every grant of the caller's workspace, newest first."""
        ...

    async def permission_set_scopes(self, key: str) -> frozenset[str] | None:
        """The scopes of one catalogue set; None for an unknown key."""
        ...

    async def is_member(self, context: AccessContext, user_id: uuid.UUID) -> bool:
        """Whether ``user_id`` is a member of the caller's workspace."""
        ...

    async def grant(self, context: AccessContext, grant: NewGrant, audit: AuditEvent) -> None:
        """Write the grant and its audit event in one transaction. Raises
        ``NotFoundError`` when the grantee is not a member of the workspace,
        ``ConflictError`` when separation of duties refuses it."""
        ...

    async def revoke(self, context: AccessContext, grant_id: uuid.UUID, audit: AuditEvent) -> bool:
        """Close an open grant and write its audit event; False when the
        workspace has no open grant of that id."""
        ...


@dataclass(frozen=True)
class MembershipGrantsService:
    repo: MembershipGrantsRepositoryPort
    authz: AuthorizationPort
    clock: UtcClock
    id_generator: IdGenerator

    async def list_grants(self, context: AccessContext) -> list[MembershipGrantView]:
        await self.authz.require(context=context, action=MEMBERS_READ, resource_type=RESOURCE)
        now = self.clock.now()
        return [
            MembershipGrantView(
                grant=grant,
                state=grant.window.state(now, revoked=grant.revoked_at is not None),
            )
            for grant in await self.repo.list_grants(context)
        ]

    async def grant(self, context: AccessContext, command: GrantForATime) -> uuid.UUID:
        await self.authz.require(context=context, action=MEMBERS_WRITE, resource_type=RESOURCE)
        if command.user_id == context.principal_id:
            raise PermissionDeniedError(
                "Không tự cấp quyền tạm cho chính mình được.",
                details={"reason_code": "grant_to_self"},
            )
        window = new_window(command.valid_from, command.valid_until, now=self.clock.now())
        reason = grant_reason(command.reason)
        scopes = await self.repo.permission_set_scopes(command.permission_set_key)
        if scopes is None:
            raise NotFoundError(
                "Không có bộ quyền này.", details={"keys": [command.permission_set_key]}
            )
        forbid_escalation(context, scopes)
        if command.on_behalf_of is not None and not await self.repo.is_member(
            context, command.on_behalf_of
        ):
            raise NotFoundError(
                "Không tìm thấy thành viên này trong không gian làm việc.",
                details={"user_id": str(command.on_behalf_of)},
            )
        grant = NewGrant(
            id=self.id_generator.new_uuid(),
            user_id=command.user_id,
            permission_set_key=command.permission_set_key,
            window=window,
            reason=reason,
            on_behalf_of=command.on_behalf_of,
        )
        await self.repo.grant(
            context,
            grant,
            self._event(
                context,
                GRANTED_ACTION,
                grant.id,
                {
                    "user_id": str(grant.user_id),
                    "permission_set_key": grant.permission_set_key,
                    "valid_from": window.valid_from.isoformat(),
                    "valid_until": window.valid_until.isoformat(),
                    "on_behalf_of": None if grant.on_behalf_of is None else str(grant.on_behalf_of),
                    "reason": reason,
                },
            ),
        )
        return grant.id

    async def revoke(self, context: AccessContext, grant_id: uuid.UUID) -> None:
        await self.authz.require(context=context, action=MEMBERS_WRITE, resource_type=RESOURCE)
        revoked = await self.repo.revoke(
            context, grant_id, self._event(context, REVOKED_ACTION, grant_id, {})
        )
        if not revoked:
            raise NotFoundError(
                "Quyền tạm này không còn hiệu lực, có thể đã hết hạn hoặc bị thu hồi: tải lại"
                " trang.",
                details={"grant_id": str(grant_id)},
            )

    def _event(
        self,
        context: AccessContext,
        action: str,
        grant_id: uuid.UUID,
        details: dict[str, object],
    ) -> AuditEvent:
        return AuditEvent(
            id=self.id_generator.new_uuid(),
            tenant_id=TenantId(context.tenant_id),
            workspace_id=WorkspaceId(context.workspace_id),
            actor_id=UserId(context.principal_id),
            action=action,
            resource_type=RESOURCE,
            resource_id=str(grant_id),
            occurred_at=self.clock.now(),
            details=details,
        )
