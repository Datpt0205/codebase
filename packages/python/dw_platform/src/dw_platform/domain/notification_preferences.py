"""What a person chose about the pushes their notices make:
which kinds push, and a quiet time each day.

- **A kind** is a notice's `source_key` up to its first ``:`` (`kind_of`),
  e.g. ``sales.case.assigned``. Each context declares the kinds it sends
  (`NotificationKind`) beside the code that sends them; the composition
  root joins the declarations (`NotificationKinds`). The words for a kind
  are the web's, keyed by its code.
- **The inbox always keeps the notice.** A choice decides only whether the
  push leaves, and when (`push_decision`).
- **Not mutable away:** a kind its context marks required (an approval the
  person must decide, an ERP write in doubt, a change to how they sign in)
  pushes whatever its row says.
- **Quiet hours delay, they do not drop:** a push due inside them leaves when
  they end, under the one inbox tag, so the night's pushes collapse into one
  on the lock screen. They delay every kind, the required ones included: a
  delay is not a notice turned away, and the inbox holds it meanwhile.
- **The zone is the person's own**, stored with their quiet hours: the
  tenant's time zone has no single owner yet (shared ticket 01 owes one).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, Literal, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from dw_platform.domain.working_hours import CLOCK, clock_time

# Why a kind cannot be turned off; the web words each.
RequiredReason = Literal["approval", "erp_write"]
# A kind's code: dotted lower-case words (`kind_of` of every key the
# platform's senders build). The table's CHECK says the same.
KIND_PATTERN: Final = r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$"
KIND_MAX: Final = 100


def kind_of(source_key: str) -> str:
    """The kind of a notice delivered under ``source_key``."""
    return source_key.split(":", 1)[0]


@dataclass(frozen=True, slots=True)
class NotificationKind:
    """A kind of notice a context sends; ``required`` names why it cannot be
    turned off, or None when it can."""

    code: str
    required: RequiredReason | None = None


class NotificationKinds:
    """Every kind the deployment's contexts declare, by code."""

    def __init__(self, *declared: Iterable[NotificationKind]) -> None:
        pattern = re.compile(KIND_PATTERN)
        found: dict[str, NotificationKind] = {}
        for kinds in declared:
            for kind in kinds:
                if len(kind.code) > KIND_MAX or not pattern.fullmatch(kind.code):
                    raise ValueError(f"not a notification kind: {kind.code!r}")
                if kind.code in found:
                    raise ValueError(f"notification kind declared twice: {kind.code}")
                found[kind.code] = kind
        self._kinds = found

    def get(self, code: str) -> NotificationKind | None:
        return self._kinds.get(code)

    def __iter__(self) -> Iterator[NotificationKind]:
        return iter(self._kinds.values())


class QuietHours(BaseModel):
    """A daily time, ``starts`` to ``ends`` local time in ``time_zone``,
    when no push leaves. ``starts`` after ``ends`` spans midnight."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    starts: str = Field(pattern=CLOCK, description="Bắt đầu im lặng, HH:MM.")
    ends: str = Field(pattern=CLOCK, description="Hết im lặng, HH:MM.")
    time_zone: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z_]+(/[A-Za-z0-9_+-]+)*$",
        description="Múi giờ (tên IANA, ví dụ Asia/Ho_Chi_Minh).",
    )

    @field_validator("time_zone")
    @classmethod
    def _zone_loads(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("not a time zone this host knows") from None
        return value

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if self.starts == self.ends:
            raise ValueError("quiet hours start and end at different times")
        return self

    def ends_after(self, now: datetime) -> datetime | None:
        """When the quiet time ``now`` falls in ends (UTC), or None when
        ``now`` is not quiet."""
        zone = ZoneInfo(self.time_zone)
        local = now.astimezone(zone)
        starts, ends, at = clock_time(self.starts), clock_time(self.ends), local.time()
        quiet = starts <= at < ends if starts < ends else at >= starts or at < ends
        if not quiet:
            return None
        day = local.date() if at < ends else local.date() + timedelta(days=1)
        return datetime.combine(day, ends, tzinfo=zone).astimezone(UTC)


@dataclass(frozen=True, slots=True)
class PushChoices:
    """One person's choices in one workspace: the kinds they turned off and
    their quiet hours. Nothing chosen: every kind pushes, at any hour."""

    off: frozenset[str] = frozenset()
    quiet: QuietHours | None = None


@dataclass(frozen=True, slots=True)
class PushDecision:
    """``send`` now, ``skip`` (turned off), or ``later`` at ``at``."""

    action: Literal["send", "skip", "later"]
    at: datetime | None = None


SEND: Final = PushDecision("send")
SKIP: Final = PushDecision("skip")


def push_decision(
    kind: NotificationKind | None, code: str, choices: PushChoices, now: datetime
) -> PushDecision:
    """Whether a push of kind ``code`` leaves now. ``kind`` is its
    declaration (None: no context declares it, so nobody could have turned
    it off on purpose, and it pushes)."""
    if kind is not None and kind.required is None and code in choices.off:
        return SKIP
    if choices.quiet is not None and (end := choices.quiet.ends_after(now)) is not None:
        return PushDecision("later", end)
    return SEND
