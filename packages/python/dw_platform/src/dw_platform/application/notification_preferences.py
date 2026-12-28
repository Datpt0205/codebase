"""A person's choices about pushes, read and written.

The person reads and writes their own, in the workspace they are signed
into, with no scope beyond membership (like `/push`): the table's RLS
narrows every row to the bound tenant, workspace and person. The push lane
asks `decide` for each push it is about to send; a context's follow-ups, which
push on their own, go through `PreferredPush`. The rules are the domain's
(`dw_platform.domain.notification_preferences`); this module carries them
to the store and the lanes.

**Which kinds a person sees** on their profile: the declared kinds they were
sent (their inbox, which the inbox's own 90-day prune bounds) and the ones
they turned off, so the list is what reaches them, not every kind every
context could send.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from dw_kernel.errors import ConflictError, NotFoundError
from dw_kernel.ports import UtcClock
from dw_platform.application.access_context import AccessContext
from dw_platform.domain.notification_preferences import (
    NotificationKinds,
    PushChoices,
    PushDecision,
    QuietHours,
    RequiredReason,
    kind_of,
    push_decision,
)


class NotificationPreferenceStorePort(Protocol):
    async def choices(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> PushChoices:
        """``user_id``'s choices in that workspace, and nobody else's."""
        ...

    async def received_kinds(self, context: AccessContext) -> frozenset[str]:
        """The kinds of the notices in the caller's own inbox here."""
        ...

    async def set_push(self, context: AccessContext, kind: str, push: bool) -> None:
        """The caller's own choice for ``kind``."""
        ...

    async def set_quiet(self, context: AccessContext, quiet: QuietHours | None) -> None:
        """The caller's own quiet hours; None removes them."""
        ...


class NotificationKindChoice(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    push: bool
    # Why it cannot be turned off; None: it can.
    required: RequiredReason | None


class PushPreferencesView(BaseModel):
    model_config = ConfigDict(frozen=True)

    kinds: list[NotificationKindChoice]
    quiet: QuietHours | None


class PushChoiceIn(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    push: bool


@dataclass(frozen=True)
class NotificationPreferences:
    kinds: NotificationKinds
    store: NotificationPreferenceStorePort
    clock: UtcClock

    async def view(self, context: AccessContext) -> PushPreferencesView:
        choices = await self.store.choices(
            context.tenant_id, context.workspace_id, context.principal_id
        )
        shown = (await self.store.received_kinds(context)) | choices.off
        listed = sorted(
            (kind for code in shown if (kind := self.kinds.get(code)) is not None),
            key=lambda kind: kind.code,
        )
        return PushPreferencesView(
            kinds=[
                NotificationKindChoice(
                    code=kind.code,
                    push=kind.required is not None or kind.code not in choices.off,
                    required=kind.required,
                )
                for kind in listed
            ],
            quiet=choices.quiet,
        )

    async def set_push(self, context: AccessContext, code: str, push: bool) -> None:
        kind = self.kinds.get(code)
        if kind is None:
            raise NotFoundError("không có loại thông báo này", details={"kind": code})
        if kind.required is not None and not push:
            raise ConflictError(
                "loại thông báo này không tắt được",
                details={"reason": "required", "required": kind.required},
            )
        await self.store.set_push(context, code, push)

    async def set_quiet(self, context: AccessContext, quiet: QuietHours | None) -> None:
        await self.store.set_quiet(context, quiet)

    async def decide(
        self,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID,
        person: uuid.UUID,
        source_key: str,
    ) -> PushDecision:
        """Whether the push of a notice under ``source_key`` leaves now, by
        the person's choices as they stand now."""
        code = kind_of(source_key)
        choices = await self.store.choices(tenant_id, workspace_id, person)
        return push_decision(self.kinds.get(code), code, choices, self.clock.now())


@dataclass(frozen=True, slots=True)
class _NotPushed:
    reached: int = 0
    removed: int = 0


class _Outcome(Protocol):
    @property
    def reached(self) -> int: ...

    @property
    def removed(self) -> int: ...


class _Pusher(Protocol):
    """`dw_platform.application.web_push.WebPushService.push`."""

    async def push(
        self,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID,
        person: uuid.UUID,
        payload: Mapping[str, object],
    ) -> _Outcome: ...


@dataclass(frozen=True)
class PreferredPush:
    """A sender that pushes on its own (a context's follow-ups, batched per tick),
    held to the person's choices for its one kind. Turned off or quiet now:
    nothing leaves and no device is counted. A push held by quiet hours is
    not sent later (the sender keeps no queue): the inbox holds the notice."""

    inner: _Pusher
    decide: Callable[[uuid.UUID, uuid.UUID, uuid.UUID, str], Awaitable[PushDecision]]
    kind: str

    async def push(
        self,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID,
        person: uuid.UUID,
        payload: Mapping[str, object],
    ) -> _Outcome:
        decision = await self.decide(tenant_id, workspace_id, person, self.kind)
        if decision.action != "send":
            return _NotPushed()
        return await self.inner.push(tenant_id, workspace_id, person, payload)
