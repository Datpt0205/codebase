"""Shared ticket 12: hand a pending approval to a colleague who may decide it
too, over the real `ApproveAndResumeService` and in-memory approval rows.

Rina raised a stamped approval; Khoa and Dung hold `approvals.decide` and
the stamp, Long holds `approvals.decide` only. Handing over names whose turn
it is and changes nobody's right to decide. PostgreSQL (another tenant, the
CHECK, the grant) is `dw_platform`'s `test_approval_handover_db.py`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

import pytest

from dw_agent_runtime.approval_flow import DeciderEligibility, ProposedDecision
from dw_agent_runtime.testing.memory_runtime import MemoryRuntime
from dw_kernel.errors import ConflictError, DomainError, NotFoundError, PermissionDeniedError
from dw_kernel.ids import TenantId, UserId, WorkspaceId
from dw_kernel.ports import UtcClock
from dw_platform.application.access_context import AccessContext
from dw_platform.application.approval_handover import (
    NOMINATED_ACTION,
    ApprovalHandover,
    Candidate,
    HandoverRefusal,
)
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.identity import MembershipAccess
from dw_platform.domain.approval import (
    APPROVALS_DECIDE,
    ApprovalDecision,
    ApprovalRequest,
    ApprovalStatus,
)

pytestmark = pytest.mark.unit

TENANT, WS, OTHER_WS = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
RINA, KHOA, DUNG, LONG = (uuid.uuid4() for _ in range(4))
STAMP = "probe.request.approve"
NOW = datetime(2026, 11, 28, 2, 0, tzinfo=UTC)
AUTHZ = ScopeAuthorizationService()


class Clock(UtcClock):
    def now(self) -> datetime:
        return NOW


class Ids:
    def new_uuid(self) -> uuid.UUID:
        return uuid.uuid4()


@dataclass
class Holders:
    """Membership scopes: Rina holds the stamp too, and still may not be
    handed her own request."""

    by_scope: dict[str, list[uuid.UUID]] = field(
        default_factory=lambda: {
            APPROVALS_DECIDE: [RINA, KHOA, DUNG, LONG],
            STAMP: [RINA, KHOA, DUNG],
        }
    )
    asked: list[tuple[uuid.UUID, uuid.UUID]] = field(default_factory=list)

    async def holding(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, scopes: frozenset[str]
    ) -> list[uuid.UUID]:
        self.asked.append((tenant_id, workspace_id))
        found: list[uuid.UUID] = []
        for scope in sorted(scopes):
            found += [p for p in self.by_scope.get(scope, []) if p not in found]
        return found


class Names:
    async def names(self, people: Collection[uuid.UUID]) -> Mapping[uuid.UUID, str]:
        known = {RINA: "Rina", KHOA: "Khoa", DUNG: "Dũng", LONG: "Long"}
        return {p: known[p] for p in people if p in known}


@dataclass(frozen=True)
class Delivered:
    by: uuid.UUID
    recipients: tuple[uuid.UUID, ...]
    source_key: str
    title: str
    body: str
    link: str | None


@dataclass
class Inbox:
    delivered: list[Delivered] = field(default_factory=list)

    async def deliver(
        self,
        context: AccessContext,
        *,
        recipients: Sequence[uuid.UUID],
        source_key: str,
        title: str,
        body: str,
        link: str | None,
    ) -> None:
        assert (context.tenant_id, context.workspace_id) == (TENANT, WS)
        self.delivered.append(
            Delivered(context.principal_id, tuple(recipients), source_key, title, body, link)
        )


class SubjectGuard:
    """A guard that reads the subject alone, and says so."""

    judges_subject_only: Literal[True] = True

    async def check(
        self, request: ApprovalRequest, decision: ProposedDecision, context: AccessContext
    ) -> None:
        return None


class PersonGuard:
    """A guard that may refuse the person deciding, as an ERP write's does."""

    async def check(
        self, request: ApprovalRequest, decision: ProposedDecision, context: AccessContext
    ) -> None:
        return None


@dataclass
class EligibleGuard:
    """A guard that judges the person and can say so for one of them, as
    the worker's case guard does: it refuses ``refused``, from
    the same rule its `check` runs."""

    refused: set[uuid.UUID] = field(default_factory=set)
    asked: list[AccessContext] = field(default_factory=list)

    def _require(self, person: AccessContext) -> None:
        if person.principal_id in self.refused:
            raise PermissionDeniedError("not this person's to decide")

    async def check(
        self, request: ApprovalRequest, decision: ProposedDecision, context: AccessContext
    ) -> None:
        self._require(context)

    async def eligible(self, request: ApprovalRequest, person: AccessContext) -> bool:
        self.asked.append(person)
        try:
            self._require(person)
        except PermissionDeniedError:
            return False
        return True


class SilentStamp:
    """A stamp signed for the decider that cannot say whom it would sign
    for, as an ERP write's (the decider's own the ERP user)."""

    async def stamp(
        self, request: ApprovalRequest, decision: ApprovalDecision, context: AccessContext
    ) -> Mapping[str, object]:
        return {}


@dataclass
class EligibleStamp(SilentStamp):
    refused: set[uuid.UUID] = field(default_factory=set)

    async def eligible(self, request: ApprovalRequest, person: AccessContext) -> bool:
        return person.principal_id not in self.refused


@dataclass
class Members:
    """Each member's access as sign-in builds it: Dũng is cleared
    `confidential`, so a guard can tell it is asked with his own. With
    ``gone``, nobody has a membership any more."""

    gone: bool = False
    looked_up: list[uuid.UUID] = field(default_factory=list)

    async def find_member_access(
        self, user_id: uuid.UUID, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> MembershipAccess | None:
        self.looked_up.append(user_id)
        if self.gone or workspace_id != WS:
            return None
        return MembershipAccess(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            principal_id=user_id,
            roles=frozenset({"approver"}),
            scopes=frozenset({APPROVALS_DECIDE, STAMP}),
            groups=frozenset(),
            clearance="confidential" if user_id == DUNG else "internal",
            plan_id="professional",
            feature_flags=frozenset(),
        )


@dataclass
class World:
    runtime: MemoryRuntime = field(
        default_factory=lambda: MemoryRuntime.build(clock=Clock(), ids=Ids())
    )
    holders: Holders = field(default_factory=Holders)
    inbox: Inbox = field(default_factory=Inbox)
    members: Members = field(default_factory=Members)

    def handover(self) -> ApprovalHandover:
        return ApprovalHandover(
            uow_factory=self.runtime.uow_factory,
            types=self.runtime.approval_flow,
            holders=self.holders,
            members=self.members,
            people=Names(),
            notices=self.inbox,
            clock=Clock(),
            ids=Ids(),
        )

    async def raised(
        self,
        *,
        approval_type: str = "probe.request",
        required_scope: str | None = STAMP,
        workspace: uuid.UUID = WS,
    ) -> ApprovalRequest:
        request = ApprovalRequest(
            id=uuid.uuid4(),
            tenant_id=TenantId(TENANT),
            workspace_id=WorkspaceId(workspace),
            approval_type=approval_type,
            requested_by=UserId(RINA),
            reason="Duyệt PR-0042 vật tư bảo trì",
            payload={"makers": []},
            required_scope=required_scope,
        )
        await self.runtime.approvals.add(request)
        return request


def person(principal: uuid.UUID, *scopes: str) -> AccessContext:
    return AccessContext(
        tenant_id=TENANT,
        workspace_id=WS,
        principal_id=principal,
        roles=frozenset({"approver"}),
        scopes=frozenset(scopes),
        plan_id="professional",
    )


KHOA_CTX = person(KHOA, APPROVALS_DECIDE, STAMP)
DUNG_CTX = person(DUNG, APPROVALS_DECIDE, STAMP)


async def test_a_decider_hands_it_to_a_colleague_who_is_told_and_it_is_audited() -> None:
    world = World()
    request = await world.raised()

    handed = await world.handover().nominate(request.id, DUNG, KHOA_CTX, AUTHZ)

    assert handed.nominee_id == DUNG
    assert world.runtime.approvals.rows[request.id].nominee_id == DUNG
    # The version a decider saw does not move: nobody's right changed.
    assert world.runtime.approvals.rows[request.id].version == 1
    (event,) = world.runtime.audit.events
    assert event.action == NOMINATED_ACTION
    assert event.actor_id == UserId(KHOA)
    assert event.resource_id == str(request.id)
    assert event.details == {"approval_type": "probe.request", "nominee_id": str(DUNG)}
    (told,) = world.inbox.delivered
    assert told.by == KHOA and told.recipients == (DUNG,)
    assert told.link == f"/approvals/{request.id}?workspace={WS}"
    assert "Khoa chuyển cho bạn quyết “Duyệt PR-0042 vật tư bảo trì”" in told.body
    assert (TENANT, WS) in world.holders.asked


async def test_naming_the_same_nominee_again_writes_and_tells_nothing() -> None:
    world = World()
    request = await world.raised()
    await world.handover().nominate(request.id, DUNG, KHOA_CTX, AUTHZ)

    await world.handover().nominate(request.id, DUNG, KHOA_CTX, AUTHZ)

    assert len(world.runtime.audit.events) == 1
    assert len(world.inbox.delivered) == 1


async def test_a_nominee_without_the_stamp_is_refused() -> None:
    world = World()
    request = await world.raised()

    with pytest.raises(DomainError) as refused:
        await world.handover().nominate(request.id, LONG, KHOA_CTX, AUTHZ)

    assert refused.value.details["rule"] == "nominee_cannot_decide"
    assert world.runtime.approvals.rows[request.id].nominee_id is None
    assert world.runtime.audit.events == [] and world.inbox.delivered == []


async def test_someone_outside_the_workspace_is_refused() -> None:
    world = World()
    request = await world.raised()

    with pytest.raises(DomainError):
        await world.handover().nominate(request.id, uuid.uuid4(), KHOA_CTX, AUTHZ)


async def test_the_requester_is_never_handed_her_own_request() -> None:
    """Rina holds the stamp; she still may not be the second person."""
    world = World()
    request = await world.raised()

    with pytest.raises(ConflictError) as refused:
        await world.handover().nominate(request.id, RINA, KHOA_CTX, AUTHZ)

    assert refused.value.details["rule"] == "separation_of_duties"
    assert world.runtime.approvals.rows[request.id].nominee_id is None


async def test_the_domain_refuses_the_requester_whoever_asks() -> None:
    request = await World().raised()

    with pytest.raises(ConflictError):
        request.nominate(RINA)
    assert request.nominee_id is None


async def test_who_may_not_decide_may_not_hand_over() -> None:
    world = World()
    request = await world.raised()
    long_ctx = person(LONG, APPROVALS_DECIDE)

    # Long holds `approvals.decide` and not the stamp: the request is not
    # even his to see.
    with pytest.raises(NotFoundError):
        await world.handover().nominate(request.id, DUNG, long_ctx, AUTHZ)
    unstamped = await world.raised(required_scope=None)
    viewer = person(LONG, "approvals.read")
    with pytest.raises(PermissionDeniedError):
        await world.handover().nominate(unstamped.id, DUNG, viewer, AUTHZ)
    assert world.runtime.approvals.rows[unstamped.id].nominee_id is None


async def test_the_nominee_may_pass_it_on() -> None:
    world = World()
    request = await world.raised()
    await world.handover().nominate(request.id, DUNG, KHOA_CTX, AUTHZ)

    await world.handover().nominate(request.id, KHOA, DUNG_CTX, AUTHZ)

    assert world.runtime.approvals.rows[request.id].nominee_id == KHOA
    last = world.runtime.audit.events[-1]
    assert last.details is not None
    assert last.details["previous_nominee_id"] == str(DUNG)


async def test_a_decided_approval_is_not_handed_over() -> None:
    world = World()
    request = await world.raised()
    request.status = ApprovalStatus.APPROVED

    with pytest.raises(ConflictError) as refused:
        await world.handover().nominate(request.id, DUNG, KHOA_CTX, AUTHZ)
    assert refused.value.details["rule"] == HandoverRefusal.DECIDED.value


async def test_another_workspace_s_approval_is_not_found() -> None:
    world = World()
    request = await world.raised(workspace=OTHER_WS)

    with pytest.raises(NotFoundError):
        await world.handover().nominate(request.id, DUNG, KHOA_CTX, AUTHZ)
    with pytest.raises(NotFoundError):
        await world.handover().candidates(request.id, KHOA_CTX, AUTHZ)


async def test_a_type_whose_guard_may_judge_the_person_is_refused_with_its_reason() -> None:
    world = World()
    flow = world.runtime.approval_flow
    flow.decision_guards["erp_write."] = PersonGuard()
    flow.decision_guards["probe."] = SubjectGuard()
    guarded = await world.raised(approval_type="erp_write.sales_order")
    subject_only = await world.raised(approval_type="probe.request")

    with pytest.raises(ConflictError) as refused:
        await world.handover().nominate(guarded.id, DUNG, KHOA_CTX, AUTHZ)
    assert refused.value.details["rule"] == HandoverRefusal.TYPE_NOT_HANDED_OVER.value
    assert world.runtime.approvals.rows[guarded.id].nominee_id is None
    with pytest.raises(ConflictError):
        await world.handover().candidates(guarded.id, KHOA_CTX, AUTHZ)

    await world.handover().nominate(subject_only.id, DUNG, KHOA_CTX, AUTHZ)
    assert world.runtime.approvals.rows[subject_only.id].nominee_id == DUNG


def test_hands_over_follows_the_longest_prefix_and_fails_closed() -> None:
    flow = World().runtime.approval_flow
    flow.decision_guards["sales."] = PersonGuard()
    flow.decision_guards["sales.layout"] = SubjectGuard()

    assert flow.hands_over("workflow.review")
    assert flow.hands_over("sales.layout")
    assert not flow.hands_over("sales.quote_approval")


async def test_the_candidates_are_who_may_decide_by_name() -> None:
    world = World()
    request = await world.raised()

    found = await world.handover().candidates(request.id, KHOA_CTX, AUTHZ)

    assert found == [Candidate(DUNG, "Dũng"), Candidate(KHOA, "Khoa")]


async def test_refusal_says_why_for_the_page() -> None:
    world = World()
    request = await world.raised()
    handover = world.handover()

    assert handover.refusal(request, KHOA_CTX, AUTHZ) is None
    assert (
        handover.refusal(request, person(LONG, "approvals.read"), AUTHZ)
        is HandoverRefusal.NOT_A_DECIDER
    )
    assert handover.refusal(request, person(RINA, "approvals.read"), AUTHZ) is HandoverRefusal.MAKER


async def test_a_maker_holding_the_right_may_not_pick_the_checker() -> None:
    """Rina raised it and holds `approvals.decide` and the stamp; Dũng is
    named as having made what is decided. Neither may choose who is reminded
    first: that is the maker picking the checker."""
    world = World()
    request = await world.raised()
    request.payload = {"makers": [str(DUNG)]}
    handover = world.handover()
    rina_ctx = person(RINA, APPROVALS_DECIDE, STAMP)

    for maker in (rina_ctx, DUNG_CTX):
        assert handover.refusal(request, maker, AUTHZ) is HandoverRefusal.MAKER
        with pytest.raises(ConflictError) as refused:
            await handover.nominate(request.id, KHOA, maker, AUTHZ)
        assert refused.value.details["rule"] == HandoverRefusal.MAKER.value
        with pytest.raises(ConflictError):
            await handover.candidates(request.id, maker, AUTHZ)

    assert world.runtime.approvals.rows[request.id].nominee_id is None
    assert world.runtime.audit.events == [] and world.inbox.delivered == []
    await handover.nominate(request.id, KHOA, person(KHOA, APPROVALS_DECIDE, STAMP), AUTHZ)
    assert world.runtime.approvals.rows[request.id].nominee_id == KHOA


async def test_any_holder_still_decides_after_a_nomination() -> None:
    """The nominee is whose turn it is, never a lock: Khoa handed it to
    Dũng, and Khoa decides it anyway."""
    world = World()
    request = await world.raised()
    await world.handover().nominate(request.id, DUNG, KHOA_CTX, AUTHZ)

    decided = await world.runtime.approval_flow.decide(
        approval_id=request.id,
        approve=True,
        comment="",
        context=KHOA_CTX,
        authorization=AUTHZ,
    )

    assert decided.status is ApprovalStatus.APPROVED
    (decision,) = world.runtime.approvals.decisions
    assert decision.decided_by == UserId(KHOA)
    with pytest.raises(ConflictError):
        await world.handover().nominate(request.id, KHOA, DUNG_CTX, AUTHZ)


async def test_a_nominee_who_lost_the_right_may_still_pass_the_turn_on() -> None:
    world = World()
    request = await world.raised(required_scope=None)
    await world.handover().nominate(request.id, DUNG, KHOA_CTX, AUTHZ)
    dung_now = person(DUNG, "approvals.read")

    await world.handover().nominate(request.id, KHOA, dung_now, AUTHZ)

    assert world.runtime.approvals.rows[request.id].nominee_id == KHOA


# ------------------------------------------ shared ticket 37: whom a guard admits --


async def test_a_type_whose_guard_answers_for_a_person_goes_only_to_whom_it_admits() -> None:
    """The worker's case guard judges the decider (the case must be theirs to see,
    the capability theirs); it says so for one person, so the approval is
    handed over, to Khoa and never to Dũng, whom it refuses (422
    `nominee_cannot_decide`)."""
    world = World()
    guard = EligibleGuard(refused={DUNG})
    world.runtime.approval_flow.decision_guards["sales."] = guard
    request = await world.raised(approval_type="sales.quote_approval")
    handover = world.handover()

    assert handover.refusal(request, KHOA_CTX, AUTHZ) is None
    assert await handover.candidates(request.id, KHOA_CTX, AUTHZ) == [Candidate(KHOA, "Khoa")]
    with pytest.raises(DomainError) as refused:
        await handover.nominate(request.id, DUNG, KHOA_CTX, AUTHZ)
    assert refused.value.details["rule"] == "nominee_cannot_decide"
    assert world.runtime.approvals.rows[request.id].nominee_id is None
    assert world.runtime.audit.events == [] and world.inbox.delivered == []

    guard.refused.clear()
    await handover.nominate(request.id, DUNG, KHOA_CTX, AUTHZ)
    assert world.runtime.approvals.rows[request.id].nominee_id == DUNG


async def test_the_guard_is_asked_with_the_nominee_s_own_access() -> None:
    world = World()
    guard = EligibleGuard()
    world.runtime.approval_flow.decision_guards["sales."] = guard
    request = await world.raised(approval_type="sales.quote_approval")

    await world.handover().nominate(request.id, DUNG, KHOA_CTX, AUTHZ)

    asked = {person.principal_id: person for person in guard.asked}
    assert asked[DUNG].clearance == "confidential"
    assert (asked[DUNG].tenant_id, asked[DUNG].workspace_id) == (TENANT, WS)
    # Only holders are looked up: never Long (no stamp) nor Rina (the requester).
    assert set(world.members.looked_up) <= {KHOA, DUNG}


async def test_a_member_with_no_access_any_more_is_admitted_by_no_guard() -> None:
    world = World(members=Members(gone=True))
    world.runtime.approval_flow.decision_guards["sales."] = EligibleGuard()
    request = await world.raised(approval_type="sales.quote_approval")

    assert await world.handover().candidates(request.id, KHOA_CTX, AUTHZ) == []
    with pytest.raises(DomainError):
        await world.handover().nominate(request.id, DUNG, KHOA_CTX, AUTHZ)


async def test_a_stamp_that_cannot_answer_for_a_person_refuses_the_type() -> None:
    """An ERP write's stamp signs for the decider's own the ERP user and
    cannot say whom it would sign for: refused with its reason, even beside
    a guard that judges the subject alone (fail closed)."""
    world = World()
    flow = world.runtime.approval_flow
    flow.decision_guards["erp_write."] = SubjectGuard()
    flow.decision_stamps["erp_write."] = SilentStamp()
    request = await world.raised(approval_type="erp_write.sales_order")

    assert not flow.hands_over("erp_write.sales_order")
    assert not await flow.admits(request, DUNG_CTX)
    with pytest.raises(ConflictError) as refused:
        await world.handover().nominate(request.id, DUNG, KHOA_CTX, AUTHZ)
    assert refused.value.details["rule"] == HandoverRefusal.TYPE_NOT_HANDED_OVER.value

    flow.decision_stamps["erp_write."] = EligibleStamp(refused={DUNG})
    assert flow.hands_over("erp_write.sales_order")
    assert await world.handover().candidates(request.id, KHOA_CTX, AUTHZ) == [
        Candidate(KHOA, "Khoa")
    ]


async def test_eligibility_follows_the_longest_prefix_and_fails_closed() -> None:
    request = await World().raised(approval_type="sales.layout")
    refuses_dung = EligibleGuard(refused={DUNG})

    both = DeciderEligibility(guards={"sales.": refuses_dung, "sales.layout": SubjectGuard()})
    assert await both.admits(request, DUNG_CTX)
    assert not await DeciderEligibility(guards={"sales.": refuses_dung}).admits(request, DUNG_CTX)
    assert not await DeciderEligibility(guards={"sales.": PersonGuard()}).admits(request, DUNG_CTX)
    assert await DeciderEligibility(guards={}).admits(request, DUNG_CTX)
