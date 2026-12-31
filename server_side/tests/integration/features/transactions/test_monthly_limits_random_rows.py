"""Integration test: random transactions against a small model (T-207).

The model is written on purpose without the code of the app. The seed is
fixed, so every run checks the same rows.
"""

import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import allure
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.billing.constants import LimitScope, SubscriptionStatus
from app.features.transactions.exceptions import TransactionLimitReachedError
from app.features.transactions.service import (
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

RANDOM_SEED = 207
STEP_COUNT = 150
TOTAL_LIMIT = 6
AUTHORITY_LIMIT = 2

BERLIN = ZoneInfo("Europe/Berlin")
# Midnight in Berlin at the start of four months: over New Year and over the
# change to summer time (the last one is in summer time).
MONTH_STARTS = [
    datetime(2026, 11, 30, 23, 0, tzinfo=UTC),
    datetime(2026, 12, 31, 23, 0, tzinfo=UTC),
    datetime(2027, 2, 28, 23, 0, tzinfo=UTC),
    datetime(2027, 3, 31, 22, 0, tzinfo=UTC),
]
DISTANCES = [
    timedelta(microseconds=-1),
    timedelta(0),
    timedelta(minutes=30),
    timedelta(days=9),
]


@dataclass(frozen=True)
class _ModelRow:
    transaction_id: UUID
    user_id: UUID
    authority_id: UUID | None
    counts: bool
    started_at: datetime


def _count_in_model(
    rows: list[_ModelRow], user_id: UUID, moment: datetime
) -> list[_ModelRow]:
    # The rows of the user in the Berlin month of this moment.
    berlin_moment = moment.astimezone(BERLIN)
    month = (berlin_moment.year, berlin_moment.month)
    return [
        row
        for row in rows
        if row.counts
        and row.user_id == user_id
        and (
            row.started_at.astimezone(BERLIN).year,
            row.started_at.astimezone(BERLIN).month,
        )
        == month
    ]


async def test_random_transactions_match_a_small_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("PRD B-07")

    # Arrange: one user per kind of limit, three authorities, no transactions.
    session = test_database_session
    generator = random.Random(RANDOM_SEED)  # noqa: S311  (no secret)
    user_ids: dict[LimitScope, UUID] = {}
    for limit_scope, limit in (
        (LimitScope.TOTAL, TOTAL_LIMIT),
        (LimitScope.PER_AUTHORITY, AUTHORITY_LIMIT),
    ):
        user_ids[limit_scope] = (await add_new_user(session)).id
        await add_subscription_of_user(
            session,
            user_ids[limit_scope],
            SubscriptionStatus.ACTIVE,
            {"transaction_limit": limit, "limit_scope": limit_scope},
        )
    total_user_id = user_ids[LimitScope.TOTAL]
    authority_user_id = user_ids[LimitScope.PER_AUTHORITY]
    authority_ids = [(await add_new_authority(session)).id for _ in range(3)]
    rows: list[_ModelRow] = []
    refusals = {"total": 0, "authority": 0}

    for step in range(STEP_COUNT + 1):
        # Act: from the second step on, one more transaction.
        if step > 0:
            started_at = generator.choice(MONTH_STARTS) + generator.choice(DISTANCES)
            status = generator.choice(["started", "completed", "completed", "failed"])
            kind = generator.choice(["uploaded_letter"] * 4 + ["composed_letter"])
            transaction = build_transaction(
                generator.choice([total_user_id, authority_user_id]),
                started_at=started_at,
                transaction_status=status,
                transaction_kind=kind,
                completed_at=started_at if status == "completed" else None,
                authority_id=generator.choice([None, *authority_ids]),
            )
            await add_and_flush(session, transaction)
            rows.append(
                _ModelRow(
                    transaction.id,
                    transaction.user_id,
                    transaction.authority_id,
                    # Both kinds of letter count (MEMORY D-384).
                    status != "failed",
                    started_at,
                )
            )
        now = generator.choice(MONTH_STARTS) + generator.choice(DISTANCES)

        # Assert: the total limit.
        used_count = len(_count_in_model(rows, total_user_id, now))
        usage = await get_monthly_usage(session, total_user_id, now)
        assert usage is not None
        assert (usage.used_count, usage.remaining_count) == (
            used_count,
            max(TOTAL_LIMIT - used_count, 0),
        ), step
        is_refused = False
        try:
            await check_total_monthly_limit(session, total_user_id, now)
        except TransactionLimitReachedError:
            is_refused = True
        assert is_refused == (used_count >= TOTAL_LIMIT), step
        refusals["total"] += is_refused

        # Assert: the numbers per authority.
        month_rows = _count_in_model(rows, authority_user_id, now)
        usage = await get_monthly_usage(session, authority_user_id, now)
        assert usage is not None
        assert usage.per_authority is not None
        assert {
            entry.authority_id: entry.used_count for entry in usage.per_authority
        } == {
            authority_id: count
            for authority_id in authority_ids
            if (count := sum(row.authority_id == authority_id for row in month_rows))
        }, step

        # Assert: the limit of a random saved letter for a random authority.
        letters = [row for row in rows if row.user_id == authority_user_id]
        if not letters:
            continue
        letter = generator.choice(letters)
        authority_id = generator.choice(authority_ids)
        other_count = sum(
            row.authority_id == authority_id
            and row.transaction_id != letter.transaction_id
            for row in _count_in_model(rows, authority_user_id, letter.started_at)
        )
        is_refused = False
        try:
            await check_authority_monthly_limit(
                session, letter.transaction_id, authority_id, now
            )
        except TransactionLimitReachedError:
            is_refused = True
        assert is_refused == (other_count >= AUTHORITY_LIMIT), step
        refusals["authority"] += is_refused

    # Assert: the random rows reached both sides of each limit.
    assert 10 < refusals["total"] < STEP_COUNT - 10
    assert 10 < refusals["authority"] < STEP_COUNT - 10
