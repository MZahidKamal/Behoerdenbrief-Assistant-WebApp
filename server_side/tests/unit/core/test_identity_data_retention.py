"""Unit tests: how long the identity data of a deleted account stays (T-344)."""

from datetime import UTC, date, datetime

import allure
import pytest

from app.core.identity_data_retention import IdentityDataRetention

pytestmark = [allure.feature("users"), allure.story("SECURITY §16.4")]

# Written out here, so a wrong number in the app fails the tests.
RETENTION = IdentityDataRetention(years_after_invoice=8, days_after_deletion=90)


@pytest.mark.parametrize(
    ("deleted_at", "expected_last_day"),
    [
        pytest.param(
            datetime(2026, 5, 4, 10, tzinfo=UTC), date(2026, 8, 2), id="normal_day"
        ),
        # 23:30 UTC is already the next day in Berlin, in winter and in summer.
        pytest.param(
            datetime(2026, 12, 31, 23, 30, tzinfo=UTC),
            date(2027, 4, 1),
            id="new_year_only_in_berlin",
        ),
        pytest.param(
            datetime(2026, 12, 31, 22, 59, tzinfo=UTC),
            date(2027, 3, 31),
            id="old_year_in_both",
        ),
        pytest.param(
            datetime(2026, 7, 14, 22, 0, tzinfo=UTC),
            date(2026, 10, 13),
            id="midnight_of_berlin_in_summer",
        ),
        pytest.param(
            datetime(2028, 2, 29, 12, tzinfo=UTC), date(2028, 5, 29), id="leap_day"
        ),
        pytest.param(
            datetime(2027, 12, 1, 12, tzinfo=UTC),
            date(2028, 2, 29),
            id="ends_on_a_leap_day",
        ),
    ],
)
def test_account_without_invoice_keeps_its_data_for_90_days(
    deleted_at: datetime, expected_last_day: date
) -> None:
    last_day = RETENTION.find_last_day(
        deleted_at=deleted_at, newest_invoice_issued_at=None
    )

    assert last_day == expected_last_day


@pytest.mark.parametrize(
    ("newest_invoice_issued_at", "deleted_at", "expected_last_day"),
    [
        pytest.param(
            datetime(2026, 3, 1, 12, tzinfo=UTC),
            datetime(2026, 5, 4, 10, tzinfo=UTC),
            date(2034, 12, 31),
            id="invoice_in_the_year_of_the_deletion",
        ),
        pytest.param(
            datetime(2026, 12, 31, 22, 59, tzinfo=UTC),
            datetime(2027, 1, 10, 10, tzinfo=UTC),
            date(2034, 12, 31),
            id="last_minute_of_the_berlin_year",
        ),
        pytest.param(
            datetime(2026, 12, 31, 23, 0, tzinfo=UTC),
            datetime(2027, 1, 10, 10, tzinfo=UTC),
            date(2035, 12, 31),
            id="first_minute_of_the_next_berlin_year",
        ),
        pytest.param(
            datetime(2028, 2, 29, 12, tzinfo=UTC),
            datetime(2028, 3, 1, 12, tzinfo=UTC),
            date(2036, 12, 31),
            id="invoice_on_a_leap_day",
        ),
        # The end of the invoice period is near or over: 90 days stay in any case.
        pytest.param(
            datetime(2026, 3, 1, 12, tzinfo=UTC),
            datetime(2034, 10, 2, 12, tzinfo=UTC),
            date(2034, 12, 31),
            id="both_periods_end_on_the_same_day",
        ),
        pytest.param(
            datetime(2026, 3, 1, 12, tzinfo=UTC),
            datetime(2034, 10, 3, 12, tzinfo=UTC),
            date(2035, 1, 1),
            id="deletion_one_day_later",
        ),
        pytest.param(
            datetime(2026, 3, 1, 12, tzinfo=UTC),
            datetime(2040, 6, 1, 12, tzinfo=UTC),
            date(2040, 8, 30),
            id="deletion_long_after_the_last_invoice",
        ),
    ],
)
def test_account_with_invoice_keeps_its_data_for_8_full_years(
    newest_invoice_issued_at: datetime, deleted_at: datetime, expected_last_day: date
) -> None:
    last_day = RETENTION.find_last_day(
        deleted_at=deleted_at, newest_invoice_issued_at=newest_invoice_issued_at
    )

    assert last_day == expected_last_day
