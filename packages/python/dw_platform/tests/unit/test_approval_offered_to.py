"""Whom a decision is put in front of: one answer for
"Việc của tôi" and a chat's decision block, the checks the decision itself
runs, and never the request's own makers."""

from __future__ import annotations

import dataclasses
import uuid
from datetime import UTC, datetime

import pytest

from dw_kernel.ids import TenantId, UserId, WorkspaceId
from dw_platform.application.access_context import AccessContext
from dw_platform.application.approval_deciders import offered_to
from dw_platform.application.authorization import ApprovalAudience, ScopeAuthorizationService
from dw_platform.domain.approval import ApprovalRequest, ApprovalStatus

pytestmark = pytest.mark.unit

TENANT, WS = uuid.UUID(int=1), uuid.UUID(int=2)
ME, OTHER = uuid.UUID(int=0xA1), uuid.UUID(int=0xB2)


def _audience(*scopes: str) -> ApprovalAudience:
    context = AccessContext(
        tenant_id=TENANT,
        workspace_id=WS,
        principal_id=ME,
        roles=frozenset(),
        scopes=frozenset(scopes),
        plan_id="professional",
    )
    return ApprovalAudience.of(context, ScopeAuthorizationService())


def _request(
    *,
    requested_by: uuid.UUID = OTHER,
    makers: list[uuid.UUID] | None = None,
    required_scope: str | None = "sales.quote.approve",
    status: ApprovalStatus = ApprovalStatus.PENDING,
) -> ApprovalRequest:
    return ApprovalRequest(
        id=uuid.uuid4(),
        tenant_id=TenantId(TENANT),
        workspace_id=WorkspaceId(WS),
        approval_type="sales.quote",
        requested_by=UserId(requested_by),
        reason="Báo giá chờ duyệt",
        payload={"makers": [str(m) for m in (makers or [requested_by])]},
        required_scope=required_scope,
        status=status,
        created_at=datetime(2026, 11, 28, tzinfo=UTC),
    )


DECIDER = ("approvals.decide", "sales.quote.approve")


def test_a_pending_request_the_caller_may_decide_and_did_not_make_is_offered() -> None:
    assert offered_to(_audience(*DECIDER), _request())


def test_the_requester_is_never_offered_their_own_request() -> None:
    assert not offered_to(_audience(*DECIDER), _request(requested_by=ME))


def test_nor_is_anyone_the_raiser_named_as_a_maker() -> None:
    assert not offered_to(_audience(*DECIDER), _request(makers=[OTHER, ME]))


def test_an_unreadable_makers_list_offers_it_to_no_requester() -> None:
    request = dataclasses.replace(_request(requested_by=ME), payload={})
    assert not offered_to(_audience(*DECIDER), request)


@pytest.mark.parametrize(
    "scopes",
    [("approvals.decide",), ("sales.quote.approve",), ()],
    ids=["no-stamp", "no-decide", "none"],
)
def test_without_both_scopes_the_decision_checks_nothing_is_offered(
    scopes: tuple[str, ...],
) -> None:
    assert not offered_to(_audience(*scopes), _request())


@pytest.mark.parametrize("status", [s for s in ApprovalStatus if s is not ApprovalStatus.PENDING])
def test_a_request_already_decided_or_withdrawn_is_not_offered(status: ApprovalStatus) -> None:
    assert not offered_to(_audience(*DECIDER), _request(status=status))
