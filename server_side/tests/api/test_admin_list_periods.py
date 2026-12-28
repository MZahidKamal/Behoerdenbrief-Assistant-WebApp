"""API tests: `from` and `to` of the lists for admins (API_DESIGN §1.4).

Three lists share the rule: transactions count `started_at`, invoices
`issued_at` and the audit log `created_at`. Every time is written out in UTC, so
the tests do not repeat the calculation of the app.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import allure
import pytest

from app.features.admin.models import AdminAuditLog
from app.features.billing.constants import InvoiceStatus, SubscriptionStatus
from tests.factories.billing import build_invoice
from tests.factories.transactions import build_transaction
from tests.support.admin_lists import (
    AUDIT_LOGS_PATH,
    INVOICES_PATH,
    TRANSACTIONS_PATH,
    AdminListTest,
)
from tests.support.admin_requests import read_audit_rows
from tests.support.database_rows import save_and_commit_rows, save_subscription_of_user

pytestmark = [allure.feature("admin")]

STORY = "API_DESIGN §1.4"
ONE_SECOND = timedelta(seconds=1)


async def _save_transactions(list_test: AdminListTest, moments: list[datetime]) -> None:
    await save_and_commit_rows(
        list_test.engine,
        *[
            build_transaction(list_test.admin_user_id, started_at=moment)
            for moment in moments
        ],
    )


async def _save_invoices(list_test: AdminListTest, moments: list[datetime]) -> None:
    subscription_id = await save_subscription_of_user(
        list_test.engine, list_test.admin_user_id, SubscriptionStatus.ACTIVE
    )
    await save_and_commit_rows(
        list_test.engine,
        *[
            build_invoice(list_test.admin_user_id, subscription_id, issued_at=moment)
            for moment in moments
        ],
    )


async def _save_audit_entries(
    list_test: AdminListTest, moments: list[datetime]
) -> None:
    await save_and_commit_rows(
        list_test.engine,
        *[
            AdminAuditLog(
                admin_user_id=list_test.admin_user_id,
                action_type="create",
                target_table="plans",
                created_at=moment,
            )
            for moment in moments
        ],
    )


@dataclass(frozen=True)
class ListWithPeriod:
    """One list: its path, the field that the period counts and how to fill it."""

    path: str
    time_field: str
    save: Callable[[AdminListTest, list[datetime]], Awaitable[None]]


LISTS = [
    ListWithPeriod(TRANSACTIONS_PATH, "started_at", _save_transactions),
    ListWithPeriod(INVOICES_PATH, "issued_at", _save_invoices),
    ListWithPeriod(AUDIT_LOGS_PATH, "created_at", _save_audit_entries),
]
parametrize_lists = pytest.mark.parametrize(
    "tested_list", LISTS, ids=["transactions", "invoices", "audit-logs"]
)


async def _read_times(
    list_test: AdminListTest, tested_list: ListWithPeriod, period: dict[str, str]
) -> list[datetime]:
    response = await list_test.get(tested_list.path, period)
    assert response.status_code == 200
    return [
        datetime.fromisoformat(item[tested_list.time_field])
        for item in response.json()["items"]
    ]


@parametrize_lists
@pytest.mark.parametrize(
    ("day", "first_second", "last_second"),
    [
        # Berlin is 1 hour before UTC in winter and 2 hours in summer.
        (
            "2026-01-15",
            datetime(2026, 1, 14, 23, 0, 0, tzinfo=UTC),
            datetime(2026, 1, 15, 22, 59, 59, tzinfo=UTC),
        ),
        (
            "2026-07-15",
            datetime(2026, 7, 14, 22, 0, 0, tzinfo=UTC),
            datetime(2026, 7, 15, 21, 59, 59, tzinfo=UTC),
        ),
        # The clock goes forward, so this day has 23 hours.
        (
            "2026-03-29",
            datetime(2026, 3, 28, 23, 0, 0, tzinfo=UTC),
            datetime(2026, 3, 29, 21, 59, 59, tzinfo=UTC),
        ),
        # The clock goes back, so this day has 25 hours.
        (
            "2026-10-25",
            datetime(2026, 10, 24, 22, 0, 0, tzinfo=UTC),
            datetime(2026, 10, 25, 22, 59, 59, tzinfo=UTC),
        ),
    ],
    ids=["winter", "summer", "23-hours", "25-hours"],
)
async def test_list_has_exactly_the_berlin_day_when_from_and_to_are_equal(
    admin_list_test: AdminListTest,
    tested_list: ListWithPeriod,
    day: str,
    first_second: datetime,
    last_second: datetime,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange: the first and the last second of the day, and the ones outside.
    await tested_list.save(
        admin_list_test,
        [
            first_second - ONE_SECOND,
            first_second,
            last_second,
            last_second + ONE_SECOND,
        ],
    )

    # Act
    times = await _read_times(admin_list_test, tested_list, {"from": day, "to": day})

    # Assert: the newest first.
    assert times == [last_second, first_second]


@parametrize_lists
async def test_list_is_open_on_the_side_without_a_day(
    admin_list_test: AdminListTest, tested_list: ListWithPeriod
) -> None:
    allure.dynamic.story(STORY)

    # Arrange: noon on three days in a row, and a range over two of them.
    noons = [datetime(2026, 5, day, 12, 0, tzinfo=UTC) for day in (1, 2, 3)]
    await tested_list.save(admin_list_test, noons)

    # Act
    since_second = await _read_times(
        admin_list_test, tested_list, {"from": "2026-05-02"}
    )
    until_second = await _read_times(admin_list_test, tested_list, {"to": "2026-05-02"})
    two_days = await _read_times(
        admin_list_test, tested_list, {"from": "2026-05-01", "to": "2026-05-02"}
    )
    without_period = await _read_times(admin_list_test, tested_list, {})

    # Assert
    assert since_second == [noons[2], noons[1]]
    assert until_second == [noons[1], noons[0]]
    assert two_days == [noons[1], noons[0]]
    assert without_period == [noons[2], noons[1], noons[0]]


@parametrize_lists
@pytest.mark.parametrize(
    ("period", "pointer", "code"),
    [
        ({"from": "2026-05-02", "to": "2026-05-01"}, "/query/to", "out_of_range"),
        ({"from": "1999-12-31"}, "/query/from", "out_of_range"),
        ({"to": "2101-01-01"}, "/query/to", "out_of_range"),
        ({"to": "9999-12-31"}, "/query/to", "out_of_range"),
        ({"from": "0001-01-01"}, "/query/from", "out_of_range"),
        ({"from": "2026-02-30"}, "/query/from", "invalid_format"),
        ({"from": "1767225600"}, "/query/from", "invalid_format"),
        ({"to": "2026-05-01T00:00:00Z"}, "/query/to", "invalid_format"),
        ({"to": ""}, "/query/to", "invalid_format"),
    ],
    ids=[
        "to-before-from",
        "too-early",
        "too-late",
        "last-day-of-python",
        "first-day-of-python",
        "no-real-day",
        "seconds",
        "with-a-time",
        "empty",
    ],
)
async def test_list_returns_422_and_logs_nothing_when_the_period_is_wrong(
    admin_list_test: AdminListTest,
    tested_list: ListWithPeriod,
    period: dict[str, str],
    pointer: str,
    code: str,
) -> None:
    allure.dynamic.story(STORY)

    # Act
    response = await admin_list_test.get(tested_list.path, period)

    # Assert: only an invoice view would write an entry, and a refused one not.
    assert response.status_code == 422
    assert response.json().get("code") == "validation_failed"
    assert [
        (error["pointer"], error["code"]) for error in response.json()["errors"]
    ] == [(pointer, code)]
    assert (
        await read_audit_rows(admin_list_test.engine, admin_list_test.admin_user_id)
        == []
    )


@parametrize_lists
async def test_list_allows_the_first_and_the_last_possible_day(
    admin_list_test: AdminListTest, tested_list: ListWithPeriod
) -> None:
    allure.dynamic.story(STORY)

    # Act
    response = await admin_list_test.get(
        tested_list.path, {"from": "2000-01-01", "to": "2100-12-31"}
    )

    # Assert
    assert response.status_code == 200


async def test_invoice_without_a_date_is_only_in_a_list_without_a_period(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("AD-09")

    # Arrange: a draft and an open invoice.
    issued_at = datetime(2026, 5, 1, 12, 0, tzinfo=UTC)
    subscription_id = await save_subscription_of_user(
        admin_list_test.engine,
        admin_list_test.admin_user_id,
        SubscriptionStatus.ACTIVE,
    )
    await save_and_commit_rows(
        admin_list_test.engine,
        build_invoice(
            admin_list_test.admin_user_id, subscription_id, InvoiceStatus.DRAFT
        ),
        build_invoice(
            admin_list_test.admin_user_id, subscription_id, issued_at=issued_at
        ),
    )

    # Act
    statuses = []
    for period in ({}, {"from": "2000-01-01"}, {"to": "2100-12-31"}):
        response = await admin_list_test.get(INVOICES_PATH, period)
        assert response.status_code == 200
        statuses.append([item["invoice_status"] for item in response.json()["items"]])

    # Assert: without a period the draft comes first.
    assert statuses == [["draft", "open"], ["open"], ["open"]]
