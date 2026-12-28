"""Scope-based authorization service (implements ``AuthorizationPort``).

Authorization is deliberately separate from entitlement (section 15.1): this answers
"may this principal do this action", never "does the plan include it".
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from dw_kernel.errors import PermissionDeniedError
from dw_platform.application.access_context import AccessContext
from dw_platform.domain.approval import APPROVALS_DECIDE, OWN_AUTHORITY_PREFIX, ApprovalRequest

PLATFORM_ADMIN_ROLE = "platform_admin"
# "Nhân viên": implied by every role a membership holds, never picked. Only the key lives here; its
# scopes are read from `platform.roles`
# (`membership_lookup.effective_scopes`).
MEMBER_ROLE = "member"
# The one scope that role holds (`0001_platform_reference.sql`): a platform act
# asks `require` for it, so the answer is the scope check's, not a role string
# a route keeps beside it.
PLATFORM_ADMIN_SCOPE = "platform.admin"
# Leadership's scope: sees every record of the workspace even in a tenant set
# to `restricted` (ADR-003). The membership lookup reads it to skip the
# record roll-up; a caller cutting a member's access to a ceiling keeps it in
# the ceiling, or that member would read as narrowed.
RECORDS_ALL_READ = "crm.records.all.read"


def holds_stamped_scope(context: AccessContext, request: ApprovalRequest) -> bool:
    """Whether `context` may decide `request` by the scope stamped on it
    (ADR 0004-approval-decider-stamped-as-required-scope).

    The one owner of this rule, read by the decision (`ApproveAndResumeService.decide`)
    and by the inbox that offers it, so the two cannot disagree. The caller must hold
    the scope itself: no role stands in for it, `platform_admin` included
    (ADR 0004-approval-decider-stamped-as-required-scope, 2026-10-06). A platform operator is not
    the business's board, and a stamped approval is a business decision. Unstamped (None) asks
    nothing beyond `approvals.decide`, which `ScopeAuthorizationService` still answers.

    An ERP write (`OWN_AUTHORITY_PREFIX`) is met only by a scope the caller holds
    on their own standing, never one held through a grant for a time: whoever decides it writes
    with their own the ERP user.
    """
    scope = request.required_scope
    if scope is None:
        return True
    if not context.has_scope(scope):
        return False
    return not (
        request.approval_type.startswith(OWN_AUTHORITY_PREFIX) and scope in context.delegated_scopes
    )


def permission_denied(
    *, action: str, resource_type: str, resource_id: str | None = None
) -> PermissionDeniedError:
    """The refusal every scope check here raises, so a caller sees one shape.
    Its sentence is shown to people as it is (a screen's 403 state), so it is
    Vietnamese, like the product (2026-10-27: "action not permitted" reached
    Sales staff twice on one page)."""
    return PermissionDeniedError(
        "Tài khoản của bạn chưa được cấp quyền cho việc này.",
        details={
            "action": action,
            "resource_type": resource_type,
            **({"resource_id": resource_id} if resource_id else {}),
        },
    )


@dataclass(frozen=True)
class ScopeAuthorizationService:
    """RBAC via scopes resolved from roles at context-build time.

    ABAC refinements (ownership, department, classification) layer on top as
    domain policy objects in each bounded context; this service is the baseline
    route/tool gate.
    """

    admin_role: str = PLATFORM_ADMIN_ROLE

    async def require(
        self,
        *,
        context: AccessContext,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
    ) -> None:
        if self.is_allowed(context, action):
            return
        raise permission_denied(action=action, resource_type=resource_type, resource_id=resource_id)

    def is_allowed(self, context: AccessContext, action: str) -> bool:
        if self.admin_role in context.roles:
            return True
        return action in context.scopes


class ScopeCheck(Protocol):
    """A scope asked without raising: `ScopeAuthorizationService.is_allowed`,
    as a context's own port onto it hands it on."""

    def is_allowed(self, context: AccessContext, action: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class ApprovalAudience:
    """The caller, as deciding an approval and seeing it both read them
    (ADR 0004-approval-decider-stamped-as-required-scope).

    One rule for the write and the reads: `may_decide` is the two checks
    `ApproveAndResumeService.decide` runs, and `may_see` is who a request is
    listed and served to. A stamped request (`required_scope`) is seen only by
    someone who may decide it and by its requester; to everyone else it is
    absent, the same answer as a request that never existed. An unstamped one
    is seen by every member who may read the inbox, as before. The repository's
    SQL filter is `may_see` in another language; `test_approval_visibility.py`
    holds the two together.
    """

    context: AccessContext
    # `approvals.decide` as `ScopeAuthorizationService` answers it, so the
    # admin rule applies here exactly as it does to the decision; the stamp
    # does not take that rule (`holds_stamped_scope`).
    holds_decide: bool

    @classmethod
    def of(cls, context: AccessContext, authorization: ScopeCheck) -> ApprovalAudience:
        return cls(
            context=context, holds_decide=authorization.is_allowed(context, APPROVALS_DECIDE)
        )

    def may_decide(self, request: ApprovalRequest) -> bool:
        return self.holds_decide and holds_stamped_scope(self.context, request)

    def may_see(self, request: ApprovalRequest) -> bool:
        # Holding the stamp shows it, however it is held: the repository's
        # SQL asks the scope alone. An ERP write a grant lends the stamp of
        # is seen and locked (`may_decide`), not hidden.
        return (
            request.required_scope is None
            or request.requested_by.value == self.context.principal_id
            or (self.holds_decide and self.context.has_scope(request.required_scope))
        )
