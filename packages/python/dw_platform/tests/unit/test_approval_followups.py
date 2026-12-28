"""Shared ticket 11: a pending approval nobody decides is reminded to who may
decide it, then taken to their managers, each once, counted in working
hours, and who was told is recorded.

The world here is in memory: the approvals (the store reads pending ones
only, as `SqlApprovalFollowups.pending` does), who holds which scope, who
reports to whom, the inbox (which delivers a key once per recipient, as
`platform.deliver_notification` does) and the tenant's own versions. The
policy is the platform's file as shipped: remind after 4 working hours,
escalate after 8, Monday to Friday, 08:00 to 17:00 in Asia/Ho_Chi_Minh.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from dw_kernel.ids import TenantId, UserId, WorkspaceId
from dw_platform.adapters.approval_followups_policy import (
    approval_followups_book,
    load_approval_followups_policy,
)
from dw_platform.application.access_context import AccessContext
from dw_platform.application.approval_followups import (
    APPROVAL_FOLLOWUPS_LANE,
    ApprovalFollowups,
    PendingApproval,
)
from dw_platform.application.identity import MembershipAccess
from dw_platform.application.membership_admin import MEMBERS_WRITE
from dw_platform.application.rule_versions import RuleScope, RuleVersion
from dw_platform.domain.approval import APPROVALS_DECIDE, ApprovalRequest, ApprovalStatus
from dw_platform.domain.approval_followups import ApprovalFollowupsPolicy, Stage
from dw_platform.domain.audit import AuditEvent, system_actor

POLICY = (
    Path(__file__).resolve().parents[5] / "configs" / "policies" / "approval_followups@1.0.0.yaml"
)
HANOI = ZoneInfo("Asia/Ho_Chi_Minh")

TENANT, WS = uuid.uuid4(), uuid.uuid4()
REQUESTER, KHOA, DUNG, OUTSIDER, BINH, ADMIN = (uuid.uuid4() for _ in range(6))
STAMP = "purchasing.request.approve"
SALES_STAMP = "sales.quote.approve"


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """A moment of November 2026, local time: the 23rd is a Monday, the
    27th a Friday."""
    return datetime(2026, 11, day, hour, minute, tzinfo=HANOI)


def approval(
    *,
    raised: datetime,
    approval_type: str = "purchasing.request",
    required_scope: str | None = STAMP,
    makers: list[uuid.UUID] | None = None,
    nominee: uuid.UUID | None = None,
) -> ApprovalRequest:
    return ApprovalRequest(
        id=uuid.uuid4(),
        tenant_id=TenantId(TENANT),
        workspace_id=WorkspaceId(WS),
        approval_type=approval_type,
        requested_by=UserId(REQUESTER),
        reason="Duyệt PR-0042 vật tư bảo trì",
        payload={} if makers is None else {"makers": [str(m) for m in makers]},
        required_scope=required_scope,
        created_at=raised,
        nominee_id=nominee,
    )


@dataclass(frozen=True)
class Recorded:
    approval_id: uuid.UUID
    stage: Stage
    recipients: tuple[uuid.UUID, ...]
    at: datetime


@dataclass
class Store:
    approvals: list[ApprovalRequest] = field(default_factory=list)
    recorded: list[Recorded] = field(default_factory=list)
    audit: list[AuditEvent] = field(default_factory=list)

    async def scopes(self) -> Sequence[tuple[uuid.UUID, uuid.UUID]]:
        return sorted(
            {
                (a.tenant_id.value, a.workspace_id.value)
                for a in self.approvals
                if a.status is ApprovalStatus.PENDING
            }
        )

    async def pending(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> Sequence[PendingApproval]:
        # Each stage's first moment, as the SQL store's min(told_at).
        return [
            PendingApproval(
                a,
                {r.stage: r.at for r in reversed(self.recorded) if r.approval_id == a.id},
            )
            for a in self.approvals
            if (a.tenant_id.value, a.workspace_id.value) == (tenant_id, workspace_id)
            and a.status is ApprovalStatus.PENDING
        ]

    async def record(
        self,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID,
        approval_id: uuid.UUID,
        stage: Stage,
        recipients: Sequence[uuid.UUID],
        at: datetime,
        *,
        audit: AuditEvent,
    ) -> bool:
        # One row per approval, stage and recipient, as the SQL primary key:
        # only the recipients not yet recorded for this stage are written.
        had = {
            p
            for r in self.recorded
            if r.approval_id == approval_id and r.stage is stage
            for p in r.recipients
        }
        new = tuple(p for p in recipients if p not in had)
        if not new:
            return False
        assert (audit.tenant_id.value, audit.workspace_id.value) == (tenant_id, workspace_id)
        self.recorded.append(Recorded(approval_id, stage, new, at))
        self.audit.append(audit)
        return True


@dataclass
class Holders:
    by_scope: dict[str, list[uuid.UUID]]

    async def holding(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, scopes: frozenset[str]
    ) -> list[uuid.UUID]:
        assert (tenant_id, workspace_id) == (TENANT, WS)
        found: list[uuid.UUID] = []
        for scope in sorted(scopes):
            found += [p for p in self.by_scope.get(scope, []) if p not in found]
        return found


@dataclass
class Managers:
    of: dict[uuid.UUID, uuid.UUID]

    async def managers_of(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, people: Collection[uuid.UUID]
    ) -> list[uuid.UUID]:
        return list(dict.fromkeys(self.of[p] for p in people if p in self.of))


class Names:
    async def names(self, people: Collection[uuid.UUID]) -> Mapping[uuid.UUID, str]:
        known = {KHOA: "Khoa", DUNG: "Dung", BINH: "Bình", ADMIN: "Quản trị"}
        return {p: known[p] for p in people if p in known}


@dataclass(frozen=True)
class Delivered:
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
        assert context.principal_id == system_actor(APPROVAL_FOLLOWUPS_LANE).value
        assert (context.tenant_id, context.workspace_id) == (TENANT, WS)
        had = {r for d in self.delivered if d.source_key == source_key for r in d.recipients}
        new = tuple(r for r in recipients if r not in had)
        if new:
            self.delivered.append(Delivered(new, source_key, title, body, link))


@dataclass
class Versions:
    approved_doc: dict[str, object] | None = None

    async def approved(self, scope: RuleScope, key: str) -> RuleVersion | None:
        if self.approved_doc is None:
            return None
        return RuleVersion(
            version_id=uuid.uuid4(),
            key=key,
            version="9.0.0",
            document=self.approved_doc,
            status="approved",
            proposed_by=uuid.uuid4(),
            proposed_at=at(1, 9),
            decided_by=uuid.uuid4(),
            decided_at=at(1, 10),
        )

    async def find(self, scope: RuleScope, key: str, version: str) -> RuleVersion | None:
        raise NotImplementedError("not exercised by the lane")


class Ids:
    def new_uuid(self) -> uuid.UUID:
        return uuid.uuid4()


@dataclass
class Guards:
    """A type's guard as `ApproveAndResumeService.admits` answers it: here it
    refuses whoever is in ``refused`` for a type under ``prefix``. With
    ``says_for_whom`` False it judges the person and cannot say for whom
    (an ERP write's)."""

    prefix: str = "sales."
    refused: set[uuid.UUID] = field(default_factory=set)
    asked: list[uuid.UUID] = field(default_factory=list)
    says_for_whom: bool = True

    def judges_person(self, approval_type: str) -> bool:
        return approval_type.startswith(self.prefix)

    def hands_over(self, approval_type: str) -> bool:
        return self.says_for_whom or not self.judges_person(approval_type)

    async def admits(self, request: ApprovalRequest, person: AccessContext) -> bool:
        assert (person.tenant_id, person.workspace_id) == (TENANT, WS)
        assert self.judges_person(request.approval_type)
        self.asked.append(person.principal_id)
        return person.principal_id not in self.refused


@dataclass
class Members:
    """Each member's access, as sign-in would build it; counted per person."""

    looked_up: list[uuid.UUID] = field(default_factory=list)
    # Scopes a member's access carries, and those held only through a grant
    # for a time; none where not said.
    scopes: dict[uuid.UUID, frozenset[str]] = field(default_factory=dict)
    delegated: dict[uuid.UUID, frozenset[str]] = field(default_factory=dict)

    async def find_member_access(
        self, user_id: uuid.UUID, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> MembershipAccess | None:
        self.looked_up.append(user_id)
        return MembershipAccess(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            principal_id=user_id,
            roles=frozenset(),
            scopes=self.scopes.get(user_id, frozenset()),
            groups=frozenset(),
            clearance="internal",
            plan_id="professional",
            feature_flags=frozenset(),
            delegated_scopes=self.delegated.get(user_id, frozenset()),
        )


@dataclass
class World:
    store: Store = field(default_factory=Store)
    holders: Holders = field(
        default_factory=lambda: Holders(
            {
                # The requester holds both: they still may not be told to decide.
                APPROVALS_DECIDE: [REQUESTER, KHOA, DUNG, OUTSIDER],
                STAMP: [REQUESTER, KHOA, DUNG],
                MEMBERS_WRITE: [ADMIN],
            }
        )
    )
    managers: Managers = field(default_factory=lambda: Managers({KHOA: BINH, DUNG: BINH}))
    inbox: Inbox = field(default_factory=Inbox)
    versions: Versions = field(default_factory=Versions)
    guards: Guards = field(default_factory=Guards)
    members: Members = field(default_factory=Members)

    def lane(self) -> ApprovalFollowups:
        return ApprovalFollowups(
            store=self.store,
            book=approval_followups_book(POLICY, self.versions),
            holders=self.holders,
            managers=self.managers,
            people=Names(),
            notices=self.inbox,
            ids=Ids(),
            guards=self.guards,
            members=self.members,
        )

    async def tick(self, now: datetime) -> list[Delivered]:
        before = len(self.inbox.delivered)
        await self.lane().tick(now)
        return self.inbox.delivered[before:]


async def test_the_deciders_are_reminded_once_after_four_working_hours() -> None:
    world = World()
    pending = approval(raised=at(23, 9))
    world.store.approvals.append(pending)

    assert await world.tick(at(23, 12, 59)) == []
    (told,) = await world.tick(at(23, 13))
    assert told.recipients == (KHOA, DUNG)
    assert told.source_key == f"platform.approval.remind:{pending.id}"
    assert told.link == f"/approvals/{pending.id}?workspace={WS}"
    assert "Duyệt PR-0042" in told.body and "09:00 23/11/2026 (giờ Việt Nam)" in told.body
    assert await world.tick(at(23, 13, 15)) == []
    assert [(r.stage, r.recipients) for r in world.store.recorded] == [(Stage.REMIND, (KHOA, DUNG))]
    (event,) = world.store.audit
    assert event.actor_id == system_actor(APPROVAL_FOLLOWUPS_LANE)
    assert event.action == "platform.approval.reminded"
    assert event.resource_id == str(pending.id)
    assert event.details is not None
    assert event.details["told"] == 2 and event.details["rules"] == "approval_followups@1.0.0"


async def test_their_managers_are_told_once_after_eight_working_hours() -> None:
    world = World()
    pending = approval(raised=at(23, 9))
    world.store.approvals.append(pending)
    await world.tick(at(23, 13))

    # 17:00 Monday is the eighth hour, and closed; Tuesday 08:00 is the next tick inside.
    assert await world.tick(at(23, 17)) == []
    (told,) = await world.tick(at(24, 8))
    assert told.recipients == (BINH,)
    assert told.source_key == f"platform.approval.escalate:{pending.id}"
    assert told.link is None
    assert "Người có quyền quyết: Khoa, Dung" in told.body
    assert await world.tick(at(24, 8, 15)) == []
    assert [r.stage for r in world.store.recorded] == [Stage.REMIND, Stage.ESCALATE]
    assert world.store.audit[-1].action == "platform.approval.escalated"


async def test_a_decided_or_withdrawn_approval_is_never_reminded() -> None:
    world = World()
    decided = approval(raised=at(23, 9))
    decided.status = ApprovalStatus.APPROVED
    withdrawn = approval(raised=at(23, 9))
    withdrawn.status = ApprovalStatus.CANCELLED
    world.store.approvals += [decided, withdrawn]

    assert await world.tick(at(25, 10)) == []
    assert world.store.recorded == []


async def test_nights_and_weekends_are_not_counted() -> None:
    world = World()
    world.store.approvals.append(approval(raised=at(27, 15)))

    # Friday 15:00 to 17:00 is two hours; the weekend adds none, nor does it deliver.
    assert await world.tick(at(28, 10)) == []
    assert await world.tick(at(30, 9, 59)) == []
    (told,) = await world.tick(at(30, 10))
    assert told.source_key.startswith("platform.approval.remind:")


async def test_nothing_is_delivered_outside_working_hours() -> None:
    world = World()
    world.store.approvals.append(approval(raised=at(20, 9)))

    assert await world.tick(at(23, 7, 59)) == []
    (told,) = await world.tick(at(23, 8))
    assert told.source_key.startswith("platform.approval.remind:")


async def test_a_stale_approval_s_deciders_hear_before_anyone_above_them() -> None:
    """Review: an approval past both thresholds when
    first reminded (raised before a deploy, through a worker outage) was
    reminded and escalated in one tick, so the managers heard as the
    deciders did. The escalation now waits the gap between the two stages,
    in working time, after the reminder."""
    world = World()
    pending = approval(raised=at(16, 9))

    world.store.approvals.append(pending)
    (reminded,) = await world.tick(at(23, 8))
    assert reminded.source_key == f"platform.approval.remind:{pending.id}"
    assert await world.tick(at(23, 11, 59)) == []
    (escalated,) = await world.tick(at(23, 12))
    assert escalated.source_key == f"platform.approval.escalate:{pending.id}"
    assert escalated.recipients == (BINH,)
    assert [(r.stage, r.at) for r in world.store.recorded] == [
        (Stage.REMIND, at(23, 8)),
        (Stage.ESCALATE, at(23, 12)),
    ]


async def test_the_head_start_counts_working_hours_after_the_reminder() -> None:
    world = World()
    world.store.approvals.append(approval(raised=at(20, 9)))

    await world.tick(at(23, 15))
    # 15:00 to 17:00 Monday is two hours; the night adds none.
    assert await world.tick(at(24, 9, 59)) == []
    (escalated,) = await world.tick(at(24, 10))
    assert escalated.source_key.startswith("platform.approval.escalate:")


async def test_the_requester_and_the_makers_are_never_told() -> None:
    world = World()
    # The requester is a decider's manager too: escalation leaves them out as well.
    world.managers.of[KHOA] = REQUESTER
    world.store.approvals.append(approval(raised=at(20, 9), makers=[DUNG]))

    (reminded,) = await world.tick(at(23, 8))
    (escalated,) = await world.tick(at(23, 12))
    assert [reminded.recipients, escalated.recipients] == [(KHOA,), (ADMIN,)]


async def test_a_holder_of_decide_without_the_stamp_is_not_reminded() -> None:
    world = World()
    world.store.approvals.append(approval(raised=at(23, 9)))

    (told,) = await world.tick(at(23, 13))
    assert OUTSIDER not in told.recipients


async def test_an_unstamped_approval_reminds_every_holder_of_decide() -> None:
    world = World()
    world.store.approvals.append(approval(raised=at(23, 9), required_scope=None))

    (told,) = await world.tick(at(23, 13))
    assert told.recipients == (KHOA, DUNG, OUTSIDER)


async def test_dw1_s_own_approvals_are_reminded_and_taken_up_like_any_other() -> None:
    """Review: the worker's follow-ups follow the case, not the
    approval, so a quotation with no due date waiting on its approver was
    told once by "your turn" and never again. Every type is followed here
    (a Manager's `sales.quote.manager` too, until that decision 7
    removed it, 2026-12-21)."""
    world = World()
    dw1 = [
        approval(raised=at(23, 9), approval_type=kind)
        for kind in ("sales.quote", "sales.order.cross_check")
    ]
    world.store.approvals += dw1

    reminded = await world.tick(at(23, 13))
    escalated = await world.tick(at(24, 8))
    for told, stage in ((reminded, "remind"), (escalated, "escalate")):
        assert sorted(d.source_key for d in told) == sorted(
            f"platform.approval.{stage}:{a.id}" for a in dw1
        )


async def test_with_no_manager_the_member_admins_are_told() -> None:
    world = World(managers=Managers({}))
    world.store.approvals.append(approval(raised=at(20, 9)))

    (remind,) = await world.tick(at(23, 8))
    (escalate,) = await world.tick(at(23, 12))
    assert remind.recipients == (KHOA, DUNG)
    assert escalate.recipients == (ADMIN,)


async def test_with_nobody_to_decide_the_admins_are_told_who_may_grant_it() -> None:
    world = World()
    world.store.approvals.append(approval(raised=at(20, 9), required_scope="nobody.holds"))

    # Nobody to give a head start: the admins are told when the policy says.
    (escalate,) = await world.tick(at(23, 8))
    assert escalate.recipients == (ADMIN,)
    assert "Chưa ai có quyền quyết" in escalate.body
    # The reminder nobody could take is not recorded: asked again next tick.
    assert [r.stage for r in world.store.recorded] == [Stage.ESCALATE]


async def test_the_tenant_s_own_hours_and_the_longest_prefix_rule() -> None:
    shipped = load_approval_followups_policy(POLICY)
    own = shipped.model_dump(mode="json") | {
        "version": "9.0.0",
        "by_prefix": {
            "purchasing.": {"remind_after_hours": 6, "escalate_after_hours": 12},
            "purchasing.request": {"remind_after_hours": 1, "escalate_after_hours": 2},
        },
    }
    world = World(versions=Versions(own))
    world.store.approvals.append(approval(raised=at(23, 9)))

    (told,) = await world.tick(at(23, 10))
    assert told.source_key.startswith("platform.approval.remind:")
    assert world.store.audit[0].details == {
        "actor": "system:approval_followups",
        "approval_type": "purchasing.request",
        "rules": "approval_followups@9.0.0",
        "told": 2,
    }


def test_escalation_must_come_after_the_reminder() -> None:
    raw = load_approval_followups_policy(POLICY).model_dump(mode="json")
    with pytest.raises(ValidationError):
        ApprovalFollowupsPolicy.model_validate(
            raw | {"default": {"remind_after_hours": 8, "escalate_after_hours": 8}}
        )


def test_a_file_whose_name_disagrees_with_its_version_is_refused(tmp_path: Path) -> None:
    renamed = tmp_path / "approval_followups@1.0.2.yaml"
    renamed.write_bytes(POLICY.read_bytes())
    with pytest.raises(ValueError, match=r"holds approval_followups@1.0.0"):
        load_approval_followups_policy(renamed)


async def test_a_handed_over_approval_reminds_its_nominee_first_the_others_when_taken_up() -> None:
    """Shared ticket 12: the nominee is whose turn it is, so the reminder
    tells them alone; the other deciders hear when it is taken up, beside
    the managers."""
    world = World()
    pending = approval(raised=at(23, 9), nominee=DUNG)
    world.store.approvals.append(pending)

    (told,) = await world.tick(at(23, 13))
    assert told.recipients == (DUNG,)
    assert told.source_key == f"platform.approval.remind:{pending.id}"

    reminded, escalated = await world.tick(at(24, 8))
    assert reminded.recipients == (KHOA,)
    assert reminded.source_key == f"platform.approval.remind:{pending.id}"
    assert escalated.recipients == (BINH,)
    assert "Người có quyền quyết: Khoa, Dung" in escalated.body
    assert [(r.stage, r.recipients) for r in world.store.recorded] == [
        (Stage.REMIND, (DUNG,)),
        (Stage.REMIND, (KHOA,)),
        (Stage.ESCALATE, (BINH,)),
    ]
    assert await world.tick(at(24, 8, 15)) == []


async def test_a_nominee_who_may_no_longer_decide_is_passed_over() -> None:
    """A nominee who lost the stamp is not whose turn it is: every decider
    is reminded, as if nobody had been named."""
    world = World()
    world.store.approvals.append(approval(raised=at(23, 9), nominee=OUTSIDER))

    (told,) = await world.tick(at(23, 13))
    assert told.recipients == (KHOA, DUNG)


async def test_a_decider_the_type_s_guard_refuses_is_not_reminded() -> None:
    """Shared ticket 37: Dũng holds the stamp, and the case is not one he
    may decide (not his to see, say). Nobody is chased about a decision
    they would be refused; Khoa is reminded alone, and Dũng's name is not
    among those the escalation says may decide."""
    world = World(guards=Guards(refused={DUNG}))
    world.holders.by_scope[SALES_STAMP] = [KHOA, DUNG]
    world.store.approvals.append(
        approval(raised=at(23, 9), approval_type="sales.quote_approval", required_scope=SALES_STAMP)
    )

    (told,) = await world.tick(at(23, 13))
    assert told.recipients == (KHOA,)
    (escalated,) = await world.tick(at(24, 8))
    assert "Người có quyền quyết: Khoa." in escalated.body


async def test_a_nominee_the_guard_now_refuses_is_passed_over() -> None:
    world = World(guards=Guards(refused={DUNG}))
    world.holders.by_scope[SALES_STAMP] = [KHOA, DUNG]
    world.store.approvals.append(
        approval(
            raised=at(23, 9),
            approval_type="sales.quote_approval",
            required_scope=SALES_STAMP,
            nominee=DUNG,
        )
    )

    (told,) = await world.tick(at(23, 13))
    assert told.recipients == (KHOA,)


async def test_a_type_whose_guard_cannot_say_for_whom_reminds_its_stamp_s_holders_alone() -> None:
    """Review: an ERP write is signed for its decider's
    own the ERP user, which nobody can check for a colleague without deciding.
    Its guard is not asked and nobody's access is looked up: the holders of
    its stamp are reminded, whose inbox shows it already, and nobody where it
    has no stamp (fail closed). Since shared ticket 34 a holder's own access is
    read for the stamp: one holding it only through a grant for a time writes
    with nobody's the ERP user, so is not reminded (Dung here)."""
    world = World(
        guards=Guards(prefix="erp_write.", says_for_whom=False),
        members=Members(
            scopes={KHOA: frozenset({STAMP}), DUNG: frozenset({STAMP})},
            delegated={DUNG: frozenset({STAMP})},
        ),
    )
    stamped = approval(raised=at(23, 9), approval_type="erp_write.sales_order")
    unstamped = approval(
        raised=at(23, 9), approval_type="erp_write.sales_order", required_scope=None
    )
    world.store.approvals += [stamped, unstamped]

    told = await world.tick(at(23, 13))

    assert [(d.source_key, d.recipients) for d in told] == [
        (f"platform.approval.remind:{stamped.id}", (KHOA,))
    ]
    # The guard is never asked; each stamp holder's access is read once.
    assert world.guards.asked == [] and sorted(world.members.looked_up) == sorted([KHOA, DUNG])


async def test_each_member_s_access_is_looked_up_once_per_workspace_tick() -> None:
    world = World()
    world.holders.by_scope[SALES_STAMP] = [KHOA, DUNG]
    for _ in range(3):
        world.store.approvals.append(
            approval(
                raised=at(23, 9), approval_type="sales.quote_approval", required_scope=SALES_STAMP
            )
        )

    world.store.approvals.append(approval(raised=at(23, 9)))

    await world.tick(at(23, 13))
    # Once each for the three the worker approvals; never for the a second worker one, whose
    # type admits every holder without asking who they are.
    assert sorted(world.members.looked_up) == sorted([KHOA, DUNG])
    assert len(world.guards.asked) == 6


@dataclass
class Elsewhere:
    """A context that reminds of its own approvals."""

    follows: frozenset[uuid.UUID] = frozenset()
    down: bool = False
    asked: list[tuple[uuid.UUID, ...]] = field(default_factory=list)

    async def followed(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, requests: Sequence[ApprovalRequest]
    ) -> frozenset[uuid.UUID]:
        assert (tenant_id, workspace_id) == (TENANT, WS)
        self.asked.append(tuple(r.id for r in requests))
        if self.down:
            raise RuntimeError("the context's cases are unreadable")
        return self.follows


async def test_an_approval_its_own_context_reminds_of_is_never_told_here_too() -> None:
    """NT-03.27: one reminder, one notice. The context is asked of its own
    types alone, and one it does not follow stays this lane's."""
    world = World()
    theirs = approval(raised=at(23, 9), approval_type="own.kind")
    left = approval(raised=at(23, 9), approval_type="own.kind")
    platforms = approval(raised=at(23, 9))
    world.store.approvals += [theirs, left, platforms]
    # It may only ever speak for its own.
    context = Elsewhere(frozenset({theirs.id, platforms.id}))

    await replace(world.lane(), elsewhere={"own.": context}).tick(at(23, 13))

    told = {d.source_key.rsplit(":", 1)[1] for d in world.inbox.delivered}
    assert told == {str(left.id), str(platforms.id)}
    assert context.asked == [(theirs.id, left.id)]


async def test_a_context_that_cannot_answer_leaves_its_approvals_to_this_lane() -> None:
    world = World()
    pending = approval(raised=at(23, 9), approval_type="own.kind")
    world.store.approvals.append(pending)

    await replace(world.lane(), elsewhere={"own.": Elsewhere(down=True)}).tick(at(23, 13))

    assert [d.source_key for d in world.inbox.delivered] == [
        f"platform.approval.remind:{pending.id}"
    ]
