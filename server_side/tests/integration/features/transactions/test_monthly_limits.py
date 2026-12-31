"""Integration tests: the monthly limits in `transactions.service` (T-207).

Every month is a calendar month in Berlin. The expected UTC moments are typed
here, so a wrong time zone in the app is seen.
"""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import AccountReadOnlyError
from app.features.billing.constants import LimitScope, SubscriptionStatus
from app.features.transactions.constants import TransactionKind, TransactionStatus
from app.features.transactions.exceptions import TransactionLimitReachedError
from app.features.transactions.service import (
    AuthorityUsage,
    MonthlyUsage,
    check_authority_monthly_limit,
    check_total_monthly_limit,
    get_monthly_usage,
)
from tests.factories.transactions import build_transaction
from tests.support.database_rows import (
    add_and_flush,
    add_new_authority,
    add_new_user,
    add_subscription_of_user,
)

pytestmark = [allure.feature("transactions")]

LIMIT_STORY = "PRD B-07"
MONTH_STORY = "PRD B-08"
USAGE_STORY = "API_DESIGN §4.8"

NOW = datetime(2026, 5, 15, 10, 0, tzinfo=UTC)
ONE_MOMENT = timedelta(microseconds=1)


async def _add_user_with_plan(
    session: AsyncSession,
    transaction_limit: int,
    limit_scope: LimitScope = LimitScope.TOTAL,
) -> UUID:
    user = await add_new_user(session)
    await add_subscription_of_user(
        session,
        user.id,
        SubscriptionStatus.ACTIVE,
        {"transaction_limit": transaction_limit, "limit_scope": limit_scope},
    )
    return user.id


async def _add_transaction(
    session: AsyncSession,
    user_id: UUID,
    started_at: datetime = NOW,
    **column_values: object,
) -> UUID:
    if column_values.get("transaction_status") == TransactionStatus.COMPLETED:
        column_values["completed_at"] = started_at
    transaction = build_transaction(user_id, started_at=started_at, **column_values)
    await add_and_flush(session, transaction)
    return transaction.id


async def _is_total_refused(
    session: AsyncSession, user_id: UUID, now: datetime = NOW
) -> bool:
    try:
        await check_total_monthly_limit(session, user_id, now)
    except TransactionLimitReachedError:
        return True
    return False


async def _is_authority_refused(
    session: AsyncSession, transaction_id: UUID, authority_id: UUID, now: datetime = NOW
) -> bool:
    try:
        await check_authority_monthly_limit(session, transaction_id, authority_id, now)
    except TransactionLimitReachedError:
        return True
    return False


# --- The total limit at the upload -------------------------------------------


@pytest.mark.parametrize(
    ("used_count", "is_refused"), [(0, False), (1, False), (2, True), (3, True)]
)
async def test_total_limit_refuses_when_no_place_is_free(
    test_database_session: AsyncSession, used_count: int, is_refused: bool
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange: two transactions a month.
    session = test_database_session
    user_id = await _add_user_with_plan(session, 2)
    for _ in range(used_count):
        await _add_transaction(session, user_id)

    # Act and assert
    assert await _is_total_refused(session, user_id) is is_refused


async def test_limit_error_has_the_documented_code(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange
    session = test_database_session
    user_id = await _add_user_with_plan(session, 1)
    await _add_transaction(session, user_id)

    # Act
    with pytest.raises(TransactionLimitReachedError) as error_information:
        await check_total_monthly_limit(session, user_id, NOW)

    # Assert
    error = error_information.value
    assert (error.code, error.status) == ("transaction_limit_reached", 403)
    assert error.title == "Monthly transaction limit reached"


@pytest.mark.parametrize(
    ("transaction_kind", "transaction_status", "counts"),
    [
        (TransactionKind.UPLOADED_LETTER, TransactionStatus.STARTED, True),
        (TransactionKind.UPLOADED_LETTER, TransactionStatus.COMPLETED, True),
        (TransactionKind.UPLOADED_LETTER, TransactionStatus.FAILED, False),
        # The same AI work, so it counts the same (MEMORY D-384).
        (TransactionKind.COMPOSED_LETTER, TransactionStatus.STARTED, True),
        (TransactionKind.COMPOSED_LETTER, TransactionStatus.COMPLETED, True),
        (TransactionKind.COMPOSED_LETTER, TransactionStatus.FAILED, False),
    ],
)
async def test_letters_of_both_kinds_count_unless_they_failed(
    test_database_session: AsyncSession,
    transaction_kind: TransactionKind,
    transaction_status: TransactionStatus,
    counts: bool,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange
    session = test_database_session
    user_id = await _add_user_with_plan(session, 1)
    await _add_transaction(
        session,
        user_id,
        transaction_kind=transaction_kind,
        transaction_status=transaction_status,
    )

    # Act and assert
    assert await _is_total_refused(session, user_id) is counts


@pytest.mark.parametrize(
    ("now", "month_start", "next_month_start"),
    [
        pytest.param(
            datetime(2026, 7, 15, 10, 0, tzinfo=UTC),
            datetime(2026, 6, 30, 22, 0, tzinfo=UTC),
            datetime(2026, 7, 31, 22, 0, tzinfo=UTC),
            id="summer",
        ),
        pytest.param(
            datetime(2027, 1, 15, 10, 0, tzinfo=UTC),
            datetime(2026, 12, 31, 23, 0, tzinfo=UTC),
            datetime(2027, 1, 31, 23, 0, tzinfo=UTC),
            id="winter after new year",
        ),
        pytest.param(
            datetime(2026, 3, 15, 10, 0, tzinfo=UTC),
            datetime(2026, 2, 28, 23, 0, tzinfo=UTC),
            datetime(2026, 3, 31, 22, 0, tzinfo=UTC),
            id="month with the change to summer time",
        ),
        pytest.param(
            datetime(2026, 10, 15, 10, 0, tzinfo=UTC),
            datetime(2026, 9, 30, 22, 0, tzinfo=UTC),
            datetime(2026, 10, 31, 23, 0, tzinfo=UTC),
            id="month with the change to winter time",
        ),
    ],
)
async def test_total_limit_counts_exactly_the_berlin_month(
    test_database_session: AsyncSession,
    now: datetime,
    month_start: datetime,
    next_month_start: datetime,
) -> None:
    allure.dynamic.story(MONTH_STORY)

    # Arrange: one user per moment, each with one free transaction.
    session = test_database_session
    moments = [
        month_start - ONE_MOMENT,
        month_start,
        next_month_start - ONE_MOMENT,
        next_month_start,
    ]
    user_ids = [await _add_user_with_plan(session, 1) for _ in moments]
    for user_id, moment in zip(user_ids, moments, strict=True):
        await _add_transaction(session, user_id, moment)

    # Act
    refusals = [await _is_total_refused(session, user_id, now) for user_id in user_ids]

    # Assert
    assert refusals == [False, True, True, False]


async def test_total_limit_ignores_the_letters_of_other_users(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange
    session = test_database_session
    other_user_id = await _add_user_with_plan(session, 1)
    await _add_transaction(session, other_user_id)
    user_id = await _add_user_with_plan(session, 1)

    # Act and assert
    assert await _is_total_refused(session, user_id) is False


async def test_letters_of_the_trial_count_after_the_payment(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange: the trial has ended, and the paid plan has started today.
    session = test_database_session
    user_id = (await add_new_user(session)).id
    await add_subscription_of_user(
        session,
        user_id,
        SubscriptionStatus.EXPIRED,
        {"transaction_limit": 9},
        current_period_start=NOW - timedelta(days=14),
        current_period_end=NOW,
    )
    await add_subscription_of_user(
        session,
        user_id,
        SubscriptionStatus.ACTIVE,
        {"transaction_limit": 2},
        current_period_start=NOW,
        current_period_end=NOW + timedelta(days=30),
    )
    for days_ago in (1, 2):
        await _add_transaction(session, user_id, NOW - timedelta(days=days_ago))

    # Act and assert: the limit is the one of the paid plan.
    assert await _is_total_refused(session, user_id) is True


async def test_total_check_passes_for_a_limit_per_authority(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange: the authority is not known at the upload.
    session = test_database_session
    user_id = await _add_user_with_plan(session, 1, LimitScope.PER_AUTHORITY)
    await _add_transaction(session, user_id)

    # Act and assert
    assert await _is_total_refused(session, user_id) is False


# --- The limit per authority after the recognition ---------------------------


async def test_authority_limit_counts_only_other_letters_of_the_authority(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange: one letter per authority. The first one is full; the second one
    # has only a letter of last month and a failed one.
    session = test_database_session
    user_id = await _add_user_with_plan(session, 1, LimitScope.PER_AUTHORITY)
    full_authority_id = (await add_new_authority(session)).id
    free_authority_id = (await add_new_authority(session)).id
    await _add_transaction(session, user_id, authority_id=full_authority_id)
    await _add_transaction(
        session, user_id, NOW - timedelta(days=31), authority_id=free_authority_id
    )
    await _add_transaction(
        session,
        user_id,
        authority_id=free_authority_id,
        transaction_status=TransactionStatus.FAILED,
    )
    # A letter whose authority is not known yet counts for no authority.
    await _add_transaction(session, user_id)
    new_transaction_id = await _add_transaction(session, user_id)

    # Act
    is_full_refused = await _is_authority_refused(
        session, new_transaction_id, full_authority_id
    )
    is_free_refused = await _is_authority_refused(
        session, new_transaction_id, free_authority_id
    )

    # Assert
    assert (is_full_refused, is_free_refused) == (True, False)


async def test_authority_limit_leaves_out_the_checked_letter_itself(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange: the checked transaction already names this authority.
    session = test_database_session
    user_id = await _add_user_with_plan(session, 1, LimitScope.PER_AUTHORITY)
    authority_id = (await add_new_authority(session)).id
    transaction_id = await _add_transaction(session, user_id, authority_id=authority_id)

    # Act and assert
    assert await _is_authority_refused(session, transaction_id, authority_id) is False


@pytest.mark.parametrize(
    ("used_month", "is_refused"),
    [("january", True), ("february", False)],
)
async def test_letter_belongs_to_the_month_of_its_upload(
    test_database_session: AsyncSession, used_month: str, is_refused: bool
) -> None:
    allure.dynamic.story(MONTH_STORY)

    # Arrange: uploaded on 31 January at 23:59 in Berlin, read on 1 February
    # at 00:01. The one place of a month is used in January or in February.
    session = test_database_session
    uploaded_at = datetime(2026, 1, 31, 22, 59, tzinfo=UTC)
    read_at = datetime(2026, 1, 31, 23, 1, tzinfo=UTC)
    user_id = await _add_user_with_plan(session, 1, LimitScope.PER_AUTHORITY)
    authority_id = (await add_new_authority(session)).id
    used_at = {"january": uploaded_at - timedelta(days=9), "february": read_at}
    await _add_transaction(
        session, user_id, used_at[used_month], authority_id=authority_id
    )
    transaction_id = await _add_transaction(session, user_id, uploaded_at)

    # Act and assert
    assert (
        await _is_authority_refused(session, transaction_id, authority_id, read_at)
        is is_refused
    )


async def test_authority_check_passes_for_a_total_limit(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange: the upload has checked the total limit already.
    session = test_database_session
    user_id = await _add_user_with_plan(session, 1, LimitScope.TOTAL)
    authority_id = (await add_new_authority(session)).id
    await _add_transaction(session, user_id, authority_id=authority_id)
    transaction_id = await _add_transaction(session, user_id)

    # Act and assert
    assert await _is_authority_refused(session, transaction_id, authority_id) is False


async def test_authority_check_needs_a_saved_transaction(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Act and assert
    with pytest.raises(RuntimeError, match="does not exist"):
        await check_authority_monthly_limit(
            test_database_session, uuid4(), uuid4(), NOW
        )


# --- Without a usable plan ----------------------------------------------------


@pytest.mark.parametrize("limit_scope", list(LimitScope))
async def test_no_check_passes_without_a_usable_plan(
    test_database_session: AsyncSession, limit_scope: LimitScope
) -> None:
    allure.dynamic.story("PRD B-09")

    # Arrange: the trial ends exactly now, and nothing was used.
    session = test_database_session
    user_id = (await add_new_user(session)).id
    await add_subscription_of_user(
        session,
        user_id,
        SubscriptionStatus.TRIALING,
        {"limit_scope": limit_scope},
        current_period_end=NOW,
        current_period_start=NOW - timedelta(days=14),
    )
    authority_id = (await add_new_authority(session)).id
    transaction_id = await _add_transaction(session, user_id)

    # Act and assert
    with pytest.raises(AccountReadOnlyError):
        await check_total_monthly_limit(session, user_id, NOW)
    with pytest.raises(AccountReadOnlyError):
        await check_authority_monthly_limit(session, transaction_id, authority_id, NOW)
    assert await get_monthly_usage(session, user_id, NOW) is None


# --- The numbers for the subscription page -----------------------------------


@pytest.mark.parametrize(
    ("transaction_limit", "expected_remaining"),
    [(5, 3), (2, 0), (1, 0)],
    ids=["places are free", "all used", "limit was lowered"],
)
async def test_usage_with_a_total_limit(
    test_database_session: AsyncSession, transaction_limit: int, expected_remaining: int
) -> None:
    allure.dynamic.story(USAGE_STORY)

    # Arrange
    session = test_database_session
    user_id = await _add_user_with_plan(session, transaction_limit)
    authority_id = (await add_new_authority(session)).id
    await _add_transaction(session, user_id, authority_id=authority_id)
    await _add_transaction(session, user_id)

    # Act
    monthly_usage = await get_monthly_usage(session, user_id, NOW)

    # Assert
    assert monthly_usage == MonthlyUsage(
        limit_scope=LimitScope.TOTAL,
        transaction_limit=transaction_limit,
        used_count=2,
        remaining_count=expected_remaining,
        per_authority=None,
        resets_on=date(2026, 6, 1),
    )


async def test_usage_with_a_limit_per_authority(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(USAGE_STORY)

    # Arrange: three letters for one authority (the limit was lowered to 2),
    # one letter for another, and one without a known authority.
    session = test_database_session
    user_id = await _add_user_with_plan(session, 2, LimitScope.PER_AUTHORITY)
    first_authority_id = (await add_new_authority(session)).id
    second_authority_id = (await add_new_authority(session)).id
    for _ in range(3):
        await _add_transaction(session, user_id, authority_id=first_authority_id)
    await _add_transaction(session, user_id, authority_id=second_authority_id)
    await _add_transaction(session, user_id)

    # Act
    monthly_usage = await get_monthly_usage(session, user_id, NOW)

    # Assert: there is no total number of free places.
    assert monthly_usage is not None
    assert monthly_usage.limit_scope == LimitScope.PER_AUTHORITY
    assert monthly_usage.used_count == 5
    assert monthly_usage.remaining_count is None
    assert monthly_usage.per_authority is not None
    assert set(monthly_usage.per_authority) == {
        AuthorityUsage(first_authority_id, used_count=3, remaining_count=0),
        AuthorityUsage(second_authority_id, used_count=1, remaining_count=1),
    }


@pytest.mark.parametrize(
    ("now", "expected_day"),
    [
        (datetime(2026, 12, 31, 22, 59, tzinfo=UTC), date(2027, 1, 1)),
        # In Berlin it is already January.
        (datetime(2026, 12, 31, 23, 0, tzinfo=UTC), date(2027, 2, 1)),
        (datetime(2026, 7, 31, 21, 59, tzinfo=UTC), date(2026, 8, 1)),
        (datetime(2026, 7, 31, 22, 0, tzinfo=UTC), date(2026, 9, 1)),
    ],
)
async def test_usage_names_the_first_day_of_the_next_berlin_month(
    test_database_session: AsyncSession, now: datetime, expected_day: date
) -> None:
    allure.dynamic.story(MONTH_STORY)

    # Arrange
    user_id = await _add_user_with_plan(test_database_session, 1)

    # Act
    monthly_usage = await get_monthly_usage(test_database_session, user_id, now)

    # Assert
    assert monthly_usage is not None
    assert monthly_usage.resets_on == expected_day
    assert monthly_usage.used_count == 0
