"""Integration tests: random subscriptions and invoices on the TestDB (T-203).

The rules of both tables are written here a second time, as plain Python. The
database must accept exactly the rows that this small model accepts. So a rule
that is too strict, too weak or missing shows up, also for a mix of values that
nobody thought of.

The seed is fixed, so every run has the same rows. Every row is rolled back, so
the unique rules never matter here; the table tests check them.
"""

import random
import re
from collections.abc import Sequence
from datetime import timedelta
from typing import Any
from uuid import UUID

import allure
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.billing.models import Invoice, Subscription
from tests.factories.billing import (
    INVENTED_EVENT_TIME,
    INVENTED_PERIOD_END,
    INVENTED_PERIOD_START,
    build_invoice_column_values,
    build_subscription_column_values,
)
from tests.support.database_rows import (
    add_new_plan_price,
    add_new_subscription,
    add_new_user,
)

pytestmark = [allure.feature("billing")]

TABLE_STORY = "DATA_MODEL §3.8"

RANDOM_ROW_COUNT = 600
# Each table must see at least this many good and this many bad rows. Without
# this limit, a mistake in this file could leave only bad rows.
MINIMUM_ROW_COUNT_PER_ANSWER = 100

# Typed here again, not taken from the constants of the app.
TRIAL_STATUSES = ("trialing", "expired")
PAID_STATUSES = ("active", "past_due", "canceled")
PAYMENT_METHOD_TYPES = ("visa", "mastercard", "paypal", "sepa_debit", "other")
INVOICE_STATUSES = ("draft", "open", "paid", "uncollectible", "void")

type Row = dict[str, Any]


# --- The rules in Python ---


def _is_valid_subscription(row: Row, plan_id_by_price_id: dict[UUID, UUID]) -> bool:
    has_all_required_values = None not in (
        row["is_trial"],
        row["subscription_status"],
        row["current_period_start"],
        row["current_period_end"],
    )
    if not has_all_required_values:
        return False
    if row["current_period_end"] <= row["current_period_start"]:
        return False

    # A trial knows no price, no payment and no cancellation.
    if row["is_trial"]:
        return (
            row["subscription_status"] in TRIAL_STATUSES
            and row["plan_price_id"] is None
            and row["stripe_subscription_id"] is None
            and row["payment_method_type"] is None
            and row["canceled_at"] is None
        )

    # A paid subscription has a price of its own plan and an id of Stripe.
    return (
        row["subscription_status"] in PAID_STATUSES
        and plan_id_by_price_id.get(row["plan_price_id"]) == row["plan_id"]
        and row["stripe_subscription_id"] is not None
        and row["payment_method_type"] in (None, *PAYMENT_METHOD_TYPES)
        and row["trial_ending_email_sent_at"] is None
        and row["trial_ending_email_next_attempt_at"] is None
        and (row["subscription_status"] != "canceled" or row["canceled_at"] is not None)
    )


def _is_valid_invoice(row: Row, owner_id: UUID) -> bool:
    links = (row["hosted_invoice_url"], row["invoice_pdf_url"])
    is_draft = row["invoice_status"] == "draft"
    is_paid = row["invoice_status"] == "paid"
    return (
        row["user_id"] == owner_id
        and row["invoice_status"] in INVOICE_STATUSES
        and row["amount_cents"] is not None
        and row["amount_cents"] >= 0
        and row["currency"] == "EUR"
        and all(link is None or re.fullmatch("https://[!-~]+", link) for link in links)
        and (row["paid_at"] is not None) == is_paid
        and (is_draft or None not in (row["invoice_number"], row["issued_at"]))
    )


# --- The rows ---


def _change_random_columns(
    generator: random.Random, valid_row: Row, values_by_column: dict[str, Sequence[Any]]
) -> Row:
    # Only a few columns change. A row of only random values would almost
    # always be wrong, and then the good rows would be missing.
    column_names = generator.sample(sorted(values_by_column), generator.randint(0, 3))
    return valid_row | {
        column_name: generator.choice(values_by_column[column_name])
        for column_name in column_names
    }


async def _is_accepted(session: AsyncSession, model: type[Base], row: Row) -> bool:
    savepoint = await session.begin_nested()
    try:
        await session.execute(insert(model).values(row))
    except IntegrityError:
        return False
    else:
        return True
    finally:
        await savepoint.rollback()


async def test_random_subscriptions_are_accepted_as_in_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: one user, a price of the plan, and a price of another plan.
    user = await add_new_user(test_database_session)
    own_price = await add_new_plan_price(test_database_session, "synced")
    other_price = await add_new_plan_price(test_database_session, "synced")
    plan_id_by_price_id = {
        price.id: price.plan_id for price in (own_price, other_price)
    }
    values_by_column: dict[str, Sequence[Any]] = {
        "is_trial": (True, False, None),
        "subscription_status": (*TRIAL_STATUSES, *PAID_STATUSES, "paused", None),
        "plan_price_id": (None, own_price.id, other_price.id),
        "stripe_subscription_id": (None, "sub_1"),
        "payment_method_type": (None, *PAYMENT_METHOD_TYPES, "amex"),
        "current_period_start": (INVENTED_PERIOD_START, INVENTED_PERIOD_END, None),
        "current_period_end": (
            INVENTED_PERIOD_END,
            INVENTED_PERIOD_START,
            INVENTED_PERIOD_START - timedelta(seconds=1),
            INVENTED_PERIOD_START + timedelta(seconds=1),
            None,
        ),
        "canceled_at": (None, INVENTED_EVENT_TIME),
        "trial_ending_email_sent_at": (None, INVENTED_EVENT_TIME),
        "trial_ending_email_next_attempt_at": (None, INVENTED_EVENT_TIME),
    }

    # The empty case first: every optional column is NULL, for each kind and
    # each status.
    optional_column_names = [
        column.name for column in Subscription.__table__.columns if column.nullable
    ]
    empty_row = build_subscription_column_values(user.id, own_price.plan_id)
    rows: list[Row] = [
        empty_row
        | dict.fromkeys(optional_column_names)
        | {"is_trial": is_trial, "subscription_status": subscription_status}
        for is_trial in (True, False)
        for subscription_status in (*TRIAL_STATUSES, *PAID_STATUSES)
    ]

    # Then random rows, each a small change of a good one.
    generator = random.Random(203)  # noqa: S311
    for _ in range(RANDOM_ROW_COUNT):
        status = generator.choice(TRIAL_STATUSES + PAID_STATUSES)
        price_id = None if status in TRIAL_STATUSES else own_price.id
        valid_row = build_subscription_column_values(
            user.id, own_price.plan_id, price_id, status
        )
        rows.append(_change_random_columns(generator, valid_row, values_by_column))

    # Act
    model_answers = [_is_valid_subscription(row, plan_id_by_price_id) for row in rows]
    database_answers = [
        await _is_accepted(test_database_session, Subscription, row) for row in rows
    ]

    # Assert: a difference shows the row itself.
    different_rows = [
        (row, model_answer)
        for row, model_answer, database_answer in zip(
            rows, model_answers, database_answers, strict=True
        )
        if model_answer != database_answer
    ]
    assert different_rows == []
    assert model_answers.count(True) >= MINIMUM_ROW_COUNT_PER_ANSWER
    assert model_answers.count(False) >= MINIMUM_ROW_COUNT_PER_ANSWER


async def test_random_invoices_are_accepted_as_in_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a subscription, its user, and another user.
    subscription = await add_new_subscription(test_database_session, "active")
    owner_id = subscription.user_id
    other_user = await add_new_user(test_database_session)
    links = (
        None,
        "https://example.invalid/i/2",
        "http://example.invalid/i/2",
        "https://example.invalid/i 2",
        "https://",
        "",
    )
    values_by_column: dict[str, Sequence[Any]] = {
        "user_id": (owner_id, other_user.id, None),
        "invoice_number": (None, "INVENTED-0002"),
        "amount_cents": (0, 1, 650, -1, None),
        "currency": ("EUR", "USD", "eur", "", None),
        "invoice_status": (*INVOICE_STATUSES, "deleted", None),
        "hosted_invoice_url": links,
        "invoice_pdf_url": links,
        "issued_at": (None, INVENTED_PERIOD_START),
        "paid_at": (None, INVENTED_EVENT_TIME),
    }

    # The empty case first: every optional column is NULL, for each status.
    optional_column_names = [
        column.name for column in Invoice.__table__.columns if column.nullable
    ]
    rows: list[Row] = [
        build_invoice_column_values(owner_id, subscription.id, invoice_status)
        | dict.fromkeys(optional_column_names)
        for invoice_status in INVOICE_STATUSES
    ]

    # Then random rows, each a small change of a good one.
    generator = random.Random(309)  # noqa: S311
    for _ in range(RANDOM_ROW_COUNT):
        valid_row = build_invoice_column_values(
            owner_id, subscription.id, generator.choice(INVOICE_STATUSES)
        )
        rows.append(_change_random_columns(generator, valid_row, values_by_column))

    # Act
    model_answers = [_is_valid_invoice(row, owner_id) for row in rows]
    database_answers = [
        await _is_accepted(test_database_session, Invoice, row) for row in rows
    ]

    # Assert: a difference shows the row itself.
    different_rows = [
        (row, model_answer)
        for row, model_answer, database_answer in zip(
            rows, model_answers, database_answers, strict=True
        )
        if model_answer != database_answer
    ]
    assert different_rows == []
    assert model_answers.count(True) >= MINIMUM_ROW_COUNT_PER_ANSWER
    assert model_answers.count(False) >= MINIMUM_ROW_COUNT_PER_ANSWER
