"""Unit tests: UTC time, the clocks and the Berlin calendar in `core/date_and_time.py`.

Every datetime is UTC with a time zone (RULES §4.5). Calendar days and months
are Europe/Berlin days and months (DATA_MODEL §1). In 2026 Berlin changes to
summer time on 29 March at 01:00 UTC, and back to winter time on 25 October
at 01:00 UTC. So Berlin midnight is 23:00 UTC in winter and 22:00 UTC in
summer.
"""

from datetime import UTC, date, datetime, timedelta

import allure
import pytest

from app.core.date_and_time import (
    BERLIN_TIME_ZONE,
    CalendarMonth,
    SystemClock,
    UtcPeriod,
    UtcTimeRange,
    convert_to_utc,
    get_berlin_calendar_day,
    get_berlin_calendar_month,
    get_utc_period_of_berlin_days,
    get_utc_range_of_berlin_month,
)
from tests.support.fixed_clock import FixedClock
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server")]

# The rules these tests check. No PRD id applies (RULES §10.3, MEMORY D-119).
UTC_STORY = "RULES §4.5"
BERLIN_CALENDAR_STORY = "DATA_MODEL §1"
CLOCK_STORY = "RULES §10.2"


def test_system_clock_returns_current_utc_time_when_now_is_called() -> None:
    allure.dynamic.story(CLOCK_STORY)

    # Arrange
    before = datetime.now(UTC)

    # Act
    moment = SystemClock().now()

    # Assert
    after = datetime.now(UTC)
    assert moment.utcoffset() == timedelta(0)
    assert before <= moment <= after


def test_fixed_clock_returns_given_moment_in_utc_when_berlin_time_is_given() -> None:
    allure.dynamic.story(CLOCK_STORY)

    # Arrange
    berlin_moment = datetime(2026, 7, 1, 0, 0, tzinfo=BERLIN_TIME_ZONE)
    clock = FixedClock(berlin_moment)

    # Act
    moment = clock.now()

    # Assert
    assert moment == datetime(2026, 6, 30, 22, 0, tzinfo=UTC)
    assert moment.tzinfo is UTC


def test_fixed_clock_raises_value_error_when_moment_is_naive() -> None:
    allure.dynamic.story(UTC_STORY)

    # Act and assert
    with pytest.raises(ValueError, match="time zone"):
        FixedClock(datetime(2026, 7, 1, 0, 0))  # noqa: DTZ001 - naive on purpose


def test_manual_clock_returns_given_moment_in_utc_when_berlin_time_is_given() -> None:
    allure.dynamic.story(CLOCK_STORY)

    # Arrange
    berlin_moment = datetime(2026, 7, 1, 0, 0, tzinfo=BERLIN_TIME_ZONE)
    clock = ManualClock(berlin_moment)

    # Act
    moment = clock.now()

    # Assert
    assert moment == datetime(2026, 6, 30, 22, 0, tzinfo=UTC)
    assert moment.tzinfo is UTC


def test_manual_clock_tells_later_moment_when_moved_forward() -> None:
    allure.dynamic.story(CLOCK_STORY)

    # Arrange
    clock = ManualClock(datetime(2026, 12, 5, 12, 0, tzinfo=UTC))

    # Act: zero is allowed and changes nothing.
    clock.move_forward(timedelta(minutes=9, seconds=59))
    clock.move_forward(timedelta(0))
    clock.move_forward(timedelta(seconds=1))

    # Assert
    assert clock.now() == datetime(2026, 12, 5, 12, 10, tzinfo=UTC)


def test_manual_clock_raises_value_error_when_moved_back() -> None:
    allure.dynamic.story(CLOCK_STORY)

    # Arrange
    start = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    clock = ManualClock(start)

    # Act and assert: the time stays the same.
    with pytest.raises(ValueError, match="only move forward"):
        clock.move_forward(timedelta(seconds=-1))
    assert clock.now() == start


def test_manual_clock_raises_value_error_when_moment_is_naive() -> None:
    allure.dynamic.story(UTC_STORY)

    # Act and assert
    with pytest.raises(ValueError, match="time zone"):
        ManualClock(datetime(2026, 7, 1, 0, 0))  # noqa: DTZ001 - naive on purpose


def test_convert_to_utc_returns_same_moment_in_utc_when_berlin_time_is_given() -> None:
    allure.dynamic.story(UTC_STORY)

    # Arrange
    berlin_moment = datetime(2026, 1, 15, 12, 0, tzinfo=BERLIN_TIME_ZONE)

    # Act
    utc_moment = convert_to_utc(berlin_moment)

    # Assert
    assert utc_moment == datetime(2026, 1, 15, 11, 0, tzinfo=UTC)
    assert utc_moment.tzinfo is UTC


def test_convert_to_utc_raises_value_error_when_moment_is_naive() -> None:
    allure.dynamic.story(UTC_STORY)

    # Act and assert
    with pytest.raises(ValueError, match="time zone"):
        convert_to_utc(datetime(2026, 1, 15, 12, 0))  # noqa: DTZ001 - naive on purpose


@pytest.mark.parametrize(
    ("utc_moment", "expected_berlin_day"),
    [
        # Winter time (+1:00): Berlin midnight is 23:00 UTC.
        (datetime(2026, 1, 31, 22, 59, 59, tzinfo=UTC), date(2026, 1, 31)),
        (datetime(2026, 1, 31, 23, 0, tzinfo=UTC), date(2026, 2, 1)),
        # Summer time (+2:00): Berlin midnight is 22:00 UTC.
        (datetime(2026, 6, 30, 21, 59, 59, tzinfo=UTC), date(2026, 6, 30)),
        (datetime(2026, 6, 30, 22, 0, tzinfo=UTC), date(2026, 7, 1)),
        # New Year's Eve: the Berlin year changes one hour before UTC.
        (datetime(2026, 12, 31, 22, 59, 59, tzinfo=UTC), date(2026, 12, 31)),
        (datetime(2026, 12, 31, 23, 0, tzinfo=UTC), date(2027, 1, 1)),
    ],
    ids=[
        "winter-before-midnight",
        "winter-at-midnight",
        "summer-before-midnight",
        "summer-at-midnight",
        "new-year-before-midnight",
        "new-year-at-midnight",
    ],
)
def test_get_berlin_calendar_day_returns_berlin_day_when_moment_is_near_midnight(
    utc_moment: datetime, expected_berlin_day: date
) -> None:
    allure.dynamic.story(BERLIN_CALENDAR_STORY)

    # Act
    berlin_day = get_berlin_calendar_day(utc_moment)

    # Assert
    assert berlin_day == expected_berlin_day


@pytest.mark.parametrize(
    ("utc_moment", "expected_berlin_day"),
    [
        # Summer time starts: midnight before the change is still 23:00 UTC.
        (datetime(2026, 3, 28, 22, 59, 59, tzinfo=UTC), date(2026, 3, 28)),
        (datetime(2026, 3, 28, 23, 0, tzinfo=UTC), date(2026, 3, 29)),
        # Around the change itself (01:00 UTC), the day stays the same.
        (datetime(2026, 3, 29, 0, 59, 59, tzinfo=UTC), date(2026, 3, 29)),
        (datetime(2026, 3, 29, 1, 0, tzinfo=UTC), date(2026, 3, 29)),
        # Midnight after the change is 22:00 UTC.
        (datetime(2026, 3, 29, 21, 59, 59, tzinfo=UTC), date(2026, 3, 29)),
        (datetime(2026, 3, 29, 22, 0, tzinfo=UTC), date(2026, 3, 30)),
        # Winter time starts: midnight before the change is still 22:00 UTC.
        (datetime(2026, 10, 24, 21, 59, 59, tzinfo=UTC), date(2026, 10, 24)),
        (datetime(2026, 10, 24, 22, 0, tzinfo=UTC), date(2026, 10, 25)),
        # Berlin lives 02:00 to 03:00 twice; both times are 25 October.
        (datetime(2026, 10, 25, 0, 30, tzinfo=UTC), date(2026, 10, 25)),
        (datetime(2026, 10, 25, 1, 30, tzinfo=UTC), date(2026, 10, 25)),
        # Midnight after the change is 23:00 UTC.
        (datetime(2026, 10, 25, 22, 59, 59, tzinfo=UTC), date(2026, 10, 25)),
        (datetime(2026, 10, 25, 23, 0, tzinfo=UTC), date(2026, 10, 26)),
    ],
    ids=[
        "summer-start-midnight-before",
        "summer-start-midnight-at",
        "summer-start-change-before",
        "summer-start-change-at",
        "summer-start-next-midnight-before",
        "summer-start-next-midnight-at",
        "winter-start-midnight-before",
        "winter-start-midnight-at",
        "winter-start-first-two-thirty",
        "winter-start-second-two-thirty",
        "winter-start-next-midnight-before",
        "winter-start-next-midnight-at",
    ],
)
def test_get_berlin_calendar_day_returns_berlin_day_when_daylight_saving_changes(
    utc_moment: datetime, expected_berlin_day: date
) -> None:
    allure.dynamic.story(BERLIN_CALENDAR_STORY)

    # Act
    berlin_day = get_berlin_calendar_day(utc_moment)

    # Assert
    assert berlin_day == expected_berlin_day


def test_get_berlin_calendar_day_raises_value_error_when_moment_is_naive() -> None:
    allure.dynamic.story(UTC_STORY)

    # Act and assert
    with pytest.raises(ValueError, match="time zone"):
        get_berlin_calendar_day(datetime(2026, 1, 15, 12, 0))  # noqa: DTZ001 - naive on purpose


@pytest.mark.parametrize(
    ("utc_moment", "expected_month"),
    [
        (datetime(2026, 10, 31, 22, 59, 59, tzinfo=UTC), CalendarMonth(2026, 10)),
        (datetime(2026, 10, 31, 23, 0, tzinfo=UTC), CalendarMonth(2026, 11)),
        (datetime(2026, 12, 31, 23, 0, tzinfo=UTC), CalendarMonth(2027, 1)),
    ],
    ids=["october-last-second", "november-first-second", "january-next-year"],
)
def test_get_berlin_calendar_month_returns_berlin_month_when_moment_is_at_month_change(
    utc_moment: datetime, expected_month: CalendarMonth
) -> None:
    allure.dynamic.story(BERLIN_CALENDAR_STORY)

    # Act
    month = get_berlin_calendar_month(utc_moment)

    # Assert
    assert month == expected_month


@pytest.mark.parametrize(
    ("month", "expected_start", "expected_end", "expected_hours"),
    [
        # Winter time all month: 30 days of 24 hours.
        (
            CalendarMonth(2026, 11),
            datetime(2026, 10, 31, 23, 0, tzinfo=UTC),
            datetime(2026, 11, 30, 23, 0, tzinfo=UTC),
            720,
        ),
        # Summer time starts: the month has one hour less.
        (
            CalendarMonth(2026, 3),
            datetime(2026, 2, 28, 23, 0, tzinfo=UTC),
            datetime(2026, 3, 31, 22, 0, tzinfo=UTC),
            743,
        ),
        # Winter time starts: the month has one hour more.
        (
            CalendarMonth(2026, 10),
            datetime(2026, 9, 30, 22, 0, tzinfo=UTC),
            datetime(2026, 10, 31, 23, 0, tzinfo=UTC),
            745,
        ),
        # December: the end is in the next year.
        (
            CalendarMonth(2026, 12),
            datetime(2026, 11, 30, 23, 0, tzinfo=UTC),
            datetime(2026, 12, 31, 23, 0, tzinfo=UTC),
            744,
        ),
        # The first allowed month.
        (
            CalendarMonth(1900, 1),
            datetime(1899, 12, 31, 23, 0, tzinfo=UTC),
            datetime(1900, 1, 31, 23, 0, tzinfo=UTC),
            744,
        ),
    ],
    ids=[
        "november",
        "march-summer-time",
        "october-winter-time",
        "december",
        "first-allowed",
    ],
)
def test_get_utc_range_of_berlin_month_returns_utc_start_and_end_when_month_is_given(
    month: CalendarMonth,
    expected_start: datetime,
    expected_end: datetime,
    expected_hours: int,
) -> None:
    allure.dynamic.story(BERLIN_CALENDAR_STORY)

    # Act
    time_range = get_utc_range_of_berlin_month(month)

    # Assert
    assert time_range.start == expected_start
    assert time_range.end == expected_end
    assert time_range.end - time_range.start == timedelta(hours=expected_hours)


@pytest.mark.parametrize(
    ("first_day", "last_day", "expected_period"),
    [
        (None, None, UtcPeriod(start=None, end=None)),
        # One summer day: Berlin is 2 hours before UTC.
        (
            date(2026, 7, 15),
            date(2026, 7, 15),
            UtcPeriod(
                start=datetime(2026, 7, 14, 22, 0, tzinfo=UTC),
                end=datetime(2026, 7, 15, 22, 0, tzinfo=UTC),
            ),
        ),
        # The day with 23 hours and the day with 25 hours.
        (
            date(2026, 3, 29),
            date(2026, 3, 29),
            UtcPeriod(
                start=datetime(2026, 3, 28, 23, 0, tzinfo=UTC),
                end=datetime(2026, 3, 29, 22, 0, tzinfo=UTC),
            ),
        ),
        (
            date(2026, 10, 25),
            date(2026, 10, 25),
            UtcPeriod(
                start=datetime(2026, 10, 24, 22, 0, tzinfo=UTC),
                end=datetime(2026, 10, 25, 23, 0, tzinfo=UTC),
            ),
        ),
        (
            date(2026, 1, 1),
            None,
            UtcPeriod(start=datetime(2025, 12, 31, 23, 0, tzinfo=UTC), end=None),
        ),
        (
            None,
            date(2026, 12, 31),
            UtcPeriod(start=None, end=datetime(2026, 12, 31, 23, 0, tzinfo=UTC)),
        ),
    ],
    ids=["open", "summer", "23-hours", "25-hours", "only-first", "only-last"],
)
def test_get_utc_period_of_berlin_days_includes_both_days(
    first_day: date | None, last_day: date | None, expected_period: UtcPeriod
) -> None:
    allure.dynamic.story("API_DESIGN §1.4")

    assert get_utc_period_of_berlin_days(first_day, last_day) == expected_period


def test_get_utc_period_of_berlin_days_raises_when_last_is_before_first() -> None:
    allure.dynamic.story("API_DESIGN §1.4")

    with pytest.raises(ValueError, match="must not be before"):
        get_utc_period_of_berlin_days(date(2026, 5, 2), date(2026, 5, 1))


def test_get_utc_range_of_berlin_month_includes_start_when_moment_is_at_start() -> None:
    allure.dynamic.story(BERLIN_CALENDAR_STORY)

    # Arrange
    time_range = get_utc_range_of_berlin_month(CalendarMonth(2026, 11))

    # Act
    contains_start = time_range.contains(time_range.start)
    contains_last_moment = time_range.contains(
        time_range.end - timedelta(microseconds=1)
    )

    # Assert
    assert contains_start is True
    assert contains_last_moment is True


def test_get_utc_range_of_berlin_month_excludes_end_when_moment_is_at_end() -> None:
    allure.dynamic.story(BERLIN_CALENDAR_STORY)

    # Arrange
    november_range = get_utc_range_of_berlin_month(CalendarMonth(2026, 11))
    december_range = get_utc_range_of_berlin_month(CalendarMonth(2026, 12))
    moment_at_end = november_range.end

    # Act
    in_november = november_range.contains(moment_at_end)
    in_december = december_range.contains(moment_at_end)
    berlin_month = get_berlin_calendar_month(moment_at_end)

    # Assert
    assert in_november is False
    assert in_december is True
    assert berlin_month == CalendarMonth(2026, 12)
    assert december_range.start == november_range.end


def test_get_utc_range_of_berlin_month_raises_value_error_when_no_next_month() -> None:
    allure.dynamic.story(BERLIN_CALENDAR_STORY)

    # Act and assert
    with pytest.raises(ValueError, match="year"):
        get_utc_range_of_berlin_month(CalendarMonth(9999, 12))


@pytest.mark.parametrize(
    ("year", "month"),
    [(1899, 12), (10000, 1), (2026, 0), (2026, 13)],
    ids=["year-too-small", "year-too-large", "month-zero", "month-thirteen"],
)
def test_calendar_month_raises_value_error_when_value_is_out_of_range(
    year: int, month: int
) -> None:
    allure.dynamic.story(BERLIN_CALENDAR_STORY)

    # Act and assert
    with pytest.raises(ValueError, match="must be between"):
        CalendarMonth(year, month)


def test_utc_time_range_contains_raises_value_error_when_moment_is_naive() -> None:
    allure.dynamic.story(UTC_STORY)

    # Arrange
    time_range = get_utc_range_of_berlin_month(CalendarMonth(2026, 11))

    # Act and assert
    with pytest.raises(ValueError, match="time zone"):
        time_range.contains(datetime(2026, 11, 15, 12, 0))  # noqa: DTZ001 - naive on purpose


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (
            datetime(2026, 11, 1, 0, 0),  # noqa: DTZ001 - naive on purpose
            datetime(2026, 12, 1, 0, 0, tzinfo=UTC),
        ),
        (
            datetime(2026, 11, 1, 0, 0, tzinfo=UTC),
            datetime(2026, 12, 1, 0, 0, tzinfo=BERLIN_TIME_ZONE),
        ),
    ],
    ids=["naive-start", "berlin-end"],
)
def test_utc_time_range_raises_value_error_when_start_or_end_is_not_utc(
    start: datetime, end: datetime
) -> None:
    allure.dynamic.story(UTC_STORY)

    # Act and assert
    with pytest.raises(ValueError, match="must be in UTC"):
        UtcTimeRange(start=start, end=end)


@pytest.mark.parametrize(
    "end",
    [datetime(2026, 11, 1, 0, 0, tzinfo=UTC), datetime(2026, 10, 1, 0, 0, tzinfo=UTC)],
    ids=["same-as-start", "before-start"],
)
def test_utc_time_range_raises_value_error_when_start_is_not_before_end(
    end: datetime,
) -> None:
    allure.dynamic.story(UTC_STORY)

    # Arrange
    start = datetime(2026, 11, 1, 0, 0, tzinfo=UTC)

    # Act and assert
    with pytest.raises(ValueError, match="before the end"):
        UtcTimeRange(start=start, end=end)
