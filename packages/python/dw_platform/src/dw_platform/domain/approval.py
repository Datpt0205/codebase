"""Approval aggregate: human decisions gating critical side effects (section 11.3).

Invariant: a request is decided exactly once; decisions are immutable facts.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from dw_kernel.errors import ConflictError
from dw_kernel.ids import TenantId, UserId, WorkspaceId

# The scope every decision needs (`ApproveAndResumeService.decide`), besides a
# request's own `required_scope`. Named once: whoever asks "who could decide
# this?" (the inbox's `can_decide`) must ask the question decide enforces.
APPROVALS_DECIDE = "approvals.decide"
# A write into the ERP is approved by the person whose own the ERP user writes it,
# on authority they hold themselves: never on a scope lent for a time. Every context names its the
# ERP write approvals
# under this prefix (`erp_write.sales_order`, `erp_write.purchase_order`).
OWN_AUTHORITY_PREFIX = "erp_write."


def decided_event_type(approval_type: str) -> str:
    """The outbox event a decision on a run-less approval of this type announces.

    One function because two packages name it: the approval flow that writes the
    event and the context that registers a handler for it. Spelt twice, a rename
    on one side leaves the handler waiting for an event nobody sends.

    The event is written for every decision on a run-less approval, whether or
    not any worker registers a handler for its type. The dispatcher claims only
    the types it has a handler for (`dw_worker.consumers.outbox`), so an event
    with none stays in `platform.outbox_events` undelivered, outside the backlog
    gauges too, and no retention rule reads the outbox: it stays until the
    tenant is offboarded (`purge_rows`). That is by design — a handler added
    later finds the history intact — and it means a context that opens
    run-less approvals owes a handler for this type in the worker, or its
    decisions announce to nobody.
    """
    return f"{approval_type}.decided"


def approval_link(approval_id: uuid.UUID, workspace_id: uuid.UUID) -> str:
    """The portal page of one approval, relative to the web app, for a
    notification's `link` (and so for the web push sent from it).

    The workspace rides along so the page can switch to it after sign-in when
    the viewer's last workspace was another one; the page still checks the
    viewer belongs to it, and the API still answers only within the active
    workspace. One function, so every notice links the page the same way.
    """
    return f"/approvals/{approval_id}?workspace={workspace_id}"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class DecisionOutcome(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class ApprovalDecision:
    """Immutable record of one human decision."""

    id: uuid.UUID
    request_id: uuid.UUID
    tenant_id: TenantId
    workspace_id: WorkspaceId
    decided_by: UserId
    outcome: DecisionOutcome
    comment: str
    decided_at: datetime
    # Where the decision was made: `web` (a `zalo` row predates 2026-12-02,
    # when the chat channel was removed).
    channel: str = "web"
    # What the decider gave for the run this decision resumes, beyond the
    # fields above (`approval_flow`): kept with the decision, so a run whose
    # process died before it resumed is resumed with the same answer. None
    # for a run-less approval, and for a decision made before 9d72a85c3703.
    resume_input: Mapping[str, object] | None = None


@dataclass(slots=True)
class ApprovalRequest:
    """A pending question for a human; pauses the workflow that raised it."""

    id: uuid.UUID
    tenant_id: TenantId
    workspace_id: WorkspaceId
    approval_type: str
    requested_by: UserId
    reason: str
    payload: dict[str, object] = field(default_factory=dict)
    run_id: uuid.UUID | None = None
    # The scope a decider must hold besides `approvals.decide`
    # (ADR 0004-approval-decider-stamped-as-required-scope). Stamped once, when the request is
    # raised, from what the node read in policy then; never re-derived, so a policy changed while
    # the request waits does not change who may decide it. None: `approvals.decide` alone.
    required_scope: str | None = None
    status: ApprovalStatus = ApprovalStatus.PENDING
    # Whose turn it is to decide: named by someone who may
    # decide it, or by the nominee before them. Not a permission: every holder
    # of the scopes above may still decide, so a nominee who is away is never
    # a lock. None: nobody was named.
    nominee_id: uuid.UUID | None = None
    created_at: datetime | None = None
    decided_at: datetime | None = None
    version: int = 1

    @property
    def makers(self) -> frozenset[uuid.UUID]:
        """Everyone the raiser named as having made what is being decided.

        The requester is one of them by definition; a case can have more (an
        order's preparer, its the ERP recorder in this round and earlier ones).
        A strict approval type refuses every one of them as its decider.
        Unreadable or absent fails closed: a request whose makers cannot be
        read is decided by nobody, rather than by a maker the parse dropped,
        and a raiser that forgot the key is not read as "the requester alone
        made it" (an empty list is how a raiser says that).
        """
        raw = self.payload.get("makers")
        if not isinstance(raw, list):
            raise ConflictError(
                "approval request names its makers unreadably",
                details={"request_id": str(self.id)},
            )
        try:
            return frozenset(uuid.UUID(str(value)) for value in raw) | {self.requested_by.value}
        except ValueError:
            raise ConflictError(
                "approval request names its makers unreadably",
                details={"request_id": str(self.id)},
            ) from None

    def _require_pending(self) -> None:
        if self.status is not ApprovalStatus.PENDING:
            raise ConflictError(
                "Yêu cầu này đã có người quyết định rồi. Tải lại trang để xem kết quả.",
                details={"request_id": str(self.id), "status": self.status.value},
            )

    def decide(
        self,
        *,
        decision_id: uuid.UUID,
        decided_by: UserId,
        outcome: DecisionOutcome,
        decided_at: datetime,
        comment: str = "",
        channel: str = "web",
    ) -> ApprovalDecision:
        """Apply a human decision; returns the immutable decision record."""
        self._require_pending()
        self.status = (
            ApprovalStatus.APPROVED
            if outcome is DecisionOutcome.APPROVED
            else ApprovalStatus.REJECTED
        )
        self.decided_at = decided_at
        self.version += 1
        return ApprovalDecision(
            id=decision_id,
            request_id=self.id,
            tenant_id=self.tenant_id,
            workspace_id=self.workspace_id,
            decided_by=decided_by,
            outcome=outcome,
            comment=comment,
            decided_at=decided_at,
            channel=channel,
        )

    def nominate(self, nominee: uuid.UUID) -> None:
        """Name whose turn it is. Pending only, and never the requester: the
        person who asked is not the second person a decision needs. Who may
        be named is the application's question (who may decide it); this is
        what holds whoever asks. The version does not move: a nomination
        changes nobody's right to decide, so a code issued on the version a
        decider saw stays good."""
        self._require_pending()
        if nominee == self.requested_by.value:
            raise ConflictError(
                "tách nhiệm: không chuyển yêu cầu cho chính người tạo",
                details={"request_id": str(self.id), "rule": "separation_of_duties"},
            )
        self.nominee_id = nominee

    def cancel(self) -> None:
        self._require_pending()
        self.status = ApprovalStatus.CANCELLED
        self.version += 1
