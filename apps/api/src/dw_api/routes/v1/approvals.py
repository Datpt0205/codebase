"""Approvals API: inbox + decisions (decision resumes the paused run).

The inbox and a single request are filtered by the caller's `ApprovalAudience`
in the repository (ADR 0004-approval-decider-stamped-as-required-scope, amendment 2026-10-07): a
stamped request is served only to who may decide it and to its requester, and is not found by anyone
else.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from dw_agent_runtime.approval_flow import ApproveAndResumeService
from dw_api.bootstrap import ApiContainer
from dw_api.dependencies.auth import RequireAccessContext
from dw_api.dependencies.idempotency import RequireIdempotency
from dw_api.dependencies.services import RequireContainer
from dw_kernel.errors import InfrastructureError, NotFoundError
from dw_kernel.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, Page, PageQuery, page_request
from dw_platform.application.access_context import AccessContext
from dw_platform.application.approval_handover import ApprovalHandover, HandoverRefusal
from dw_platform.application.authorization import ApprovalAudience, ScopeAuthorizationService
from dw_platform.domain.approval import ApprovalRequest


class ApprovalView(BaseModel):
    id: uuid.UUID
    approval_type: str
    reason: str
    status: str
    run_id: uuid.UUID | None
    payload: dict[str, Any]
    created_at: datetime | None
    decided_at: datetime | None
    # The server refuses a blank comment for a strict type; without this the
    # form would have to keep its own copy of the prefix list.
    requires_comment: bool
    # The scope a decider must hold besides `approvals.decide`, stamped when the
    # request was raised (ADR 0004-approval-decider-stamped-as-required-scope). Shown as the reason
    # when `can_decide` is false; the page never compares it with the session's scopes itself.
    required_scope: str | None
    # Whether the caller's scopes let them decide this request, by the same
    # checks `ApproveAndResumeService.decide` runs (`may_decide`). Computed here
    # because the session's `hasScope` lets `platform_admin` pass any scope and
    # a stamped scope is not passed by that role.
    can_decide: bool
    # Whether the caller raised this request. Withdrawing your own needs no
    # scope at all, and the page cannot tell which requests are the viewer's
    # without it; a boolean, so no other member's id reaches the browser.
    requested_by_me: bool
    # Whether this type's separation of duties refuses the caller either
    # decision because they made what is decided (the requester or a maker the
    # raiser named), by the check `decide` makes (`refuses_as_maker`). The
    # page locks both buttons on it and says why.
    refused_as_maker: bool
    # Whose turn it is, by name: who it was handed to, or
    # None. Never their id; any holder may still decide.
    nominee_name: str | None
    # Whether it was handed to the caller.
    nominated_to_me: bool
    # Why the caller may not hand it to a colleague, or None when they may
    # (`ApprovalHandover.refusal`, what `POST .../nominate` enforces).
    hand_over_refusal: HandoverRefusal | None


def _view(
    request: ApprovalRequest,
    context: AccessContext,
    approval_flow: ApproveAndResumeService,
    authorization: ScopeAuthorizationService,
    handover: ApprovalHandover | None = None,
    names: Mapping[uuid.UUID, str] | None = None,
) -> ApprovalView:
    nominee = request.nominee_id
    return ApprovalView(
        id=request.id,
        approval_type=request.approval_type,
        reason=request.reason,
        status=request.status.value,
        run_id=request.run_id,
        payload=dict(request.payload),
        created_at=request.created_at,
        decided_at=request.decided_at,
        requires_comment=approval_flow.is_strict(request.approval_type),
        required_scope=request.required_scope,
        can_decide=approval_flow.may_decide(request, context, authorization),
        requested_by_me=request.requested_by.value == context.principal_id,
        refused_as_maker=approval_flow.refuses_as_maker(request, context),
        nominee_name=None if nominee is None else (names or {}).get(nominee, "?"),
        nominated_to_me=nominee is not None and nominee == context.principal_id,
        hand_over_refusal=(
            HandoverRefusal.NOT_A_DECIDER
            if handover is None
            else handover.refusal(request, context, authorization)
        ),
    )


async def _nominee_names(
    handover: ApprovalHandover | None, requests: Iterable[ApprovalRequest]
) -> Mapping[uuid.UUID, str]:
    if handover is None:
        return {}
    named = list(dict.fromkeys(r.nominee_id for r in requests if r.nominee_id is not None))
    return await handover.names(named)


_ReasonKey = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-z0-9_:.-]+$")]
_Reason = Annotated[str, Field(min_length=1, max_length=1000, pattern=r"\S")]


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    approve: bool
    comment: str = Field(default="", max_length=2000)
    approved_action_ids: list[str] | None = None
    # A reason per item the approval names (a quote's blocking price
    # findings, by finding key); the approval type's guard says which.
    reasons: dict[_ReasonKey, _Reason] = Field(default_factory=dict, max_length=100)
    # The version of the subject the decider was shown; the type's guard
    # refuses a decision on a version the subject has since left behind.
    subject_version: int | None = Field(default=None, ge=1)


class NominationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # A member who may decide it too: one of `GET .../candidates`.
    nominee_id: uuid.UUID


class ApprovalCandidateView(BaseModel):
    """A colleague the approval may be handed to."""

    user_id: uuid.UUID
    name: str


class ApprovalNoticeView(BaseModel):
    """One person the `approval_followups` lane told of this approval: by name, never by id."""

    stage: Literal["remind", "escalate"]
    recipient_name: str
    told_at: datetime


router = APIRouter(prefix="/approvals", tags=["approvals"])


_Limit = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)]
_Cursor = Annotated[str | None, Query(description="Opaque cursor from a previous page.")]


@router.get("", response_model=Page[ApprovalView])
async def list_pending(
    context: RequireAccessContext,
    container: RequireContainer,
    limit: _Limit = DEFAULT_PAGE_SIZE,
    cursor: _Cursor = None,
) -> Page[ApprovalView]:
    return await _page(context, container, "pending", limit=limit, cursor=cursor)


# What was decided lately, the last one first ("Quyết định gần đây", spec
# NT-03): under the audience of the inbox, so nobody reads here a request they
# were never shown while it waited.
@router.get("/decided", response_model=Page[ApprovalView])
async def list_decided(
    context: RequireAccessContext,
    container: RequireContainer,
    limit: _Limit = DEFAULT_PAGE_SIZE,
    cursor: _Cursor = None,
) -> Page[ApprovalView]:
    return await _page(context, container, "decided", limit=limit, cursor=cursor)


async def _page(
    context: AccessContext,
    container: ApiContainer,
    which: Literal["pending", "decided"],
    *,
    limit: int,
    cursor: str | None,
) -> Page[ApprovalView]:
    if container.uow_factory is None or container.approval_flow is None:
        raise InfrastructureError("database is not configured")
    await container.authorization.require(
        context=context, action="approvals.read", resource_type="approval_request"
    )
    # The workspace is in the fingerprint as the tenant is: a cursor taken in
    # one workspace is refused in another rather than answered from its window.
    request = page_request(
        limit=limit,
        cursor=cursor,
        query=PageQuery(
            key=f"approvals.{which}",
            filters={"tenant": context.tenant_id, "workspace": context.workspace_id},
        ),
    )
    approval_flow = container.approval_flow
    authorization = container.authorization
    audience = ApprovalAudience.of(context, authorization)
    async with container.uow_factory(context) as uow:
        read = uow.approvals.list_pending if which == "pending" else uow.approvals.list_decided
        page = await read(request, workspace_id=context.workspace_id, audience=audience)
    handover = container.approval_handover
    names = await _nominee_names(handover, page.items)
    return page.map_items(
        lambda p: _view(p, context, approval_flow, authorization, handover, names)
    )


@router.get("/{approval_id}", response_model=ApprovalView)
async def get_approval(
    approval_id: uuid.UUID, context: RequireAccessContext, container: RequireContainer
) -> ApprovalView:
    if container.uow_factory is None or container.approval_flow is None:
        raise InfrastructureError("database is not configured")
    await container.authorization.require(
        context=context,
        action="approvals.read",
        resource_type="approval_request",
        resource_id=str(approval_id),
    )
    audience = ApprovalAudience.of(context, container.authorization)
    async with container.uow_factory(context) as uow:
        request = await uow.approvals.get(
            approval_id, workspace_id=context.workspace_id, audience=audience
        )
    # Another workspace's request, or a stamped one the caller may neither
    # decide nor asked for, is the same answer as one that never existed.
    if request is None:
        raise NotFoundError("Không tìm thấy yêu cầu duyệt này.")
    handover = container.approval_handover
    return _view(
        request,
        context,
        container.approval_flow,
        container.authorization,
        handover,
        await _nominee_names(handover, [request]),
    )


# Whom the caller may hand this approval to: the members
# who may decide it, by name, never its requester or makers. Asked by who may
# hand it over only; anyone else is refused as `nominate` refuses them.
@router.get("/{approval_id}/candidates", response_model=list[ApprovalCandidateView])
async def approval_candidates(
    approval_id: uuid.UUID, context: RequireAccessContext, container: RequireContainer
) -> list[ApprovalCandidateView]:
    if container.approval_handover is None:
        raise InfrastructureError("approval flow is not configured")
    await container.authorization.require(
        context=context,
        action="approvals.read",
        resource_type="approval_request",
        resource_id=str(approval_id),
    )
    found = await container.approval_handover.candidates(
        approval_id, context, container.authorization
    )
    return [ApprovalCandidateView(user_id=c.user_id, name=c.name) for c in found]


# Hand the approval to a colleague who may decide it too.
# Names whose turn it is; any holder may still decide. Naming the current
# nominee again changes nothing, so a retry needs no `Idempotency-Key`.
@router.post("/{approval_id}/nominate", response_model=ApprovalView)
async def nominate(
    approval_id: uuid.UUID,
    body: NominationRequest,
    context: RequireAccessContext,
    container: RequireContainer,
) -> ApprovalView:
    handover = container.approval_handover
    if handover is None or container.approval_flow is None:
        raise InfrastructureError("approval flow is not configured")
    await container.authorization.require(
        context=context,
        action="approvals.read",
        resource_type="approval_request",
        resource_id=str(approval_id),
    )
    request = await handover.nominate(
        approval_id, body.nominee_id, context, container.authorization
    )
    return _view(
        request,
        context,
        container.approval_flow,
        container.authorization,
        handover,
        await _nominee_names(handover, [request]),
    )


# Who was reminded of this approval, and who it was taken up to. Read by whoever may read the
# approval itself, under the same
# audience: an approval the caller may not see has no notices either.
@router.get("/{approval_id}/notices", response_model=list[ApprovalNoticeView])
async def approval_notices(
    approval_id: uuid.UUID, context: RequireAccessContext, container: RequireContainer
) -> list[ApprovalNoticeView]:
    if container.uow_factory is None or container.approval_notices is None:
        raise InfrastructureError("database is not configured")
    await container.authorization.require(
        context=context,
        action="approvals.read",
        resource_type="approval_request",
        resource_id=str(approval_id),
    )
    audience = ApprovalAudience.of(context, container.authorization)
    async with container.uow_factory(context) as uow:
        request = await uow.approvals.get(
            approval_id, workspace_id=context.workspace_id, audience=audience
        )
    if request is None:
        raise NotFoundError("Không tìm thấy yêu cầu duyệt này.")
    told = await container.approval_notices.told(
        context.tenant_id, context.workspace_id, approval_id
    )
    return [
        ApprovalNoticeView(
            stage=notice.stage.value, recipient_name=notice.recipient_name, told_at=notice.told_at
        )
        for notice in told
    ]


# A decision resumes a checkpointed run, and the run is where the side effects
# are — so a retry after a timeout is the one request on this router that must
# never be executed twice. `Idempotency-Key` is honoured here (optional; see
# README), and on nothing else in this module: the two GETs are reads.
@router.post("/{approval_id}/decisions", response_model=ApprovalView)
async def decide(
    approval_id: uuid.UUID,
    body: DecisionRequest,
    context: RequireAccessContext,
    container: RequireContainer,
    idempotency: RequireIdempotency,
) -> ApprovalView:
    if container.approval_flow is None:
        raise InfrastructureError("approval flow is not configured")
    request = await container.approval_flow.decide(
        approval_id=approval_id,
        approve=body.approve,
        comment=body.comment,
        context=context,
        authorization=container.authorization,
        approved_action_ids=body.approved_action_ids,
        reasons=body.reasons,
        subject_version=body.subject_version,
    )
    handover = container.approval_handover
    return await idempotency.record(
        _view(
            request,
            context,
            container.approval_flow,
            container.authorization,
            handover,
            await _nominee_names(handover, [request]),
        )
    )
