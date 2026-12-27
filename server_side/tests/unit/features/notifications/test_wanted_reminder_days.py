"""Unit tests: the days on which a user is reminded (T-317, PRD N-02)."""

from datetime import UTC, date, datetime

import allure
import pytest

from app.core.date_and_time import get_berlin_calendar_day
from app.features.notifications.service import get_wanted_reminder_days

pytestmark = [allure.feature("notifications")]

DAYS_STORY = "N-02"
TODAY = date(2026, 12, 5)


@pytest.mark.parametrize(
    ("deadline", "days_before_deadline", "expected_days"),
    [
        (None, (7, 3, 1), []),
        (date(2026, 12, 4), (7, 3, 1), []),
        (TODAY, (7, 3, 1), []),
        # Tomorrow: the only possible day is today, and today is too late.
        (date(2026, 12, 6), (7, 3, 1), []),
        (date(2026, 12, 7), (7, 3, 1), [date(2026, 12, 6)]),
        (date(2026, 12, 12), (7, 3, 1), [date(2026, 12, 9), date(2026, 12, 11)]),
        (
            date(2026, 12, 13),
            (7, 3, 1),
            [date(2026, 12, 6), date(2026, 12, 10), date(2026, 12, 12)],
        ),
        (date(2027, 2, 3), (60,), []),
        (date(2027, 2, 4), (60,), [date(2026, 12, 6)]),
        (date(2026, 12, 20), (), []),
        (
            date(2026, 12, 20),
            (1, 3, 3, 1),
            [date(2026, 12, 17), date(2026, 12, 19)],
        ),
    ],
    ids=[
        "no_deadline",
        "deadline_over",
        "deadline_today",
        "deadline_tomorrow",
        "deadline_in_two_days",
        "deadline_in_seven_days",
        "deadline_in_eight_days",
        "deadline_in_60_days",
        "deadline_in_61_days",
        "no_days",
        "each_day_once_and_sorted",
    ],
)
def test_wanted_days_are_after_today_and_sorted(
    deadline: date | None,
    days_before_deadline: tuple[int, ...],
    expected_days: list[date],
) -> None:
    allure.dynamic.story(DAYS_STORY)

    wanted_days = get_wanted_reminder_days(deadline, days_before_deadline, TODAY)

    assert wanted_days == expected_days


@pytest.mark.parametrize(
    ("deadline", "expected_day"),
    [
        (date(2027, 3, 2), date(2027, 2, 27)),
        (date(2027, 1, 2), date(2026, 12, 30)),
        # 2028 has a 29 February.
        (date(2028, 3, 3), date(2028, 2, 29)),
        (date(2028, 2, 29), date(2028, 2, 26)),
        # The clocks change on 28 March and on 31 October 2027.
        (date(2027, 3, 30), date(2027, 3, 27)),
        (date(2027, 11, 2), date(2027, 10, 30)),
    ],
    ids=[
        "end_of_february",
        "end_of_the_year",
        "on_29_february",
        "deadline_on_29_february",
        "start_of_summer_time",
        "end_of_summer_time",
    ],
)
def test_wanted_day_counts_calendar_days(deadline: date, expected_day: date) -> None:
    allure.dynamic.story(DAYS_STORY)

    assert get_wanted_reminder_days(deadline, (3,), TODAY) == [expected_day]


@pytest.mark.parametrize(
    ("now", "deadline", "expected_days"),
    [
        # 23:59 and 00:00 in Berlin, first in winter, then in summer.
        (
            datetime(2026, 12, 5, 22, 59, tzinfo=UTC),
            date(2026, 12, 7),
            [date(2026, 12, 6)],
        ),
        (datetime(2026, 12, 5, 23, 0, tzinfo=UTC), date(2026, 12, 7), []),
        (
            datetime(2027, 6, 30, 21, 59, tzinfo=UTC),
            date(2027, 7, 2),
            [date(2027, 7, 1)],
        ),
        (datetime(2027, 6, 30, 22, 0, tzinfo=UTC), date(2027, 7, 2), []),
    ],
    ids=["winter_before", "winter_midnight", "summer_before", "summer_midnight"],
)
def test_today_is_the_day_in_berlin(
    now: datetime, deadline: date, expected_days: list[date]
) -> None:
    allure.dynamic.story(DAYS_STORY)

    today = get_berlin_calendar_day(now)

    assert get_wanted_reminder_days(deadline, (1,), today) == expected_days
