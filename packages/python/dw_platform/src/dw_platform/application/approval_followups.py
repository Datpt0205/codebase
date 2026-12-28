"""The `approval_followups` lane: a pending approval nobody decides is
reminded, then taken further up, and who was told is kept.

Every context raises approvals into `platform.approval_requests`, and until
this lane only the worker reminded anyone of its own. Whether an approval waits too
long is one question for every DW, so it is the platform's.

**Which approvals.** Every pending one in a workspace that has any
(`ApprovalFollowupStorePort.scopes`), but those the context that raised them
reminds of itself, by its own milestones: a prefix registered in
`ApprovalFollowups.elsewhere` at the composition root names who to ask
(`FollowedElsewherePort`), and an approval it follows is told of once, there.
One it does not follow (its reminder off for the tenant, no
milestone for the type), or a question that fails, stays this lane's: told
twice is recoverable, told by nobody is not. A decided or withdrawn approval
is not pending and is never read.

**When.** The tenant's `approval_followups` policy says, per approval-type
prefix, after how much working time its deciders are reminded and after how
much they are taken further up, counted from when it was raised
(`ApprovalFollowupsPolicy.owed`). A night or a weekend adds nothing, and
nothing is delivered outside working hours: what is owed then waits for the
next tick inside them.

**Whom.** Reminded: the members who may decide it, the question
`ApproveAndResumeService.decide` asks (`approvals.decide`, and the stamped
`required_scope` when there is one), but its requester and anyone the raiser
named as having made what is decided (`ApprovalRequest.makers`): they cannot
be the second person a strict type needs, and a request one raised is not
theirs to be chased about (`approval_deciders.deciders`, the answer a
hand-over asks too); where the type's guard judges the person, only whom it
admits, so nobody is chased about a decision they would
be refused. Where the approval was handed to one of them (`nominee_id`), the reminder tells that
nominee alone, and the
other deciders are reminded when it is taken up. Taken up: those deciders' managers
(`platform.memberships.manager_user_id`), else, where none has one, the
workspace's member admins (`platform.members.write`); the requester left out
again. The escalation names who was reminded and carries no link: a manager
told to chase may not hold the scope the approval's page asks for.

**Never both at once.** An approval already past both thresholds when its
deciders are first reminded (raised before a deploy, waiting through a
worker outage, or under hours a tenant has just shortened) is not taken up
in the same tick: the escalation waits until the deciders have had the
working time between the two stages since their reminder. Where nobody may
decide it, the admins are told when the policy says.

**Once per stage.** What was told is `platform.approval_notices`, one row
per approval, stage and recipient, written with the lane's audit event
(`system:approval_followups`) in one transaction; a stage with a row is not
owed again. The inbox delivers a key once per recipient, so two workers
racing tell nobody twice. Nobody to tell is logged and asked again on the
next tick.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Final, Protocol
from zoneinfo import ZoneInfo

from dw_kernel.ids import TenantId, WorkspaceId
from dw_kernel.ports import IdGenerator
from dw_platform.application.access_context import AccessContext
from dw_platform.application.approval_deciders import (
    Admission,
    DeciderGuardsPort,
    HoldersPort,
    MemberAccessPort,
    deciders,
    makers,
    waiting_on,
)
from dw_platform.application.membership_admin import MEMBERS_WRITE
from dw_platform.application.rule_versions import ContextScope, Resolved, RuleScope
from dw_platform.domain.approval import ApprovalRequest, approval_link
from dw_platform.domain.approval_followups import POLICY_ID, ApprovalFollowupsPolicy, Stage
from dw_platform.domain.audit import AuditEvent, lane_audit_event, system_actor

logger = logging.getLogger("dw_platform.approval_followups")

APPROVAL_FOLLOWUPS_LANE: Final = "approval_followups"
# The lane's audit actions, one per stage.
ACTIONS: Final[Mapping[Stage, str]] = {
    Stage.REMIND: "platform.approval.reminded",
    Stage.ESCALATE: "platform.approval.escalated",
}
_RESOURCE: Final = "approval_request"
_SHOWN: Final = ZoneInfo("Asia/Ho_Chi_Minh")
_REASON_SHOWN: Final = 120


@dataclass(frozen=True, slots=True)
class PendingApproval:
    """One pending approval, and when each stage already told of it was
    first told."""

    request: ApprovalRequest
    told: Mapping[Stage, datetime] = field(default_factory=dict)


class ApprovalFollowupStorePort(Protocol):
    async def scopes(self) -> Sequence[tuple[uuid.UUID, uuid.UUID]]:
        """Every (tenant, workspace) with a pending approval: ids only."""
        ...

    async def pending(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> Sequence[PendingApproval]:
        """The workspace's pending approvals, oldest first, each with the
        stages already told and when each was first told."""
        ...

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
        """Who was told of ``stage``, with ``audit``, in one transaction:
        one row per recipient not yet recorded for the stage. False,
        writing nothing, when every recipient was recorded already."""
        ...


class FollowedElsewherePort(Protocol):
    async def followed(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, requests: Sequence[ApprovalRequest]
    ) -> Collection[uuid.UUID]:
        """Of ``requests``, the ids the context that raised them reminds of
        itself."""
        ...


class PolicyBookPort(Protocol):
    async def current(self, scope: RuleScope, key: str) -> Resolved: ...


class ManagersPort(Protocol):
    async def managers_of(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, people: Collection[uuid.UUID]
    ) -> list[uuid.UUID]:
        """The managers of ``people`` in the workspace, each once."""
        ...


class NamesPort(Protocol):
    async def names(self, people: Collection[uuid.UUID]) -> Mapping[uuid.UUID, str]:
        """Each person's display name."""
        ...


class NoticePort(Protocol):
    async def deliver(
        self,
        context: AccessContext,
        *,
        recipients: Sequence[uuid.UUID],
        source_key: str,
        title: str,
        body: str,
        link: str | None,
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class ToldNotice:
    """One person told of an approval at one stage: what its page lists."""

    stage: Stage
    recipient_id: uuid.UUID
    recipient_name: str
    told_at: datetime


class ToldNoticesPort(Protocol):
    async def told(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, approval_id: uuid.UUID
    ) -> list[ToldNotice]:
        """Who was told of ``approval_id``, oldest first, reminders before
        escalations told at the same moment. The caller has found the
        approval under the reader's audience first."""
        ...


@dataclass(frozen=True, slots=True)
class FollowupTick:
    """What one tick did: notices recorded, and workspaces passed over
    because their working hours were closed."""

    told: int = 0
    closed: int = 0


@dataclass(frozen=True)
class ApprovalFollowups:
    store: ApprovalFollowupStorePort
    book: PolicyBookPort
    holders: HoldersPort
    managers: ManagersPort
    people: NamesPort
    notices: NoticePort
    ids: IdGenerator
    # Whom each type's guard admits, asked with each member's own access.
    guards: DeciderGuardsPort
    members: MemberAccessPort
    # Per approval-type prefix, the context that reminds of its own; empty:
    # every approval is this lane's.
    elsewhere: Mapping[str, FollowedElsewherePort] = field(default_factory=dict)

    async def tick(self, now: datetime) -> FollowupTick:
        told = closed = 0
        for tenant_id, workspace_id in await self.store.scopes():
            scope = ContextScope(TenantId(tenant_id), WorkspaceId(workspace_id))
            policy = (await self.book.current(scope, POLICY_ID)).policy
            assert isinstance(policy, ApprovalFollowupsPolicy)
            if not policy.working_hours.is_open(now):
                closed += 1
                continue
            told += await self._workspace(tenant_id, workspace_id, policy, now)
        return FollowupTick(told=told, closed=closed)

    async def _workspace(
        self,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID,
        policy: ApprovalFollowupsPolicy,
        now: datetime,
    ) -> int:
        told = 0
        admission = Admission(self.guards, self.members)
        waiting = await self.store.pending(tenant_id, workspace_id)
        elsewhere = await self._followed(tenant_id, workspace_id, [p.request for p in waiting])
        for pending in waiting:
            request = pending.request
            if request.created_at is None or request.id in elsewhere:
                continue
            owed = [
                stage
                for stage in policy.owed(request.approval_type, request.created_at, now)
                if stage not in pending.told
            ]
            if not owed:
                continue
            may_decide = await deciders(self.holders, request, admission=admission)
            if (
                Stage.ESCALATE in owed
                and may_decide
                and not self._head_start_over(pending, policy, now)
            ):
                owed.remove(Stage.ESCALATE)
            # Whom the first reminder tells.
            first = waiting_on(request, may_decide)
            for stage in owed:
                if stage is Stage.ESCALATE and first != may_decide:
                    # The nominee had the first turn alone; the escalation
                    # reminds every other decider too.
                    told += await self._tell(request, Stage.REMIND, may_decide, policy, now)
                told += await self._tell(
                    request,
                    stage,
                    may_decide,
                    policy,
                    now,
                    recipients=first if stage is Stage.REMIND else None,
                )
        return told

    async def _followed(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, requests: Sequence[ApprovalRequest]
    ) -> frozenset[uuid.UUID]:
        """The approvals reminded of by the context that raised them."""
        found: set[uuid.UUID] = set()
        for prefix, context in self.elsewhere.items():
            theirs = [r for r in requests if r.approval_type.startswith(prefix)]
            if not theirs:
                continue
            try:
                found |= {r.id for r in theirs} & set(
                    await context.followed(tenant_id, workspace_id, theirs)
                )
            except Exception:
                logger.exception("approval_followups: who follows %s was not told", prefix)
        return frozenset(found)

    @staticmethod
    def _head_start_over(
        pending: PendingApproval, policy: ApprovalFollowupsPolicy, now: datetime
    ) -> bool:
        """Whether the deciders were reminded long enough ago for the
        escalation to be owed (`ApprovalFollowupsPolicy.head_start_over`);
        never in the tick that reminds them. Only asked where somebody may
        decide: with nobody, there is nobody to give a head start, and the
        admins are told when the policy says."""
        reminded_at = pending.told.get(Stage.REMIND)
        return reminded_at is not None and policy.head_start_over(
            pending.request.approval_type, reminded_at, now
        )

    async def _above(
        self, request: ApprovalRequest, deciders: Sequence[uuid.UUID]
    ) -> list[uuid.UUID]:
        """Whom an escalation tells: the deciders' managers, else the member
        admins; never a maker."""
        tenant, workspace = request.tenant_id.value, request.workspace_id.value
        left_out = makers(request)
        found = await self.managers.managers_of(tenant, workspace, deciders) if deciders else []
        managers = [person for person in dict.fromkeys(found) if person not in left_out]
        if managers:
            return managers
        admins = await self.holders.holding(tenant, workspace, frozenset({MEMBERS_WRITE}))
        return [person for person in dict.fromkeys(admins) if person not in left_out]

    async def _tell(
        self,
        request: ApprovalRequest,
        stage: Stage,
        deciders: Sequence[uuid.UUID],
        policy: ApprovalFollowupsPolicy,
        now: datetime,
        *,
        recipients: Sequence[uuid.UUID] | None = None,
    ) -> int:
        """Deliver and record one stage; how many were told (0: nobody to
        tell, or recorded already by another worker). ``recipients``: whom
        to tell instead of the stage's own (a reminder to the nominee alone)."""
        if recipients is None:
            recipients = deciders if stage is Stage.REMIND else await self._above(request, deciders)
        if not recipients:
            logger.error(
                "approval_followups: approval %s owes its %s and nobody may be told",
                request.id,
                stage.value,
            )
            return 0
        timing = policy.timing(request.approval_type)
        assert request.created_at is not None
        raised = _local(request.created_at)
        if stage is Stage.REMIND:
            title = "Yêu cầu duyệt đang chờ bạn quyết"
            body = (
                f"“{_shortened(request.reason)}” chờ quyết từ {raised}, đã"
                f" {timing.remind_after_hours} giờ làm việc."
            )
            link: str | None = approval_link(request.id, request.workspace_id.value)
        else:
            names = await self.people.names(deciders)
            who = (
                f"Người có quyền quyết: {', '.join(names.get(p, '?') for p in deciders)}."
                " Nhờ bạn đôn đốc."
                if deciders
                else "Chưa ai có quyền quyết yêu cầu này: nhờ bạn giao quyền cho một người."
            )
            title = "Yêu cầu duyệt chờ quá lâu"
            body = (
                f"Một yêu cầu duyệt tạo lúc {raised} chưa ai quyết sau"
                f" {timing.escalate_after_hours} giờ làm việc. {who}"
            )
            link = None
        await self.notices.deliver(
            AccessContext(
                tenant_id=request.tenant_id.value,
                workspace_id=request.workspace_id.value,
                principal_id=system_actor(APPROVAL_FOLLOWUPS_LANE).value,
                roles=frozenset(),
                scopes=frozenset(),
                plan_id="background",
            ),
            recipients=recipients,
            source_key=f"platform.approval.{stage.value}:{request.id}",
            title=title,
            body=body,
            link=link,
        )
        recorded = await self.store.record(
            request.tenant_id.value,
            request.workspace_id.value,
            request.id,
            stage,
            recipients,
            now,
            audit=lane_audit_event(
                lane=APPROVAL_FOLLOWUPS_LANE,
                event_id=self.ids.new_uuid(),
                tenant_id=TenantId(request.tenant_id.value),
                workspace_id=WorkspaceId(request.workspace_id.value),
                action=ACTIONS[stage],
                resource_type=_RESOURCE,
                resource_id=str(request.id),
                occurred_at=now,
                details={
                    "approval_type": request.approval_type,
                    "rules": policy.ref,
                    "told": len(recipients),
                },
            ),
        )
        return len(recipients) if recorded else 0


def _shortened(reason: str) -> str:
    text = " ".join(reason.split())
    return text if len(text) <= _REASON_SHOWN else f"{text[: _REASON_SHOWN - 1]}…"


def _local(at: datetime) -> str:
    return f"{at.astimezone(_SHOWN).strftime('%H:%M %d/%m/%Y')} (giờ Việt Nam)"
