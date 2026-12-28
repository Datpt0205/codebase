"""Who work is given to, how they are told, and how it is audited (lifted).

A context owns its case: the assignee column, the version check, which scope
works which kind of case, and the transaction the change is written in. What
every context asks the same way is answered here, once:

- **Who may be given work of scope S here** (`Assignment.eligible`,
  `Assignment.candidates`): the members of the caller's workspace holding S,
  read by `holding`, the function the access context is built from, and
  never a service account (a lane may hold S, but work is given to a
  person). Both read `_offered`, so the list offered and the check made are
  one answer. Offered by name, from the workspace's members only.
- **The notice to the new assignee** (`Assignment.tell`): through the
  platform's inbox, after the commit, idempotent by a source key naming the
  subject and its version. Its words carry ids and the case's own number,
  never an amount: the context writes them under that rule.
- **The audit details** (`assignment_details`): the old and the new assignee,
  in one shape for every context.
- **A support context never assigns** (`refuse_support`): support acts, it
  does not decide whose work a case is. Refused before anything is read,
  whatever scopes its grant stamped.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import permission_denied
from dw_platform.application.directory import WorkspaceMember


class AssignmentHoldersPort(Protocol):
    """The members of a workspace holding any of ``scopes``: the platform's
    `holding`, which builds the access context too."""

    async def holding(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, scopes: frozenset[str]
    ) -> list[uuid.UUID]: ...


class AssignmentDirectoryPort(Protocol):
    async def list_members(self, context: AccessContext) -> list[WorkspaceMember]: ...


class AssignmentNoticePort(Protocol):
    """The platform's inbox: idempotent by ``source_key``."""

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


class AssigneeView(BaseModel):
    """A member the work may be given to."""

    model_config = ConfigDict(frozen=True)

    user_id: uuid.UUID
    display_name: str


def refuse_support(
    context: AccessContext, *, action: str, resource_type: str, resource_id: str
) -> None:
    """A support context never assigns or claims: called before anything is
    read, so the refusal says nothing about the work."""
    if context.support is not None:
        raise permission_denied(action=action, resource_type=resource_type, resource_id=resource_id)


def assignment_details(before: uuid.UUID | None, after: uuid.UUID | None) -> dict[str, str | None]:
    """The audit row's account of the change: who held the work, who holds it
    now (None: nobody)."""
    return {
        "assigned_from": str(before) if before else None,
        "assigned_to": str(after) if after else None,
    }


def assigned_source_key(subject: str, subject_id: uuid.UUID, version: int) -> str:
    """The notice's idempotency key: one notice per subject and version."""
    return f"{subject}.assigned:{subject_id}:{version}"


@dataclass(frozen=True)
class Assignment:
    holders: AssignmentHoldersPort
    directory: AssignmentDirectoryPort
    notices: AssignmentNoticePort

    async def eligible(self, context: AccessContext, works: str) -> frozenset[uuid.UUID]:
        """Who the work of ``works`` may be given to here: the ids
        `candidates` offers, so a check never accepts one the list does not."""
        return frozenset(m.user_id for m in await self._offered(context, works))

    async def candidates(self, context: AccessContext, works: str) -> list[AssigneeView]:
        """Who the work may be given to, by name, sorted as the list shows."""
        return sorted(
            (
                AssigneeView(user_id=m.user_id, display_name=m.display_name)
                for m in await self._offered(context, works)
            ),
            key=lambda m: m.display_name,
        )

    async def _offered(self, context: AccessContext, works: str) -> list[WorkspaceMember]:
        """The one answer: the workspace's members holding ``works``, never
        a service account (a lane may hold the scope, a second worker's holds
        `purchasing.rfq.prepare`, but work is given to a person)."""
        holders = frozenset(
            await self.holders.holding(context.tenant_id, context.workspace_id, frozenset({works}))
        )
        return [
            m
            for m in await self.directory.list_members(context)
            if m.user_id in holders and not m.service
        ]

    async def name_of(self, context: AccessContext, user_id: uuid.UUID) -> str | None:
        """A member's name for a notice; None when they are not one."""
        for member in await self.directory.list_members(context):
            if member.user_id == user_id:
                return member.display_name
        return None

    async def tell(
        self,
        context: AccessContext,
        assignee: uuid.UUID,
        *,
        subject: str,
        subject_id: uuid.UUID,
        version: int,
        title: str,
        body: str,
        link: str,
    ) -> None:
        """The new assignee told, once per ``subject_id`` and ``version``.
        Called after the commit. ``body`` names ids and the case's number
        only, never an amount."""
        await self.notices.deliver(
            context,
            recipients=[assignee],
            source_key=assigned_source_key(subject, subject_id, version),
            title=title,
            body=body,
            link=link,
        )
