"""Time helpers: "now" in UTC, and the Europe/Berlin calendar day and month.

Every time in the app is a UTC datetime with a time zone (RULES §4.5). The
Europe/Berlin time zone is used only to find a calendar day or a calendar
month, for example for monthly limits, deadlines and reminder days
(DATA_MODEL §1). This module is the only place that does this conversion.

Code that needs "now" gets a `Clock` as a parameter. Real code passes
`SystemClock()`. Tests pass a fake clock with a fixed time, so they never
depend on the real date (RULES §10.2).
"""

from dataclasses import dataclass
from datetime import MAXYEAR, UTC, date, datetime, time, timedelta
from typing import Protocol, runtime_checkable
from zoneinfo import ZoneInfo

# The time zone for calendar days and months (DATA_MODEL §1). The time zone
# data comes from the `tzdata` package. So it also works on Windows and in
# the slim Docker image, which have no time zone data of their own
# (MEMORY D-125).
BERLIN_TIME_ZONE = ZoneInfo("Europe/Berlin")

# The first year a `CalendarMonth` may have. Before April 1893 Berlin used
# its own local time (+0:53:28), and in year 1 the UTC start of a month
# would fall before year 1, which Python cannot show. From 1900 on, Berlin
# is always +1:00 or +2:00. The app never needs an older month (MEMORY D-125).
CALENDAR_MONTH_YEAR_MINIMUM = 1900


# `runtime_checkable` lets `isinstance` check a value from the untyped app
# state (`get_clock`). It only checks that a `now` method exists.
@runtime_checkable
class Clock(Protocol):
    """Anything that can tell the current time.

    A function that needs "now" takes a `Clock` parameter instead of calling
    `datetime.now()` itself. So a test can give it any time it needs.
    """

    def now(self) -> datetime:
        """Return the current time as a UTC datetime with a time zone."""
        ...


class SystemClock:
    """The real clock. It reads the time of the computer."""

    def now(self) -> datetime:
        """Return the current time.

        Returns:
            The current time in UTC, with a time zone.
        """
        return datetime.now(UTC)


@dataclass(frozen=True)
class CalendarMonth:
    """One calendar month, for example November 2026.

    Attributes:
        year: The year, 1900 to 9999.
        month: The month number, 1 to 12.

    Raises:
        ValueError: The year or the month is out of range.
    """

    year: int
    month: int

    def __post_init__(self) -> None:
        # Stop a wrong value early, so it cannot give a wrong range later.
        if not CALENDAR_MONTH_YEAR_MINIMUM <= self.year <= MAXYEAR:
            raise ValueError("The year must be between 1900 and 9999.")
        if not 1 <= self.month <= 12:
            raise ValueError("The month must be between 1 and 12.")


@dataclass(frozen=True)
class UtcTimeRange:
    """A half-open time range in UTC: `start <= moment < end`.

    The start belongs to the range. The end does not: it is the first
    moment after the range. So two ranges that follow each other never
    overlap and leave no gap.

    Attributes:
        start: The first moment in the range (UTC).
        end: The first moment after the range (UTC).

    Raises:
        ValueError: `start` or `end` is not in UTC, or `start` is not
            before `end`.
    """

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        # Both ends must be real UTC moments, so a comparison never mixes
        # zones or fails on a naive datetime (RULES §4.5).
        if not (_is_utc(self.start) and _is_utc(self.end)):
            raise ValueError("The start and the end must be in UTC.")

        # An empty or reversed range is always a mistake.
        if self.start >= self.end:
            raise ValueError("The start must be before the end.")

    def contains(self, moment: datetime) -> bool:
        """Tell whether a moment is inside the range.

        Args:
            moment: A datetime with a time zone, in any zone.

        Returns:
            True if `start <= moment < end`.

        Raises:
            ValueError: The datetime has no time zone.
        """
        return self.start <= convert_to_utc(moment) < self.end


@dataclass(frozen=True)
class UtcPeriod:
    """A half-open period in UTC that can be open on each side.

    A list filter uses it: without a first day or a last day, there is no
    border on that side.

    Attributes:
        start: The first moment in the period (UTC), or `None` for no border.
        end: The first moment after the period (UTC), or `None` for no border.
    """

    start: datetime | None
    end: datetime | None


def convert_to_utc(moment: datetime) -> datetime:
    """Check that a datetime has a time zone, and return it in UTC.

    Args:
        moment: A datetime with a time zone, in any zone.

    Returns:
        The same moment in UTC.

    Raises:
        ValueError: The datetime has no time zone (a "naive" datetime).
    """
    # A naive datetime has no time zone, so we cannot know which moment it
    # means. RULES §4.5 does not allow it.
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("The datetime must have a time zone.")

    return moment.astimezone(UTC)


def get_berlin_calendar_day(moment: datetime) -> date:
    """Find the Europe/Berlin calendar day of a moment.

    Example: 2026-10-31 23:30 UTC is already 2026-11-01 in Berlin.

    Args:
        moment: A datetime with a time zone, in any zone.

    Returns:
        The calendar day in Berlin.

    Raises:
        ValueError: The datetime has no time zone.
    """
    return convert_to_utc(moment).astimezone(BERLIN_TIME_ZONE).date()


def get_berlin_calendar_month(moment: datetime) -> CalendarMonth:
    """Find the Europe/Berlin calendar month of a moment (DATA_MODEL §1).

    Args:
        moment: A datetime with a time zone, in any zone.

    Returns:
        The calendar month in Berlin.

    Raises:
        ValueError: The datetime has no time zone, or its year is before 1900.
    """
    berlin_day = get_berlin_calendar_day(moment)
    return CalendarMonth(year=berlin_day.year, month=berlin_day.month)


def get_utc_range_of_berlin_month(month: CalendarMonth) -> UtcTimeRange:
    """Find the UTC start and end of a Europe/Berlin calendar month.

    The range is half-open: `start <= moment < end`. The start is midnight
    in Berlin on the first day of the month. The end is the start of the
    next Berlin month, so a moment exactly at the end belongs to the next
    month (MEMORY D-125). A database query uses it like this:
    `started_at >= start AND started_at < end`.

    Example: November 2026 is 2026-10-31 23:00 UTC to 2026-11-30 23:00 UTC.

    Args:
        month: The Berlin calendar month.

    Returns:
        The range in UTC.

    Raises:
        ValueError: The month after `month` is out of range (after year 9999).
    """
    # The month after December is January of the next year.
    if month.month == 12:
        next_month = CalendarMonth(year=month.year + 1, month=1)
    else:
        next_month = CalendarMonth(year=month.year, month=month.month + 1)

    return UtcTimeRange(
        start=_get_utc_start_of_berlin_day(date(month.year, month.month, 1)),
        end=_get_utc_start_of_berlin_day(date(next_month.year, next_month.month, 1)),
    )


def get_utc_period_of_berlin_days(
    first_day: date | None, last_day: date | None
) -> UtcPeriod:
    """Find the UTC period of a range of Europe/Berlin calendar days.

    Both days belong to the range. The end is midnight in Berlin after the last
    day, so a day with 23 or 25 hours is right too.

    Example: only 2026-07-15 is 2026-07-14 22:00 UTC to 2026-07-15 22:00 UTC.

    Args:
        first_day: The first Berlin day, or `None` for no border.
        last_day: The last Berlin day, or `None` for no border.

    Returns:
        The period in UTC.

    Raises:
        ValueError: The last day is before the first day.
    """
    if first_day is not None and last_day is not None and last_day < first_day:
        raise ValueError("The last day must not be before the first day.")

    return UtcPeriod(
        start=None if first_day is None else _get_utc_start_of_berlin_day(first_day),
        end=(
            None
            if last_day is None
            else _get_utc_start_of_berlin_day(last_day + timedelta(days=1))
        ),
    )


def _is_utc(moment: datetime) -> bool:
    # UTC means a time zone with an offset of exactly zero.
    return moment.tzinfo is not None and moment.utcoffset() == timedelta(0)


def _get_utc_start_of_berlin_day(day: date) -> datetime:
    # Midnight in Berlin. Berlin changes the clock at 02:00 or 03:00, never at
    # midnight, so this time always exists once.
    berlin_midnight = datetime.combine(day, time(), tzinfo=BERLIN_TIME_ZONE)
    return berlin_midnight.astimezone(UTC)
