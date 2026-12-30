"""Unit tests for the limit in `app/core/error_report_limit.py`."""

from datetime import datetime, timedelta

import allure

from app.core.error_report_limit import ErrorReportLimit
from tests.support.error_reports import REPORT_TIME
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server")]

ERROR_REPORT_LIMIT_STORY = "SECURITY §15"


class _ClockThatCanGoBack:
    """A clock whose time the test sets freely."""

    def __init__(self) -> None:
        self.moment = REPORT_TIME

    def now(self) -> datetime:
        return self.moment


def test_limit_allows_5_reports_of_one_kind_in_one_minute() -> None:
    allure.dynamic.story(ERROR_REPORT_LIMIT_STORY)

    # Arrange
    limit = ErrorReportLimit(ManualClock(REPORT_TIME))

    # Act
    results = [limit.take_place(("ValueError", "a.py:1")) for _ in range(7)]

    # Assert: another place of the same type is another kind.
    assert results == [True] * 5 + [False] * 2
    assert limit.take_place(("ValueError", "a.py:2")) is True


def test_limit_allows_20_reports_in_one_minute() -> None:
    allure.dynamic.story(ERROR_REPORT_LIMIT_STORY)

    # Arrange
    limit = ErrorReportLimit(ManualClock(REPORT_TIME))

    # Act
    results = [limit.take_place(("ValueError", f"a.py:{line}")) for line in range(22)]

    # Assert
    assert results == [True] * 20 + [False] * 2


def test_limit_opens_again_only_after_a_full_minute() -> None:
    allure.dynamic.story(ERROR_REPORT_LIMIT_STORY)

    # Arrange
    clock = ManualClock(REPORT_TIME)
    limit = ErrorReportLimit(clock)
    kind = ("ValueError", "a.py:1")
    for _ in range(5):
        limit.take_place(kind)

    # Act and assert
    clock.move_forward(timedelta(seconds=59))
    assert limit.take_place(kind) is False
    clock.move_forward(timedelta(seconds=1))
    assert limit.take_place(kind) is True


def test_limit_opens_when_clock_was_set_back() -> None:
    allure.dynamic.story(ERROR_REPORT_LIMIT_STORY)

    # Arrange
    clock = _ClockThatCanGoBack()
    limit = ErrorReportLimit(clock)
    kind = ("ValueError", "a.py:1")
    for _ in range(5):
        limit.take_place(kind)

    # Act
    clock.moment -= timedelta(hours=1)

    # Assert
    assert limit.take_place(kind) is True


def test_left_out_count_starts_again_after_it_was_taken() -> None:
    allure.dynamic.story(ERROR_REPORT_LIMIT_STORY)

    # Arrange
    limit = ErrorReportLimit(ManualClock(REPORT_TIME))
    for _ in range(8):
        limit.take_place(("ValueError", "a.py:1"))

    # Act and assert
    assert limit.take_left_out_count() == 3
    assert limit.take_left_out_count() == 0
