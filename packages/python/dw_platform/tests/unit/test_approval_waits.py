"""Whom a pending approval waits on: its deciders, or the
nominee alone while they may still decide it, counted per person for a head's
workload. One answer with the reminder lane's first reminder."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from dw_kernel.ids import TenantId, UserId, WorkspaceId
from dw_platform.application.approval_deciders import waiting_on, waits_per_person
from dw_platform.domain.approval import APPROVALS_DECIDE, ApprovalRequest

pytestmark = pytest.mark.unit

TENANT, WS = uuid.UUID(int=1), uuid.UUID(int=2)
MAKER, HEAD, DEPUTY, OWNER = (uuid.UUID(int=n) for n in (0xA1, 0xB2, 0xC3, 0xD4))
STAMP = "sales.quote.approve"


class Holders:
    """The holders of each scope, and how often each was asked."""

    def __init__(self, held: dict[str, list[uuid.UUID]]) -> None:
        self.held = held
        self.asked: list[frozenset[str]] = []

    async def holding(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, scopes: frozenset[str]
    ) -> list[uuid.UUID]:
        self.asked.append(scopes)
        return sorted({p for s in scopes for p in self.held.get(s, [])})


HELD = {APPROVALS_DECIDE: [MAKER, HEAD, DEPUTY], STAMP: [MAKER, HEAD, DEPUTY]}


def _request(*, nominee: uuid.UUID | None = None) -> ApprovalRequest:
    return ApprovalRequest(
        id=uuid.uuid4(),
        tenant_id=TenantId(TENANT),
        workspace_id=WorkspaceId(WS),
        approval_type="sales.quote",
        requested_by=UserId(MAKER),
        reason="Báo giá chờ duyệt",
        payload={"makers": [str(MAKER)]},
        required_scope=STAMP,
        nominee_id=nominee,
        created_at=datetime(2026, 11, 28, tzinfo=UTC),
    )


async def test_each_decider_but_the_maker_has_it_waiting() -> None:
    counts = await waits_per_person(Holders(HELD), [_request(), _request()])

    assert counts == {HEAD: 2, DEPUTY: 2}


async def test_a_nominee_who_may_decide_has_it_alone() -> None:
    counts = await waits_per_person(Holders(HELD), [_request(nominee=DEPUTY), _request()])

    assert counts == {HEAD: 1, DEPUTY: 2}


async def test_a_nominee_who_no_longer_may_decide_leaves_it_with_every_decider() -> None:
    request = _request(nominee=OWNER)

    assert waiting_on(request, [HEAD, DEPUTY]) == [HEAD, DEPUTY]
    assert await waits_per_person(Holders(HELD), [request]) == {HEAD: 1, DEPUTY: 1}


async def test_nobody_who_may_decide_counts_it_against_nobody() -> None:
    assert await waits_per_person(Holders({APPROVALS_DECIDE: [HEAD]}), [_request()]) == {}


async def test_holders_are_asked_once_per_scope_set() -> None:
    holders = Holders(HELD)

    await waits_per_person(holders, [_request() for _ in range(5)])

    assert len(holders.asked) == 2
