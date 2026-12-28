"""A tenant's working hours: a zone, the days and the hours of each.

Lifted from `dw_sales.domain.followups`, where the worker's
reminders wait for them, when the platform's mail-folder watch came to
count working time too: one model, one set of checks, every reader. Each
policy that holds working hours holds its own value of them (a reminder may
go out at any hour while a quiet mailbox counts only the office's), so the
document is per policy and the rules of reading it are here.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Final, Literal, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_FROZEN = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
# `date.weekday()` order: Monday is 0.
WEEKDAYS: Final[tuple[Weekday, ...]] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
# A time of day, `HH:MM`.
CLOCK: Final = r"^([01]\d|2[0-3]):[0-5]\d$"


def clock_time(text: str) -> time:
    """``HH:MM`` as a time of day (validated by the field's pattern)."""
    hours, minutes = text.split(":")
    return time(int(hours), int(minutes))


class WorkingHours(BaseModel):
    """When a reminder may be delivered; outside them it waits."""

    model_config = _FROZEN

    time_zone: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z_]+(/[A-Za-z0-9_+-]+)*$",
        description="Múi giờ của công ty (tên IANA, ví dụ Asia/Ho_Chi_Minh).",
    )
    days: tuple[Weekday, ...] = Field(
        min_length=1,
        max_length=7,
        description="Ngày làm việc: mon, tue, wed, thu, fri, sat, sun.",
    )
    start: str = Field(pattern=CLOCK, description="Giờ bắt đầu làm việc, HH:MM, giờ địa phương.")
    end: str = Field(
        pattern=CLOCK,
        description="Giờ kết thúc làm việc, HH:MM, giờ địa phương; sau giờ bắt đầu.",
    )
    # A day off on a working weekday (B38's calendar, entered by the admin
    # each year). Empty by default: a document written before the field
    # reads every listed weekday as worked, as it did.
    holidays: tuple[date, ...] = Field(
        default=(),
        max_length=60,
        description="Ngày nghỉ lễ (YYYY-MM-DD): không tính là ngày làm việc.",
    )

    @field_validator("time_zone")
    @classmethod
    def _zone_loads(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("not a time zone this host knows") from None
        return value

    @field_validator("days")
    @classmethod
    def _each_day_once(cls, value: tuple[Weekday, ...]) -> tuple[Weekday, ...]:
        if len(set(value)) != len(value):
            raise ValueError("days lists a value twice")
        return value

    @field_validator("holidays")
    @classmethod
    def _each_holiday_once(cls, value: tuple[date, ...]) -> tuple[date, ...]:
        if len(set(value)) != len(value):
            raise ValueError("holidays lists a day twice")
        return value

    @model_validator(mode="after")
    def _start_before_end(self) -> Self:
        if clock_time(self.start) >= clock_time(self.end):
            raise ValueError("working hours start before they end")
        return self

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.time_zone)

    def is_working_day(self, day: date) -> bool:
        return WEEKDAYS[day.weekday()] in self.days and day not in self.holidays

    def is_open(self, now: datetime) -> bool:
        """Whether ``now`` is inside working hours: a working day, from
        ``start`` (included) to ``end`` (excluded), local time."""
        local = now.astimezone(self.zone)
        return self.is_working_day(local.date()) and clock_time(
            self.start
        ) <= local.time() < clock_time(self.end)

    def worked(self, since: datetime, until: datetime, *, enough: timedelta) -> timedelta:
        """The working time from ``since`` to ``until``, counted day by day
        in the zone, and no further than ``enough`` once it is reached (the
        caller only asks whether it was). A night or a day off adds nothing.

        Each day's span is measured in UTC, so a day the clocks change on
        counts the hours that passed, not the ones the wall shows."""
        zone, opens, closes = self.zone, clock_time(self.start), clock_time(self.end)
        total = timedelta()
        day, last = since.astimezone(zone).date(), until.astimezone(zone).date()
        while day <= last and total < enough:
            if self.is_working_day(day):
                lo = max(datetime.combine(day, opens, tzinfo=zone), since).astimezone(UTC)
                hi = min(datetime.combine(day, closes, tzinfo=zone), until).astimezone(UTC)
                if hi > lo:
                    total += hi - lo
            day += timedelta(days=1)
        return min(total, enough)

    @property
    def day_length(self) -> timedelta:
        """One working day: from ``start`` to ``end``."""
        opens, closes = clock_time(self.start), clock_time(self.end)
        return timedelta(hours=closes.hour - opens.hour, minutes=closes.minute - opens.minute)

    def after(self, since: datetime, span: timedelta) -> datetime | None:
        """The instant ``span`` of working time has passed since ``since``;
        None where a year ahead holds too little."""
        zone, opens, closes = self.zone, clock_time(self.start), clock_time(self.end)
        left, day = span, since.astimezone(zone).date()
        for _ in range(366):
            if self.is_working_day(day):
                lo = max(datetime.combine(day, opens, tzinfo=zone), since).astimezone(UTC)
                hi = datetime.combine(day, closes, tzinfo=zone).astimezone(UTC)
                if lo < hi:
                    if left <= hi - lo:
                        return lo + left
                    left -= hi - lo
            day += timedelta(days=1)
        return None
