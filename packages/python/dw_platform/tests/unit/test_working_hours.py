"""`WorkingHours.worked`: the working time between two instants, in the zone. A night, a weekend
and the hours outside the day add
nothing; a day the clocks change on counts the hours that passed."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from dw_platform.domain.working_hours import WorkingHours

HANOI = ZoneInfo("Asia/Ho_Chi_Minh")
OFFICE = WorkingHours(
    time_zone="Asia/Ho_Chi_Minh",
    days=("mon", "tue", "wed", "thu", "fri"),
    start="08:00",
    end="17:00",
)
WEEK = timedelta(days=7)


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """A moment of November 2026, local time: the 27th is a Friday."""
    return datetime(2026, 11, day, hour, minute, tzinfo=HANOI)


def test_a_working_day_counts_only_its_hours() -> None:
    assert OFFICE.worked(at(26, 6), at(26, 20), enough=WEEK) == timedelta(hours=9)
    assert OFFICE.worked(at(26, 10), at(26, 12, 30), enough=WEEK) == timedelta(hours=2.5)


def test_a_night_adds_nothing() -> None:
    # 16:00 Thursday to 09:00 Friday: one hour each side of the night.
    assert OFFICE.worked(at(26, 16), at(27, 9), enough=WEEK) == timedelta(hours=2)


def test_a_weekend_adds_nothing() -> None:
    # 16:00 Friday to 09:00 Monday the 30th.
    assert OFFICE.worked(at(27, 16), at(30, 9), enough=WEEK) == timedelta(hours=2)
    # The weekend itself, whole.
    assert OFFICE.worked(at(28, 0), at(30, 0), enough=WEEK) == timedelta()


def test_a_holiday_is_no_working_day_and_adds_nothing() -> None:
    """B38's days off, entered by the admin: a listed weekday is not worked."""
    closed = OFFICE.model_copy(update={"holidays": (date(2026, 11, 30),)})

    assert not closed.is_working_day(date(2026, 11, 30))
    assert closed.is_working_day(date(2026, 12, 1))
    assert not closed.is_open(at(30, 10))
    # 16:00 Friday to 09:00 Tuesday: Monday the 30th is a holiday.
    assert closed.worked(at(27, 16), datetime(2026, 12, 1, 9, tzinfo=HANOI), enough=WEEK) == (
        timedelta(hours=2)
    )
    # A document written before the field reads every listed weekday as worked.
    assert WorkingHours.model_validate(
        {k: v for k, v in OFFICE.model_dump().items() if k != "holidays"}
    ).is_working_day(date(2026, 11, 30))


def test_the_count_is_the_same_whatever_zone_the_instants_are_given_in() -> None:
    since, until = at(26, 16).astimezone(UTC), at(27, 9).astimezone(UTC)
    assert OFFICE.worked(since, until, enough=WEEK) == timedelta(hours=2)


def test_it_stops_at_enough() -> None:
    assert OFFICE.worked(at(2, 8), at(27, 17), enough=timedelta(hours=8)) == timedelta(hours=8)


def test_backwards_is_nothing() -> None:
    assert OFFICE.worked(at(27, 12), at(27, 10), enough=WEEK) == timedelta()


def test_a_day_the_clocks_change_counts_the_hours_that_passed() -> None:
    # 2026-03-08: New York springs forward at 02:00, so 00:00 to 04:00 local
    # is three hours.
    york = WorkingHours(time_zone="America/New_York", days=("sun",), start="00:00", end="04:00")
    zone = ZoneInfo("America/New_York")
    since = datetime(2026, 3, 8, 0, 0, tzinfo=zone)
    until = datetime(2026, 3, 8, 23, 0, tzinfo=zone)
    assert york.worked(since, until, enough=WEEK) == timedelta(hours=3)


@pytest.mark.parametrize(
    "fields",
    [
        {"time_zone": "Mars/Olympus"},
        {"days": ("mon", "mon")},
        {"days": ()},
        {"start": "17:00", "end": "08:00"},
        {"start": "8:00"},
        {"holidays": ("2026-01-01", "2026-01-01")},
    ],
)
def test_a_document_that_does_not_read_is_refused(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        WorkingHours.model_validate({**OFFICE.model_dump(), **fields})


def test_the_end_of_a_span_is_where_the_count_of_it_reaches() -> None:
    """`after` is `worked` read the other way."""
    span = timedelta(hours=13, minutes=30)
    assert OFFICE.day_length == timedelta(hours=9)
    for since in (at(23, 10), at(23, 6), at(27, 15), at(28, 11)):
        end = OFFICE.after(since, span)
        assert end is not None and OFFICE.worked(since, end, enough=WEEK) == span
    # Ended on the hour the office closes, not at the next morning's opening.
    assert OFFICE.after(at(23, 8), OFFICE.day_length) == at(23, 17)
    assert OFFICE.after(at(23, 8), timedelta(days=400)) is None
