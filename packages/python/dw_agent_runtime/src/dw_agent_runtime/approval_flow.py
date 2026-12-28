"""Approve/reject a pending approval and resume its paused run.

Bridges platform approvals and the workflow runner: the human decision is
persisted first (aggregate invariant: decided exactly once), then the durable
run resumes with the decision payload. What the payload needs is kept with the
decision, in its transaction, so a process that dies between the two loses
nothing: the worker's `approval_resume` lane finds the run still waiting and
resumes it through `resume_decided`, the same resume from the same payload.

Who may decide is the platform's rule (the platform's ADR 0004, here
ADR 0004-approval-decider-stamped-as-required-scope): `approvals.decide` and,
when the raiser stamped one, the request's own `required_scope`; `platform_admin`
does not pass a stamp. A context checks a decision on its own approvals before
it is recorded, through an `ApprovalDecisionGuard` it registers here, so a
decision the run could not apply is refused while it can still be refused.

An approval with no run has nothing to resume, so its decision is announced
instead: one outbox event, `decided_event_type(approval_type)`, written in the
decision's own transaction. A context that wants a consequence registers a
handler for its type where the worker is composed; this service never learns
which types exist.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC
from typing import Literal, Protocol, runtime_checkable

from dw_agent_runtime.adapters.run_store import (
    RunRecord,
    RunStatus,
    SqlWorkerRunStore,
    WaitingRun,
)
from dw_agent_runtime.context import access_context_from_run
from dw_agent_runtime.contracts import RunContext
from dw_agent_runtime.ports import RunNotWaitingError, WorkflowRunnerPort
from dw_kernel.autonomy import FAIL_CLOSED_LEVEL
from dw_kernel.errors import ConflictError, NotFoundError
from dw_kernel.ids import TenantId, UserId, WorkspaceId
from dw_kernel.ports import IdGenerator, UtcClock
from dw_platform.application.access_context import AccessContext
from dw_platform.application.approval_deciders import makers
from dw_platform.application.authorization import (
    ApprovalAudience,
    ScopeAuthorizationService,
    holds_stamped_scope,
    permission_denied,
)
from dw_platform.application.ports import PlatformUnitOfWorkFactory
from dw_platform.domain.approval import (
    APPROVALS_DECIDE,
    ApprovalDecision,
    ApprovalRequest,
    ApprovalStatus,
    DecisionOutcome,
    decided_event_type,
)
from dw_platform.domain.audit import AuditEvent, lane_audit_event, system_actor
from dw_platform.domain.outbox import OutboxEvent

logger = logging.getLogger(__name__)

DECIDED_EVENT_SCHEMA = "1.0"

# Every decision writes exactly one audit row, in its own transaction, naming
# the decider (approval-audit-and-workspace/01).
DECIDED_ACTION = "approval.decided"
# A run a background lane took up because the process that recorded its
# decision never did, audited as that lane.
RESUME_RECOVERED_ACTION = "run.resume_recovered"


@dataclass(frozen=True, slots=True)
class DecidedRun:
    """A run still waiting on an approval that has been decided."""

    run_id: uuid.UUID
    tenant_id: uuid.UUID
    workspace_id: uuid.UUID
    worker_id: str
    worker_version: str
    graph_version: str


@dataclass(frozen=True, slots=True)
class ProposedDecision:
    """A decision as its decider proposes it, before anything is recorded."""

    approve: bool
    comment: str
    # A reason per item the approval names (a Sales quote's blocking price
    # findings, by finding key). Empty when the approval names none.
    reasons: Mapping[str, str]
    # The version of the subject the decider was shown. The subject's guard
    # refuses a decision made on a version it has since left behind.
    subject_version: int | None


class ApprovalDecisionGuard(Protocol):
    """A context's own check of a decision on one of its approval types.

    Declared here, by the consumer, and satisfied by the context at the
    composition root (`decision_guards`). Called after the decider's scope and
    the separation-of-duties rules, before the decision is recorded: once it
    is recorded the run resumes with it, and a decision the run then refused
    would leave the approval decided and its subject undecided. The run
    applies the decision and checks it again there; this is the same check,
    made while a refusal still costs nothing.

    Raises the platform's errors (403, 404, 409, 422) as the subject would.
    """

    async def check(
        self, request: ApprovalRequest, decision: ProposedDecision, context: AccessContext
    ) -> None: ...


@runtime_checkable
class SubjectOnlyGuard(Protocol):
    """An `ApprovalDecisionGuard` whose answer does not depend on who
    decides: it reads the subject (its state, the version shown) and nothing
    of the decider beyond what the platform already checked (the scopes, the
    makers of a strict type).

    Such a type may be handed to another decider: whoever
    it is handed to, the guard answers the same. A guard that judges the
    person too (a worker case its decider must see; a memory review needs a
    clearance) says so by answering for one person (`EligibilityGuard`).
    A guard that says neither is not handed over: a nominee its guard would
    refuse is told to act and then refused (fail closed).
    """

    @property
    def judges_subject_only(self) -> Literal[True]: ...


@runtime_checkable
class EligibilityGuard(Protocol):
    """A guard, or a stamp, that judges the person deciding and can say for
    one person whether it would let them decide, without deciding.

    Answered from the same code its `check` (or `stamp`) runs on that
    person, so the hand-over, the reminders and the decision cannot
    disagree (failure-modes #2). Only the person is judged: a subject the
    guard would refuse for everyone (a stale version, a decision already
    applied) is the decision's refusal, not this one's. False for any
    refusal of the person; an error it cannot answer through propagates
    (fail closed).
    """

    async def eligible(self, request: ApprovalRequest, person: AccessContext) -> bool: ...


def _longest[T](by_prefix: Mapping[str, T], approval_type: str) -> T | None:
    """What is registered for ``approval_type``: its longest matching prefix."""
    matches = [prefix for prefix in by_prefix if approval_type.startswith(prefix)]
    return by_prefix[max(matches, key=len)] if matches else None


def _subject_only(judge: object) -> bool:
    return isinstance(judge, SubjectOnlyGuard) and judge.judges_subject_only is True


@dataclass(frozen=True)
class DeciderEligibility:
    """Whom an approval's guard and stamp would let decide it, by
    approval-type prefix as `decide` matches them (37).

    `ApproveAndResumeService` answers through one over its own
    `decision_guards` and `decision_stamps`; a process that decides nothing
    (the worker's reminder lane) builds one over each context's
    `EligibilityGuard`. A type admits a person when each of its guard and
    stamp is absent, judges the subject alone, or is an `EligibilityGuard`
    that admits them. Anything else refuses (fail closed).
    """

    guards: Mapping[str, object]
    stamps: Mapping[str, object] = field(default_factory=dict)

    def _judges(self, approval_type: str) -> list[object]:
        found = (_longest(self.guards, approval_type), _longest(self.stamps, approval_type))
        return [judge for judge in found if judge is not None]

    def judges_person(self, approval_type: str) -> bool:
        """Whether admitting someone to this type asks who they are: some
        guard or stamp of it does not judge the subject alone."""
        return not all(_subject_only(judge) for judge in self._judges(approval_type))

    def hands_over(self, approval_type: str) -> bool:
        """Whether this type can say who it would admit."""
        return all(
            _subject_only(judge) or isinstance(judge, EligibilityGuard)
            for judge in self._judges(approval_type)
        )

    async def admits(self, request: ApprovalRequest, person: AccessContext) -> bool:
        """Whether ``person`` would pass this type's guard and stamp."""
        for judge in self._judges(request.approval_type):
            if _subject_only(judge):
                continue
            if not isinstance(judge, EligibilityGuard):
                return False
            if not await judge.eligible(request, person):
                return False
        return True


class ApprovalDecisionStamp(Protocol):
    """What a context signs onto an approval of one of its types, as it is made.

    Declared here, by the consumer, and satisfied by the context at the
    composition root (`decision_stamps`, by approval-type prefix like
    `decision_guards`). Called for an approval only, after the decision is
    built and before anything is written, inside the decision's transaction:
    a raise records nothing, so an approval whose stamp cannot be made (the
    the ERP user cannot be resolved, the write kind is off) stays pending. What
    it returns is carried on the `<type>.decided` event as `stamp`, for the
    context's handler; it must hold identifiers and proofs, never business
    data (the outbox is read by a dispatcher serving every tenant).

    Run-less approvals only: a run resumes with its own payload, and a stamp
    registered for a type that raised one with a run refuses the decision
    rather than drop the stamp (the ERP gateway's token, is the first user).
    """

    async def stamp(
        self, request: ApprovalRequest, decision: ApprovalDecision, context: AccessContext
    ) -> Mapping[str, object]: ...


@dataclass
class ApproveAndResumeService:
    uow_factory: PlatformUnitOfWorkFactory
    runner: WorkflowRunnerPort
    run_store: SqlWorkerRunStore
    clock: UtcClock
    id_generator: IdGenerator
    strict_approval_prefixes: frozenset[str] = frozenset()
    # By approval-type prefix (`"sales."`, or a whole type such as
    # `"memory.review"`), added where a context is wired; the longest matching
    # prefix wins. Checked where the decision is made, before anything is
    # written: a rule the inbox merely hides a button for is a rule a direct
    # POST walks past.
    decision_guards: dict[str, ApprovalDecisionGuard] = field(default_factory=dict)
    # By approval-type prefix too: what a context signs onto an approval of
    # its type in the decision's transaction (`ApprovalDecisionStamp`).
    decision_stamps: dict[str, ApprovalDecisionStamp] = field(default_factory=dict)

    def is_strict(self, approval_type: str) -> bool:
        """Whether this type demands a second person and a written reason.

        Public because the UI has to know before it offers a decision: a form
        that hardcoded the prefixes would be a second copy of this policy, and
        the one it had let approvers submit decisions the server always refused.
        """
        return approval_type.startswith(tuple(self.strict_approval_prefixes))

    def hands_over(self, approval_type: str) -> bool:
        """Whether an approval of this type may be handed to another decider
        (`DeciderGuardsPort`): its guard and stamp
        are absent, judge the subject alone (`SubjectOnlyGuard`), or answer
        for one person (`EligibilityGuard`)."""
        return self._eligibility.hands_over(approval_type)

    def judges_person(self, approval_type: str) -> bool:
        """Whether this type's guard or stamp asks who decides
        (`DeciderGuardsPort`): only then is a person's access looked up."""
        return self._eligibility.judges_person(approval_type)

    async def admits(self, request: ApprovalRequest, person: AccessContext) -> bool:
        """Whether this type's guard and stamp would let ``person`` decide
        ``request`` (`DeciderGuardsPort`). The scopes and
        the makers are `approval_deciders.deciders`' question, not this one."""
        return await self._eligibility.admits(request, person)

    @property
    def _eligibility(self) -> DeciderEligibility:
        return DeciderEligibility(self.decision_guards, self.decision_stamps)

    @staticmethod
    def may_decide(
        request: ApprovalRequest,
        context: AccessContext,
        authorization: ScopeAuthorizationService,
    ) -> bool:
        """Whether the caller's scopes let them decide this request: the same two
        checks `decide` runs (`approvals.decide`, then the stamp), for the inbox
        to lock what the server would refuse. Withdrawing your own request,
        separation of duties and per-type guards are not in it."""
        return ApprovalAudience.of(context, authorization).may_decide(request)

    def refuses_as_maker(self, request: ApprovalRequest, context: AccessContext) -> bool:
        """Whether this type's separation of duties refuses the caller either
        decision, approving or withdrawing, because they made what is decided:
        the check `_enforce_strict_rules` makes, for the inbox to lock and say
        why. Makers named unreadably read as the requester
        alone here; `decide` then refuses everyone, which no lock has to say."""
        return self.is_strict(request.approval_type) and context.principal_id in makers(request)

    def _enforce_strict_rules(
        self, request: ApprovalRequest, comment: str, context: AccessContext
    ) -> None:
        # The requester and every maker the raiser named: a strict type is
        # decided by a second person, and "second" means none of the people
        # who made what is being decided, not only the one who asked.
        if context.principal_id in request.makers:
            raise ConflictError(
                "tách nhiệm: người yêu cầu, hay người đã làm việc cần quyết, không tự quyết được",
                details={
                    "approval_id": str(request.id),
                    "approval_type": request.approval_type,
                    "rule": "maker_checker",
                },
            )
        if not comment.strip():
            raise ConflictError(
                "Loại duyệt này cần ghi lý do.",
                details={"approval_type": request.approval_type},
            )

    async def _resumable_run(
        self, context: AccessContext, request: ApprovalRequest
    ) -> RunRecord | None:
        if request.run_id is None:
            return None
        record = await self.run_store.get(
            self._run_context_for(context, request.run_id), request.run_id
        )
        if record.status is not RunStatus.WAITING_APPROVAL:
            raise ConflictError(
                "Lượt chạy này không còn chờ duyệt. Tải lại trang.",
                details={
                    "approval_id": str(request.id),
                    "run_id": str(request.run_id),
                    "status": record.status.value,
                },
            )
        if not self.runner.hosts(
            worker_id=record.worker_id,
            worker_version=record.worker_version,
            graph_version=record.graph_version,
        ):
            raise ConflictError(
                "this service does not run the graph that owns the approval",
                details={
                    "approval_id": str(request.id),
                    "worker_id": record.worker_id,
                    "worker_version": record.worker_version,
                    "graph_version": record.graph_version,
                },
            )
        return record

    async def decide(
        self,
        *,
        approval_id: uuid.UUID,
        approve: bool,
        comment: str,
        context: AccessContext,
        authorization: ScopeAuthorizationService,
        approved_action_ids: list[str] | None = None,
        reasons: Mapping[str, str] | None = None,
        subject_version: int | None = None,
    ) -> ApprovalRequest:
        """Decide, then resume the run."""
        async with self.uow_factory(context) as uow:
            # Narrowed to the caller's workspace by the repository: RLS on
            # approval_requests narrows by tenant only. Another workspace's
            # request is not found, before any scope check, write or resume.
            # So is a stamped request the caller may neither decide nor asked
            # for (ADR 0004-approval-decider-stamped-as-required-scope, amendment 2026-10-07): the
            # inbox does not list it, and a refusal here would tell them it exists and what it
            # needs.
            request = await uow.approvals.get(
                approval_id,
                workspace_id=context.workspace_id,
                audience=ApprovalAudience.of(context, authorization),
            )
            if request is None:
                raise NotFoundError(
                    "Không tìm thấy yêu cầu duyệt này.", details={"approval_id": str(approval_id)}
                )
            # Approving is the decision that needs the right; WITHDRAWING your
            # own request is not. A seller who asks the assistant to do
            # something and then changes their mind must not have to find a
            # manager to take it back — without this the request sits pending
            # forever and its run stays parked (measured 2026-09-08: a sales
            # role got `permission_denied` on Reject as well as Approve).
            # The read moves above the gate so we know whose request it is;
            # it is tenant-scoped by RLS and workspace-scoped by the read above.
            if approve or request.requested_by.value != context.principal_id:
                # The scope the request was raised under: `approvals.decide`
                # unless its raiser named its own.
                await authorization.require(
                    context=context,
                    action=APPROVALS_DECIDE,
                    resource_type="approval_request",
                    resource_id=str(approval_id),
                )
                # Who may decide THIS request, stamped when it was raised
                # (ADR 0004-approval-decider-stamped-as-required-scope) and read from the row, never
                # from today's policy. NOT through `require`: its admin rule would let a platform
                # operator decide a business approval. The inbox
                # reads the same `holds_stamped_scope`; and this sits before any
                # write or resume, so a refusal leaves the request pending and
                # the run parked.
                if not holds_stamped_scope(context, request):
                    raise permission_denied(
                        action=str(request.required_scope),
                        resource_type="approval_request",
                        resource_id=str(approval_id),
                    )
            if self.is_strict(request.approval_type):
                self._enforce_strict_rules(request, comment, context)
            proposal = ProposedDecision(
                approve=approve,
                comment=comment,
                reasons=dict(reasons or {}),
                subject_version=subject_version,
            )
            guard = self._guard_for(request.approval_type)
            if guard is not None:
                await guard.check(request, proposal, context)
            record = await self._resumable_run(context, request)

            decision = request.decide(
                decision_id=self.id_generator.new_uuid(),
                decided_by=UserId(context.principal_id),
                outcome=DecisionOutcome.APPROVED if approve else DecisionOutcome.REJECTED,
                decided_at=self.clock.now().astimezone(UTC),
                comment=comment,
                channel="web",
            )
            if record is not None:
                given: dict[str, object] = {
                    "reasons": dict(proposal.reasons),
                    "subject_version": proposal.subject_version,
                }
                if approved_action_ids is not None:
                    given["approved_action_ids"] = approved_action_ids
                decision = replace(decision, resume_input=given)
            stamp = await self._stamp(request, decision, context) if approve else None
            await uow.approvals.save(request)
            await uow.approvals.add_decision(decision)
            if request.run_id is None:
                await uow.outbox.add(self._decided_event(request, decision, stamp))
            # Before the commit, in the decision's transaction: a decision with
            # no trail, or a trail for a decision rolled back, is not possible.
            await uow.audit.append(self._decided_audit(request, decision))
            await uow.commit()

        if record is not None:
            try:
                await self._resume(context.tenant_id, record, decision)
            except RunNotWaitingError:
                # The worker's lane took it up first. The decision is recorded
                # and being applied, which is what the decider asked for.
                logger.info("a decided run was resumed elsewhere", extra={"run": str(record.id)})
        return request

    async def resume_decided(self, run: DecidedRun, *, lane: str) -> bool:
        """Resume a run whose decision was recorded and never taken up; False
        when it is not waiting any more, or its approval is not decided.

        For the worker's lane, which names itself: the run resumes with its
        requester's authority and the decider's answer, as `decide` resumes
        it, and the audit row says the lane did the taking up. Everything is
        read again here, under the run's own tenant and workspace.
        """
        scope = RunContext(
            run_id=run.run_id,
            tenant_id=run.tenant_id,
            workspace_id=run.workspace_id,
            actor_id=system_actor(lane).value,
            worker_id=run.worker_id,
            worker_version=run.worker_version,
            channel="web",
            plan_id="system",
            roles=frozenset(),
            scopes=frozenset(),
            trace_id=f"lookup-{run.run_id.hex[:12]}",
        )
        record = await self.run_store.get(scope, run.run_id)
        if record.status is not RunStatus.WAITING_APPROVAL or record.approval_request_id is None:
            return False
        # Read as the requester, who always sees their own request.
        context = access_context_from_run(self._resumed_context(run.tenant_id, record, "web"))
        async with self.uow_factory(context) as uow:
            decision = await uow.approvals.latest_decision(
                record.approval_request_id,
                workspace_id=record.workspace_id,
                audience=ApprovalAudience(context=context, holds_decide=False),
            )
        if decision is None or decision.resume_input is None:
            return False
        try:
            await self._resume(run.tenant_id, record, decision)
        except RunNotWaitingError:
            return False
        except Exception:
            await self._audit_recovered(context, record, lane, "failed")
            raise
        await self._audit_recovered(context, record, lane, "resumed")
        return True

    async def _resume(
        self, tenant_id: uuid.UUID, record: RunRecord, decision: ApprovalDecision
    ) -> None:
        await self.runner.resume(
            run_context=self._resumed_context(tenant_id, record, decision.channel),
            run_id=record.id,
            resume_payload={
                # What the decider gave: the reasons, the version shown, the
                # actions approved. First, so it never replaces a field below.
                **(decision.resume_input or {}),
                # Which approval was decided: the run row names it too, but a
                # graph that records a decision it could not apply has only
                # its context and this payload to name it with.
                "approval_id": str(decision.request_id),
                "approved": decision.outcome is DecisionOutcome.APPROVED,
                "comment": decision.comment,
                # Who decided, from the decision's own row, which took it from
                # their verified context. The run resumes with the requester's
                # authority, so a graph that records the decider has no other
                # way to learn it; never copied from the approval's payload,
                # which is the graph's own interrupt value.
                "decided_by": str(decision.decided_by.value),
            },
        )

    @staticmethod
    def _resumed_context(tenant_id: uuid.UUID, record: RunRecord, channel: str) -> RunContext:
        return RunContext(
            run_id=record.id,
            thread_id=record.thread_id,
            tenant_id=tenant_id,
            # The run's workspace, from its row, never the decider's:
            # what the resumed graph reads and writes is the run's.
            workspace_id=record.workspace_id,
            actor_id=record.requested_by,
            worker_id=record.worker_id,
            worker_version=record.worker_version,
            # Where the decision came from, so the resumed graph knows.
            channel=channel,
            # Authority comes from the run, not from whoever is
            # approving it. Separation of duties guarantees they are
            # different people, so reading it from the approver's
            # context handed their scopes to the requester's agent.
            plan_id=record.actor_plan_id,
            roles=record.actor_roles,
            scopes=record.actor_scopes,
            clearance=record.actor_clearance,
            # Same reason as the roles and scopes above: the run
            # resumes with the reach it started with, not with the
            # approver's. Omitting these resumed with no owner limit
            # at all, which widens rather than narrows.
            record_visibility=record.actor_record_visibility,
            visible_owners=record.actor_visible_owners,
            # The autonomy the run started with, from its row — never
            # re-resolved from the tenant's ceiling today, and never the
            # approver's. A run started before 0006 has no stamp; it
            # resumes at None, which the policy reads as ask-everything.
            autonomy_level=record.autonomy_level,
            autonomy_ceiling=record.autonomy_level or FAIL_CLOSED_LEVEL,
            approval_policy_version=record.approval_policy_version,
            trace_id=f"resume-{record.id.hex[:12]}",
        )

    async def _audit_recovered(
        self, context: AccessContext, record: RunRecord, lane: str, outcome: str
    ) -> None:
        async with self.uow_factory(context) as uow:
            await uow.audit.append(
                lane_audit_event(
                    lane=lane,
                    event_id=self.id_generator.new_uuid(),
                    tenant_id=TenantId(context.tenant_id),
                    workspace_id=WorkspaceId(context.workspace_id),
                    action=RESUME_RECOVERED_ACTION,
                    resource_type="worker_run",
                    resource_id=str(record.id),
                    run_id=record.id,
                    details={
                        "approval_id": str(record.approval_request_id),
                        "outcome": outcome,
                    },
                    occurred_at=self.clock.now().astimezone(UTC),
                )
            )
            await uow.commit()

    async def waiting(
        self, context: AccessContext, *, worker_id: str, subject_ref: str
    ) -> list[WaitingRun]:
        """The runs about one subject parked on an approval, in the caller's
        workspace: how a page showing the subject finds what it waits on."""
        return await self.run_store.waiting_for_subject(
            context.tenant_id,
            workspace_id=context.workspace_id,
            worker_id=worker_id,
            subject_ref=subject_ref,
        )

    async def withdraw(
        self,
        context: AccessContext,
        *,
        worker_id: str,
        subject_ref: str,
        lane: str | None = None,
    ) -> int:
        """Cancel what a subject waits on, once it moved on without a decision.

        Not a decision, and no scope is asked for here: the context calls this
        after it authorized the caller to move the subject (a quote priced
        again, an order revised), and leaving the approval open would only
        invite a decision on something that is no longer there. The approval
        is cancelled first, so nobody can decide it, then its run is settled
        as cancelled. One already decided is left to its decision. Returns how
        many were withdrawn. ``lane``: a background lane moved the subject,
        and the withdrawal is audited as that lane, never as a
        person.
        """
        withdrawn = 0
        for waiting in await self.waiting(context, worker_id=worker_id, subject_ref=subject_ref):
            async with self.uow_factory(context) as uow:
                # Read as the run's requester, who raised the approval and always
                # sees it (ADR 0004-approval-decider-stamped-as-required-scope amendment): the
                # caller moving the subject may not be among those a stamped request is shown to,
                # and an approval left pending here would park its run for good.
                request = await uow.approvals.get(
                    waiting.approval_request_id,
                    workspace_id=context.workspace_id,
                    audience=ApprovalAudience(
                        context=context.model_copy(
                            update={
                                "principal_id": waiting.requested_by,
                                "roles": frozenset(),
                                "scopes": frozenset(),
                            }
                        ),
                        holds_decide=False,
                    ),
                )
                if request is None or request.status is not ApprovalStatus.PENDING:
                    continue
                request.cancel()
                await uow.approvals.save(request)
                event_id = self.id_generator.new_uuid()
                at = self.clock.now().astimezone(UTC)
                details: dict[str, object] = {"approval_type": request.approval_type}
                await uow.audit.append(
                    AuditEvent(
                        id=event_id,
                        tenant_id=TenantId(context.tenant_id),
                        workspace_id=WorkspaceId(context.workspace_id),
                        actor_id=UserId(context.principal_id),
                        action="approval.withdrawn",
                        resource_type="approval_request",
                        resource_id=str(request.id),
                        run_id=waiting.run_id,
                        details=details,
                        occurred_at=at,
                    )
                    if lane is None
                    else lane_audit_event(
                        lane=lane,
                        event_id=event_id,
                        tenant_id=TenantId(context.tenant_id),
                        workspace_id=WorkspaceId(context.workspace_id),
                        action="approval.withdrawn",
                        resource_type="approval_request",
                        resource_id=str(request.id),
                        run_id=waiting.run_id,
                        details=details,
                        occurred_at=at,
                    )
                )
                await uow.commit()
            await self.runner.withdraw(
                run_context=self._run_context_for(
                    context, waiting.run_id, worker_id=worker_id, subject_ref=subject_ref
                ),
                run_id=waiting.run_id,
            )
            withdrawn += 1
        return withdrawn

    def _guard_for(self, approval_type: str) -> ApprovalDecisionGuard | None:
        return _longest(self.decision_guards, approval_type)

    async def _stamp(
        self, request: ApprovalRequest, decision: ApprovalDecision, context: AccessContext
    ) -> Mapping[str, object] | None:
        matches = [
            prefix for prefix in self.decision_stamps if request.approval_type.startswith(prefix)
        ]
        if not matches:
            return None
        if request.run_id is not None:
            raise ConflictError(
                "this approval type is stamped when decided, and only a run-less one can be",
                details={"approval_id": str(request.id), "approval_type": request.approval_type},
            )
        return await self.decision_stamps[max(matches, key=len)].stamp(request, decision, context)

    def _decided_event(
        self,
        request: ApprovalRequest,
        decision: ApprovalDecision,
        stamp: Mapping[str, object] | None = None,
    ) -> OutboxEvent:
        """Identifiers and the outcome only. The comment and the request's payload
        stay where their readers are authorized: the outbox is read by a
        dispatcher that serves every tenant, not by a person with a scope.
        A context's stamp, when its type has one, rides along (`decision_stamps`)."""
        payload: dict[str, object] = {
            "approval_id": str(request.id),
            "decision_id": str(decision.id),
            "outcome": decision.outcome.value,
            "decided_by": str(decision.decided_by.value),
        }
        if stamp is not None:
            payload["stamp"] = dict(stamp)
        return OutboxEvent(
            id=self.id_generator.new_uuid(),
            tenant_id=request.tenant_id,
            workspace_id=request.workspace_id,
            event_type=decided_event_type(request.approval_type),
            schema_version=DECIDED_EVENT_SCHEMA,
            aggregate_id=request.id,
            occurred_at=decision.decided_at,
            payload=payload,
            actor_id=decision.decided_by.value,
        )

    def _decided_audit(self, request: ApprovalRequest, decision: ApprovalDecision) -> AuditEvent:
        """The decider, never the run's requester (who `run.resumed` names), and
        identifiers and codes only: the comment and the payload can carry
        business data, and their readers are authorized on `approval_decisions`
        and `approval_requests`, not on the audit log."""
        return AuditEvent(
            id=self.id_generator.new_uuid(),
            tenant_id=request.tenant_id,
            workspace_id=request.workspace_id,
            actor_id=decision.decided_by,
            action=DECIDED_ACTION,
            resource_type="approval_request",
            resource_id=str(request.id),
            occurred_at=decision.decided_at,
            run_id=request.run_id,
            details={
                "approval_type": request.approval_type,
                "outcome": decision.outcome.value,
                "decision_id": str(decision.id),
                # The requester taking their own request back (allowed without
                # `approvals.decide`, and only on a type that is not strict).
                "withdrawn": decision.outcome is DecisionOutcome.REJECTED
                and decision.decided_by == request.requested_by,
            },
        )

    def _run_context_for(
        self,
        context: AccessContext,
        run_id: uuid.UUID,
        *,
        worker_id: str = "unknown",
        subject_ref: str | None = None,
    ) -> RunContext:
        return RunContext(
            run_id=run_id,
            tenant_id=context.tenant_id,
            workspace_id=context.workspace_id,
            actor_id=context.principal_id,
            worker_id=worker_id,
            worker_version="0.0.0",
            channel="web",
            plan_id=context.plan_id,
            roles=context.roles,
            scopes=context.scopes,
            clearance=context.clearance,
            trace_id=f"lookup-{run_id.hex[:12]}",
            subject_ref=subject_ref,
        )
