"""Who may decide one approval, by name of member: one answer for whoever
asks it.

The `approval_followups` lane reminds these people, and
an approval is handed over only to one of them. Two
copies of the rule would be two answers, and the day they disagree a person
is handed an approval the lane never reminds, or reminded of one they may
not take (failure-modes #2).

The rule is the one `ApproveAndResumeService.decide` enforces, read from
memberships: the holders of `approvals.decide` and, when the request was
stamped with one, of its `required_scope`; never its requester nor anyone
the raiser named as having made what is decided (`ApprovalRequest.makers`);
and, where its type's guard judges the person (a worker case its decider must
see, a memory review a clearance), only whom that guard admits
(`Admission`), asked with each member's own access as
sign-in would build it. A type whose guard judges the person and cannot say
for whom (an ERP write) admits the holders of its stamp alone, and nobody
where it has none.

Whom an approval waits on (`waiting_on`) is narrower: the nominee alone
while they may still decide it, else every decider. The
lane's first reminder tells them, and a head's workload counts the approval
against each of them.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from dw_kernel.errors import ConflictError
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ApprovalAudience, holds_stamped_scope
from dw_platform.application.identity import MembershipAccess, context_from
from dw_platform.domain.approval import APPROVALS_DECIDE, ApprovalRequest, ApprovalStatus


class HoldersPort(Protocol):
    async def holding(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, scopes: frozenset[str]
    ) -> list[uuid.UUID]:
        """The members holding any of ``scopes``."""
        ...


class DeciderGuardsPort(Protocol):
    def judges_person(self, approval_type: str) -> bool:
        """Whether this type's guard or stamp asks who decides; False: it
        admits every holder, and nobody's access is looked up."""
        ...

    def hands_over(self, approval_type: str) -> bool:
        """Whether this type can say whom it would admit: no guard or stamp
        checks it, each judges the subject alone, or each answers for one
        person (`ApproveAndResumeService.hands_over`)."""
        ...

    async def admits(self, request: ApprovalRequest, person: AccessContext) -> bool:
        """Whether the guard and stamp of ``request``'s type would let
        ``person`` decide it (`ApproveAndResumeService.admits`)."""
        ...


class MemberAccessPort(Protocol):
    async def find_member_access(
        self, user_id: uuid.UUID, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> MembershipAccess | None:
        """The access ``user_id``'s membership of the workspace carries, as
        sign-in builds it; None for none, a locked tenant or a service account."""
        ...


@dataclass
class Admission:
    """Whom an approval's type admits as its decider, by member: the member's access, built from
    their membership, put to
    the type's guard. No access (gone, locked) admits nobody.

    One per call, or per workspace in one tick: it remembers each member's
    access, so a lane asking about many approvals looks each person up once.
    """

    guards: DeciderGuardsPort
    members: MemberAccessPort
    known: dict[tuple[uuid.UUID, uuid.UUID, uuid.UUID], AccessContext | None] = field(
        default_factory=dict
    )

    async def admits(self, request: ApprovalRequest, person: uuid.UUID) -> bool:
        if not self.guards.judges_person(request.approval_type):
            return True
        if not self.guards.hands_over(request.approval_type):
            # Judged by a guard or stamp that cannot say for whom without
            # deciding (an ERP write, signed for its decider's own the ERP
            # user): never handed over, and reminded only to the holders of
            # its stamp, whom `deciders` kept and whose inbox shows it; to
            # nobody where it has no stamp (shared ticket 37's review). Of
            # those, only whom the stamp admits as `decide` reads it: a
            # the ERP write's is never met by a grant.
            if request.required_scope is None:
                return False
            context = await self._access(request, person)
            return context is not None and holds_stamped_scope(context, request)
        context = await self._access(request, person)
        return context is not None and await self.guards.admits(request, context)

    async def _access(self, request: ApprovalRequest, person: uuid.UUID) -> AccessContext | None:
        key = (request.tenant_id.value, request.workspace_id.value, person)
        if key not in self.known:
            access = await self.members.find_member_access(person, key[0], key[1])
            self.known[key] = None if access is None else context_from(access)
        return self.known[key]


async def deciders(
    holders: HoldersPort, request: ApprovalRequest, *, admission: Admission | None
) -> list[uuid.UUID]:
    """Who may decide ``request`` in its own workspace: holders of
    `approvals.decide` and of its stamp, if it has one; never a maker; and
    only whom its type's guard admits. ``admission`` None counts holders
    without asking the guard: say so where it is passed."""
    tenant, workspace = request.tenant_id.value, request.workspace_id.value
    found = await holders.holding(tenant, workspace, frozenset({APPROVALS_DECIDE}))
    if request.required_scope is not None:
        stamped = set(await holders.holding(tenant, workspace, frozenset({request.required_scope})))
        found = [person for person in found if person in stamped]
    left_out = makers(request)
    found = [person for person in found if person not in left_out]
    if admission is None:
        return found
    return [person for person in found if await admission.admits(request, person)]


def makers(request: ApprovalRequest) -> frozenset[uuid.UUID]:
    """The requester and every maker the raiser named; the requester alone
    where the payload names none readably (an unstrict type need not)."""
    try:
        return request.makers
    except ConflictError:
        return frozenset({request.requested_by.value})


def offered_to(audience: ApprovalAudience, request: ApprovalRequest) -> bool:
    """Whether a decision on ``request`` is put in front of the caller: a row
    of "Việc của tôi", a decision block in a chat. Pending, theirs to decide by the checks the
    decision runs
    (`ApprovalAudience.may_decide`), and they made none of it: the requester
    is never offered their own request, whatever its type."""
    return (
        request.status is ApprovalStatus.PENDING
        and audience.may_decide(request)
        and audience.context.principal_id not in makers(request)
    )


def waiting_on(request: ApprovalRequest, may_decide: Sequence[uuid.UUID]) -> list[uuid.UUID]:
    """Whom ``request`` waits on, of ``may_decide`` (its `deciders`): the
    nominee alone while they may still decide it, else every decider."""
    nominee = request.nominee_id
    return [nominee] if nominee is not None and nominee in may_decide else list(may_decide)


@dataclass
class _Remembered:
    """`HoldersPort` asked once per scope set: every approval of one type
    asks the same two questions."""

    holders: HoldersPort
    known: dict[tuple[uuid.UUID, uuid.UUID, frozenset[str]], list[uuid.UUID]] = field(
        default_factory=dict
    )

    async def holding(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, scopes: frozenset[str]
    ) -> list[uuid.UUID]:
        key = (tenant_id, workspace_id, scopes)
        if key not in self.known:
            self.known[key] = await self.holders.holding(tenant_id, workspace_id, scopes)
        return self.known[key]


async def waits_per_person(
    holders: HoldersPort, requests: Iterable[ApprovalRequest]
) -> Counter[uuid.UUID]:
    """How many of ``requests`` wait on each member (`waiting_on` its
    `deciders`). A request nobody may decide counts against nobody."""
    remembered = _Remembered(holders)
    counts: Counter[uuid.UUID] = Counter()
    for request in requests:
        # A count of holders: the guard is not asked for each of them here.
        may_decide = await deciders(remembered, request, admission=None)
        counts.update(waiting_on(request, may_decide))
    return counts
