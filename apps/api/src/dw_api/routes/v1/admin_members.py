"""Org Admin membership management: /api/v1/admin/members and /admin/invitations.

Grant and revoke a person's access to a workspace of the caller's tenant; list
everyone in the tenant with their roles per workspace; replace a person's roles
in several workspaces at once; invite someone who has never signed in. The
handlers own every rule (scope, tenant RLS, no privilege escalation, audit,
administrative roles kept, support staff refused); the route only shapes the
request and lets a domain error map to its status.

Refusals the web branches on: 409 with `details.reason_code`
`member_email_exists_in_tenant` or `support_staff_not_member`; 404 for a person
or workspace outside the tenant, or an unknown role (`details.roles`); 403 for
an administrative role asked by a non-Platform-Admin.

`/api/v1/admin/member-grants`: a permission set given to a
member of the caller's workspace for a time while someone is away; list, give,
revoke. 409 `details.rule` when separation of duties refuses it, 404 for
someone not a member here, 422 for a window past 90 days or already over.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from dw_api.bootstrap import ApiContainer
from dw_api.dependencies.auth import RequireAccessContext
from dw_api.dependencies.idempotency import RequireIdempotency
from dw_api.dependencies.services import RequireContainer
from dw_kernel.errors import InfrastructureError
from dw_platform.application.cache import membership_cache_pattern
from dw_platform.application.membership_admin import GrantMembership, RevokeMembership
from dw_platform.application.membership_grants import (
    GrantForATime,
    MembershipGrantsService,
    MembershipGrantView,
    PersonRef,
)
from dw_platform.application.tenant_members import (
    InviteMember,
    SetMemberships,
    TenantMember,
    TenantMembersService,
    WorkspaceRoles,
)

router = APIRouter(prefix="/admin/members", tags=["admin"])
invitations_router = APIRouter(prefix="/admin/invitations", tags=["admin"])
grants_router = APIRouter(prefix="/admin/member-grants", tags=["admin"])


class GrantMemberRequest(BaseModel):
    email: str
    workspace_id: UUID
    role_keys: list[str] = Field(min_length=1)
    department: str = "general"


class MemberRefView(BaseModel):
    user_id: UUID
    email: str | None
    display_name: str


# Both routes below honour `Idempotency-Key` (optional; see README). Granting
# and revoking access are the mutations on this API whose duplicate is a
# security event rather than a nuisance: each one writes an audit record and
# invalidates every cached AccessContext in the workspace, so a client that
# retried a timed-out call used to leave a second "who granted what" entry
# behind with nothing to tie the two together.
@router.post("", response_model=MemberRefView, status_code=201)
async def grant_member(
    body: GrantMemberRequest,
    context: RequireAccessContext,
    container: RequireContainer,
    idempotency: RequireIdempotency,
) -> MemberRefView:
    if container.grant_membership is None:
        raise InfrastructureError("database is not configured")
    ref = await container.grant_membership.handle(
        context,
        GrantMembership(
            email=body.email,
            workspace_id=body.workspace_id,
            role_keys=frozenset(body.role_keys),
            department=body.department,
        ),
    )
    # The grant changed this workspace's roles → drop its cached AccessContexts so
    # the new access takes effect at once, not after the TTL.
    if container.cache is not None:
        await container.cache.delete_pattern(
            membership_cache_pattern(context.tenant_id, body.workspace_id)
        )
    return await idempotency.record(
        MemberRefView(user_id=ref.user_id, email=ref.email, display_name=ref.display_name),
        status_code=201,
    )


@router.delete("/{user_id}", status_code=204)
async def revoke_member(
    user_id: UUID,
    workspace_id: UUID,
    context: RequireAccessContext,
    container: RequireContainer,
    idempotency: RequireIdempotency,
) -> None:
    if container.revoke_membership is None:
        raise InfrastructureError("database is not configured")
    await container.revoke_membership.handle(
        context, RevokeMembership(user_id=user_id, workspace_id=workspace_id)
    )
    if container.cache is not None:
        await container.cache.delete_pattern(
            membership_cache_pattern(context.tenant_id, workspace_id)
        )
    await idempotency.record_no_content()


class MemberWorkspaceView(BaseModel):
    workspace_id: UUID
    workspace_name: str
    role_keys: list[str]


class TenantMemberView(BaseModel):
    user_id: UUID
    display_name: str
    email: str | None
    # `invited` until the person's first sign-in, then `active`.
    status: str
    memberships: list[MemberWorkspaceView]


class MemberMembershipsView(BaseModel):
    """A person's memberships in this tenant after a change; empty when none is left."""

    user_id: UUID
    memberships: list[MemberWorkspaceView]


class WorkspaceRolesBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: UUID
    role_keys: list[str]


class SetMembershipsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memberships: list[WorkspaceRolesBody]


class InviteMemberRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=4, max_length=120)
    email: str = Field(min_length=3, max_length=320)
    memberships: list[WorkspaceRolesBody] = Field(min_length=1)


def _members(container: ApiContainer) -> TenantMembersService:
    if container.tenant_members is None:
        raise InfrastructureError("database is not configured")
    return container.tenant_members


def _member_view(member: TenantMember) -> TenantMemberView:
    return TenantMemberView(
        user_id=member.user_id,
        display_name=member.display_name,
        email=member.email,
        status=member.status,
        memberships=[
            MemberWorkspaceView(
                workspace_id=m.workspace_id,
                workspace_name=m.workspace_name,
                role_keys=list(m.role_keys),
            )
            for m in member.memberships
        ],
    )


def _rows(body: list[WorkspaceRolesBody]) -> tuple[WorkspaceRoles, ...]:
    return tuple(
        WorkspaceRoles(workspace_id=row.workspace_id, role_keys=frozenset(row.role_keys))
        for row in body
    )


async def _drop_cached_contexts(
    container: ApiContainer, tenant_id: UUID, workspace_ids: list[UUID]
) -> None:
    if container.cache is not None:
        for workspace_id in workspace_ids:
            await container.cache.delete_pattern(membership_cache_pattern(tenant_id, workspace_id))


@router.get("", response_model=list[TenantMemberView])
async def list_members(
    context: RequireAccessContext, container: RequireContainer
) -> list[TenantMemberView]:
    """Everyone in the caller's tenant, by name (Vietnamese collation), with
    their roles in each workspace."""
    return [_member_view(m) for m in await _members(container).list_members(context)]


@router.put("/{user_id}/memberships", response_model=MemberMembershipsView)
async def set_memberships(
    user_id: UUID,
    body: SetMembershipsRequest,
    context: RequireAccessContext,
    container: RequireContainer,
    idempotency: RequireIdempotency,
) -> MemberMembershipsView:
    """Replace the person's non-administrative roles, workspace by workspace,
    in one transaction. A workspace in the body without a membership gets one;
    one left out keeps only its administrative roles, and goes without any.
    Answers the person's memberships as they now are (empty: none left)."""
    service = _members(container)
    changes = await service.set_memberships(
        context, SetMemberships(user_id=user_id, memberships=_rows(body.memberships))
    )
    await _drop_cached_contexts(container, context.tenant_id, [c.workspace_id for c in changes])
    now = [m for m in await service.list_members(context) if m.user_id == user_id]
    return await idempotency.record(
        MemberMembershipsView(
            user_id=user_id,
            memberships=_member_view(now[0]).memberships if now else [],
        )
    )


@invitations_router.post("", response_model=MemberRefView, status_code=201)
async def invite_member(
    body: InviteMemberRequest,
    context: RequireAccessContext,
    container: RequireContainer,
    idempotency: RequireIdempotency,
) -> MemberRefView:
    """Create the person (no sign-in yet) and their memberships. No email is
    sent: the admin tells the person, who then signs in with that email."""
    ref = await _members(container).invite(
        context,
        InviteMember(
            display_name=body.display_name, email=body.email, memberships=_rows(body.memberships)
        ),
    )
    await _drop_cached_contexts(
        container, context.tenant_id, [row.workspace_id for row in body.memberships]
    )
    return await idempotency.record(
        MemberRefView(user_id=ref.user_id, email=ref.email, display_name=ref.display_name),
        status_code=201,
    )


# ---- permission sets for a time ---------------------------


class GrantPersonView(BaseModel):
    user_id: UUID
    display_name: str


class MemberGrantView(BaseModel):
    id: UUID
    grantee: GrantPersonView
    permission_set_key: str
    permission_set_name: str
    valid_from: datetime
    valid_until: datetime
    # The person away, for the screen and the audit; grants nothing.
    on_behalf_of: GrantPersonView | None
    reason: str
    granted_by: GrantPersonView | None
    created_at: datetime
    revoked_at: datetime | None
    # At the server's time: not begun, in force, over, or revoked.
    state: Literal["upcoming", "active", "ended", "revoked"]


class GrantForATimeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    permission_set_key: str = Field(min_length=1, max_length=200)
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    reason: str = Field(min_length=1, max_length=500)
    on_behalf_of: UUID | None = None


class GrantRefView(BaseModel):
    id: UUID


def _grants(container: ApiContainer) -> MembershipGrantsService:
    if container.membership_grants is None:
        raise InfrastructureError("database is not configured")
    return container.membership_grants


def _grant_person(person: PersonRef | None) -> GrantPersonView | None:
    if person is None:
        return None
    return GrantPersonView(user_id=person.user_id, display_name=person.display_name)


def _grant_view(view: MembershipGrantView) -> MemberGrantView:
    grant = view.grant
    return MemberGrantView(
        id=grant.id,
        grantee=GrantPersonView(
            user_id=grant.grantee.user_id, display_name=grant.grantee.display_name
        ),
        permission_set_key=grant.permission_set_key,
        permission_set_name=grant.permission_set_name,
        valid_from=grant.window.valid_from,
        valid_until=grant.window.valid_until,
        on_behalf_of=_grant_person(grant.on_behalf_of),
        reason=grant.reason,
        granted_by=_grant_person(grant.granted_by),
        created_at=grant.created_at,
        revoked_at=grant.revoked_at,
        state=view.state,
    )


@grants_router.get("", response_model=list[MemberGrantView])
async def list_member_grants(
    context: RequireAccessContext, container: RequireContainer
) -> list[MemberGrantView]:
    """Every grant of the caller's workspace, newest first."""
    return [_grant_view(view) for view in await _grants(container).list_grants(context)]


@grants_router.post("", response_model=GrantRefView, status_code=201)
async def grant_for_a_time(
    body: GrantForATimeRequest,
    context: RequireAccessContext,
    container: RequireContainer,
    idempotency: RequireIdempotency,
) -> GrantRefView:
    grant_id = await _grants(container).grant(
        context,
        GrantForATime(
            user_id=body.user_id,
            permission_set_key=body.permission_set_key,
            valid_from=body.valid_from,
            valid_until=body.valid_until,
            reason=body.reason,
            on_behalf_of=body.on_behalf_of,
        ),
    )
    # The grantee's scopes change when it begins: drop the workspace's cached
    # AccessContexts now; the TTL bounds how late a later start is seen.
    await _drop_cached_contexts(container, context.tenant_id, [context.workspace_id])
    return await idempotency.record(GrantRefView(id=grant_id), status_code=201)


@grants_router.post("/{grant_id}/revoke", status_code=204)
async def revoke_member_grant(
    grant_id: UUID,
    context: RequireAccessContext,
    container: RequireContainer,
    idempotency: RequireIdempotency,
) -> None:
    await _grants(container).revoke(context, grant_id)
    await _drop_cached_contexts(container, context.tenant_id, [context.workspace_id])
    await idempotency.record_no_content()
