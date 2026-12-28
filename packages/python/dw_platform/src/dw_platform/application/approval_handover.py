"""Hand a pending approval to a colleague who may decide it too.

An approval is decided by any holder of `approvals.decide` and its stamped
`required_scope`, so before this nobody could say whose turn it was. Handing
it over names that person, `ApprovalRequest.nominee_id`; it does **not**
change who may decide. Any holder still may, so a nominee who is away never
holds the approval up, and nothing here is read by
`ApproveAndResumeService.decide`.

- **Who may hand over:** whoever may decide it (`ApprovalAudience.may_decide`,
  the inbox's `can_decide`), or its current nominee, who may pass the turn on;
  never its requester nor a maker the raiser named, the people
  `approval_deciders.deciders` leaves out. A maker who picked the first
  checker of their own request would be the shape separation of duties
  exists to stop. A request the caller may not see is not found, as
  everywhere else.
- **To whom:** one of `approval_deciders.deciders`: a member of the
  approval's workspace holding `approvals.decide` and its stamp, never its
  requester nor anyone the raiser named as a maker. The same answer the
  `approval_followups` lane reminds, which tells the nominee first.
- **Which types:** a type no decision guard checks, whose guard judges the
  subject alone, or whose guard answers for one person
  (`DeciderGuardsPort.hands_over`): a worker case its
  decider must see and be able to decide, a memory review whose decider is
  cleared for it. Then the candidates and
  the nominee are only the deciders that guard admits, asked with each one's
  own access. A type whose guard or stamp can say neither (an ERP write,
  signed for the decider's own the ERP user) is refused with the reason.
- Pending only; audited (`approval.nominated`) in the write's transaction;
  the nominee is told through `deliver`, with a link to the approval.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from dw_kernel.errors import ConflictError, DomainError, NotFoundError
from dw_kernel.ids import UserId
from dw_kernel.ports import IdGenerator, UtcClock
from dw_platform.application.access_context import AccessContext
from dw_platform.application.approval_deciders import (
    Admission,
    DeciderGuardsPort,
    HoldersPort,
    MemberAccessPort,
    deciders,
    makers,
)
from dw_platform.application.approval_followups import NamesPort, NoticePort
from dw_platform.application.authorization import (
    ApprovalAudience,
    ScopeAuthorizationService,
    permission_denied,
)
from dw_platform.application.ports import PlatformUnitOfWork, PlatformUnitOfWorkFactory
from dw_platform.domain.approval import (
    APPROVALS_DECIDE,
    ApprovalRequest,
    ApprovalStatus,
    approval_link,
)
from dw_platform.domain.audit import AuditEvent

NOMINATED_ACTION: Final = "approval.nominated"
_RESOURCE: Final = "approval_request"
_REASON_SHOWN: Final = 120


class HandoverRefusal(StrEnum):
    """Why the caller may not hand this approval over; the page says it in
    words and the write raises it."""

    DECIDED = "decided"
    MAKER = "maker"
    NOT_A_DECIDER = "not_a_decider"
    TYPE_NOT_HANDED_OVER = "type_not_handed_over"


@dataclass(frozen=True, slots=True)
class Candidate:
    """A member the approval may be handed to."""

    user_id: uuid.UUID
    name: str


@dataclass(frozen=True)
class ApprovalHandover:
    uow_factory: PlatformUnitOfWorkFactory
    types: DeciderGuardsPort
    holders: HoldersPort
    # Each candidate's own access, for the type's guard to judge.
    members: MemberAccessPort
    people: NamesPort
    notices: NoticePort
    clock: UtcClock
    ids: IdGenerator

    def refusal(
        self,
        request: ApprovalRequest,
        context: AccessContext,
        authorization: ScopeAuthorizationService,
    ) -> HandoverRefusal | None:
        """Why ``context`` may not hand ``request`` over, or None: what the
        page shows and what `nominate` enforces, one answer."""
        if request.status is not ApprovalStatus.PENDING:
            return HandoverRefusal.DECIDED
        if context.principal_id in makers(request):
            return HandoverRefusal.MAKER
        if not (
            ApprovalAudience.of(context, authorization).may_decide(request)
            or request.nominee_id == context.principal_id
        ):
            return HandoverRefusal.NOT_A_DECIDER
        if not self.types.hands_over(request.approval_type):
            return HandoverRefusal.TYPE_NOT_HANDED_OVER
        return None

    async def candidates(
        self,
        approval_id: uuid.UUID,
        context: AccessContext,
        authorization: ScopeAuthorizationService,
    ) -> list[Candidate]:
        """Whom ``context`` may hand the approval to, by name."""
        async with self.uow_factory(context) as uow:
            request = await self._found(uow, approval_id, context, authorization)
        self._enforce(request, context, authorization)
        people = await deciders(self.holders, request, admission=self._admission())
        names = await self.people.names(people)
        return sorted(
            (Candidate(person, names.get(person, "?")) for person in people),
            key=lambda candidate: (candidate.name.casefold(), str(candidate.user_id)),
        )

    async def nominate(
        self,
        approval_id: uuid.UUID,
        nominee_id: uuid.UUID,
        context: AccessContext,
        authorization: ScopeAuthorizationService,
    ) -> ApprovalRequest:
        """Name ``nominee_id`` as whose turn it is. Naming the current
        nominee again writes and tells nothing."""
        async with self.uow_factory(context) as uow:
            request = await self._found(uow, approval_id, context, authorization)
            self._enforce(request, context, authorization)
            if nominee_id == request.requested_by.value:
                raise ConflictError(
                    "tách nhiệm: không chuyển yêu cầu cho chính người tạo",
                    details={"approval_id": str(approval_id), "rule": "separation_of_duties"},
                )
            if nominee_id == request.nominee_id:
                return request
            if nominee_id not in await deciders(self.holders, request, admission=self._admission()):
                raise DomainError(
                    "người được chuyển không có quyền quyết yêu cầu này",
                    details={"field": "nominee_id", "rule": "nominee_cannot_decide"},
                )
            previous = request.nominee_id
            request.nominate(nominee_id)
            await uow.approvals.nominate(request)
            event = self._audit(request, context, previous)
            await uow.audit.append(event)
            # Before the commit: a notice that cannot be delivered leaves the
            # turn where it was, rather than with someone never told.
            await self._tell(request, context, event.id)
            await uow.commit()
        return request

    def _admission(self) -> Admission:
        return Admission(self.types, self.members)

    async def names(self, people: list[uuid.UUID]) -> Mapping[uuid.UUID, str]:
        """Display names, for a page naming each approval's nominee."""
        return await self.people.names(people) if people else {}

    @staticmethod
    async def _found(
        uow: PlatformUnitOfWork,
        approval_id: uuid.UUID,
        context: AccessContext,
        authorization: ScopeAuthorizationService,
    ) -> ApprovalRequest:
        request = await uow.approvals.get(
            approval_id,
            workspace_id=context.workspace_id,
            audience=ApprovalAudience.of(context, authorization),
        )
        if request is None:
            raise NotFoundError(
                "Không tìm thấy yêu cầu duyệt này.", details={"approval_id": str(approval_id)}
            )
        return request

    def _enforce(
        self,
        request: ApprovalRequest,
        context: AccessContext,
        authorization: ScopeAuthorizationService,
    ) -> None:
        refused = self.refusal(request, context, authorization)
        if refused is HandoverRefusal.NOT_A_DECIDER:
            raise permission_denied(
                action=APPROVALS_DECIDE, resource_type=_RESOURCE, resource_id=str(request.id)
            )
        if refused is HandoverRefusal.MAKER:
            raise ConflictError(
                "tách nhiệm: người yêu cầu, hay người đã làm việc cần quyết, không chuyển"
                " yêu cầu này cho người khác được",
                details={"approval_id": str(request.id), "rule": refused.value},
            )
        if refused is HandoverRefusal.DECIDED:
            raise ConflictError(
                "Yêu cầu này đã có người quyết định rồi. Tải lại trang để xem kết quả.",
                details={"approval_id": str(request.id), "rule": refused.value},
            )
        if refused is HandoverRefusal.TYPE_NOT_HANDED_OVER:
            raise ConflictError(
                "loại yêu cầu này chưa chuyển cho người khác được: người quyết phải là đúng"
                " người mà loại này cho phép",
                details={
                    "approval_id": str(request.id),
                    "approval_type": request.approval_type,
                    "rule": refused.value,
                },
            )

    def _audit(
        self, request: ApprovalRequest, context: AccessContext, previous: uuid.UUID | None
    ) -> AuditEvent:
        """Identifiers only, like a decision's: the reason and the payload
        stay on the approval, where their readers are authorized."""
        details: dict[str, object] = {
            "approval_type": request.approval_type,
            "nominee_id": str(request.nominee_id),
        }
        if previous is not None:
            details["previous_nominee_id"] = str(previous)
        return AuditEvent(
            id=self.ids.new_uuid(),
            tenant_id=request.tenant_id,
            workspace_id=request.workspace_id,
            actor_id=UserId(context.principal_id),
            action=NOMINATED_ACTION,
            resource_type=_RESOURCE,
            resource_id=str(request.id),
            occurred_at=self.clock.now(),
            run_id=request.run_id,
            details=details,
        )

    async def _tell(self, request: ApprovalRequest, context: AccessContext, key: uuid.UUID) -> None:
        assert request.nominee_id is not None
        by = (await self.people.names([context.principal_id])).get(context.principal_id)
        reason = " ".join(request.reason.split())
        if len(reason) > _REASON_SHOWN:
            reason = f"{reason[: _REASON_SHOWN - 1]}…"
        await self.notices.deliver(
            context,
            recipients=[request.nominee_id],
            source_key=f"platform.approval.nominated:{key}",
            title="Một yêu cầu duyệt được chuyển cho bạn",
            body=(
                f"{by or 'Một đồng nghiệp'} chuyển cho bạn quyết “{reason}”."
                " Người khác có quyền vẫn quyết được."
            ),
            link=approval_link(request.id, request.workspace_id.value),
        )
