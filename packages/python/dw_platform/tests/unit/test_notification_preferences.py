"""A person's choices about pushes: which kinds push, the
required ones that cannot be turned off, quiet hours that delay to their
end, and the service that reads and writes them."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from dw_kernel.errors import ConflictError, NotFoundError
from dw_platform.application.access_context import AccessContext
from dw_platform.application.notification_kinds import PLATFORM_NOTIFICATION_KINDS
from dw_platform.application.notification_preferences import (
    NotificationPreferences,
    PreferredPush,
)
from dw_platform.domain.notification_preferences import (
    SEND,
    SKIP,
    NotificationKind,
    NotificationKinds,
    PushChoices,
    PushDecision,
    QuietHours,
    kind_of,
    push_decision,
)

pytestmark = pytest.mark.unit

ASSIGNED = NotificationKind("sales.case.assigned")
ASKED = NotificationKind("purchasing.approval.asked", "approval")
KINDS = NotificationKinds((ASSIGNED, ASKED), PLATFORM_NOTIFICATION_KINDS)
NIGHT = QuietHours(starts="22:00", ends="07:00", time_zone="Asia/Ho_Chi_Minh")
# 23:30 in Vietnam (UTC+7) and the 07:00 after it.
LATE = datetime(2026, 11, 28, 16, 30, tzinfo=UTC)
MORNING = datetime(2026, 11, 29, 0, 0, tzinfo=UTC)


def test_a_kind_is_the_key_up_to_its_first_colon() -> None:
    assert kind_of("sales.case.assigned:abc:3") == "sales.case.assigned"
    assert kind_of("platform.approval.remind:2026-11-28T10:00") == "platform.approval.remind"
    assert kind_of("no_colon") == "no_colon"


def test_a_kind_declared_twice_or_misshapen_refuses_to_start() -> None:
    with pytest.raises(ValueError, match="twice"):
        NotificationKinds((ASSIGNED,), (NotificationKind("sales.case.assigned"),))
    with pytest.raises(ValueError, match="not a notification kind"):
        NotificationKinds((NotificationKind("Sales Case"),))


@pytest.mark.parametrize(
    ("now", "end"),
    [
        (LATE, MORNING),
        # 02:00 local, the same night's end.
        (datetime(2026, 11, 28, 19, 0, tzinfo=UTC), MORNING),
        # 22:00 sharp is quiet; 07:00 sharp is not.
        (datetime(2026, 11, 28, 15, 0, tzinfo=UTC), MORNING),
        (MORNING, None),
        (datetime(2026, 11, 28, 5, 0, tzinfo=UTC), None),
    ],
)
def test_quiet_hours_across_midnight_end_at_the_next_morning(
    now: datetime, end: datetime | None
) -> None:
    assert NIGHT.ends_after(now) == end


def test_quiet_hours_inside_one_day() -> None:
    lunch = QuietHours(starts="12:00", ends="13:00", time_zone="Asia/Ho_Chi_Minh")
    at_noon = datetime(2026, 11, 28, 5, 30, tzinfo=UTC)
    assert lunch.ends_after(at_noon) == datetime(2026, 11, 28, 6, 0, tzinfo=UTC)
    assert lunch.ends_after(LATE) is None


def test_quiet_hours_refuse_an_empty_span_and_an_unknown_zone() -> None:
    with pytest.raises(ValidationError):
        QuietHours(starts="07:00", ends="07:00", time_zone="Asia/Ho_Chi_Minh")
    with pytest.raises(ValidationError):
        QuietHours(starts="22:00", ends="07:00", time_zone="Mars/Olympus")
    with pytest.raises(ValidationError):
        QuietHours(starts="24:00", ends="07:00", time_zone="Asia/Ho_Chi_Minh")


def test_a_kind_turned_off_is_skipped_and_one_left_on_is_sent() -> None:
    off = PushChoices(off=frozenset({ASSIGNED.code}))
    assert push_decision(ASSIGNED, ASSIGNED.code, off, LATE) == SKIP
    assert push_decision(ASKED, ASKED.code, off, LATE) == SEND


def test_a_required_kind_pushes_whatever_its_row_says() -> None:
    off = PushChoices(off=frozenset({ASKED.code}))
    assert push_decision(ASKED, ASKED.code, off, LATE) == SEND


def test_quiet_hours_delay_every_kind_the_required_ones_included() -> None:
    quiet = PushChoices(quiet=NIGHT)
    later = PushDecision("later", MORNING)
    assert push_decision(ASSIGNED, ASSIGNED.code, quiet, LATE) == later
    assert push_decision(ASKED, ASKED.code, quiet, LATE) == later
    assert push_decision(ASSIGNED, ASSIGNED.code, quiet, MORNING) == SEND


def test_a_kind_no_context_declares_pushes_whatever_a_row_says() -> None:
    choices = PushChoices(off=frozenset({"retired.kind"}))
    assert push_decision(None, "retired.kind", choices, LATE) == SEND


# ---------------------------------------------------------------- service --


@dataclass
class _Store:
    off: set[str] = field(default_factory=set)
    on: set[str] = field(default_factory=set)
    quiet: QuietHours | None = None
    received: frozenset[str] = frozenset()
    asked_for: list[tuple[uuid.UUID, uuid.UUID, uuid.UUID]] = field(default_factory=list)

    async def choices(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> PushChoices:
        self.asked_for.append((tenant_id, workspace_id, user_id))
        return PushChoices(off=frozenset(self.off), quiet=self.quiet)

    async def received_kinds(self, context: AccessContext) -> frozenset[str]:
        return self.received

    async def set_push(self, context: AccessContext, kind: str, push: bool) -> None:
        (self.on if push else self.off).add(kind)
        (self.off if push else self.on).discard(kind)

    async def set_quiet(self, context: AccessContext, quiet: QuietHours | None) -> None:
        self.quiet = quiet


@dataclass(frozen=True)
class _Clock:
    at: datetime = LATE

    def now(self) -> datetime:
        return self.at


def _context() -> AccessContext:
    return AccessContext(
        tenant_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        principal_id=uuid.uuid4(),
        roles=frozenset(),
        scopes=frozenset(),
        plan_id="professional",
    )


def _service(store: _Store, at: datetime = LATE) -> NotificationPreferences:
    return NotificationPreferences(kinds=KINDS, store=store, clock=_Clock(at))


async def test_an_unknown_kind_is_not_found_and_a_required_one_refused_off() -> None:
    store = _Store()
    service = _service(store)
    with pytest.raises(NotFoundError):
        await service.set_push(_context(), "made.up", False)
    with pytest.raises(ConflictError) as refused:
        await service.set_push(_context(), ASKED.code, False)
    assert refused.value.details["required"] == "approval"
    assert store.off == set()
    # On again is always allowed.
    await service.set_push(_context(), ASKED.code, True)
    await service.set_push(_context(), ASSIGNED.code, False)
    assert store.off == {ASSIGNED.code}


async def test_the_page_lists_the_declared_kinds_received_or_turned_off() -> None:
    store = _Store(
        off={"platform.outbox.exhausted"},
        received=frozenset({ASSIGNED.code, ASKED.code, "never.declared"}),
        quiet=NIGHT,
    )
    view = await _service(store).view(_context())
    assert [(k.code, k.push, k.required) for k in view.kinds] == [
        ("platform.outbox.exhausted", False, None),
        ("purchasing.approval.asked", True, "approval"),
        ("sales.case.assigned", True, None),
    ]
    assert view.quiet == NIGHT


async def test_decide_reads_the_person_s_choices_for_the_notice_s_kind_now() -> None:
    store = _Store(off={ASSIGNED.code})
    service = _service(store)
    tenant, workspace, person = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    assert await service.decide(tenant, workspace, person, "sales.case.assigned:x:1") == SKIP
    assert store.asked_for == [(tenant, workspace, person)]
    store.quiet = NIGHT
    assert await service.decide(tenant, workspace, person, "purchasing.approval.asked:y") == (
        PushDecision("later", MORNING)
    )


@dataclass(frozen=True)
class _Outcome:
    reached: int
    removed: int = 0


@dataclass
class _Pusher:
    sent: list[uuid.UUID] = field(default_factory=list)

    async def push(
        self,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID,
        person: uuid.UUID,
        payload: Mapping[str, object],
    ) -> _Outcome:
        self.sent.append(person)
        return _Outcome(1)


@pytest.mark.parametrize(
    ("store", "sent"),
    [(_Store(), True), (_Store(off={ASSIGNED.code}), False), (_Store(quiet=NIGHT), False)],
)
async def test_a_sender_that_pushes_itself_is_held_to_the_choices(
    store: _Store, sent: bool
) -> None:
    inner = _Pusher()
    push = PreferredPush(inner=inner, decide=_service(store).decide, kind=ASSIGNED.code)
    person = uuid.uuid4()
    outcome = await push.push(uuid.uuid4(), uuid.uuid4(), person, {"title": "x"})
    assert (inner.sent == [person]) is sent
    assert outcome.reached == (1 if sent else 0)
