"""Integration tests: the table `stripe_events` (T-203) on the TestDB.

A refused row must name its own constraint, so a test can never pass because of
another error.

Row level security, the rights and the way down and up are the same for all
billing tables. Their tests are in `test_billing_tables.py`.
"""

import allure
import pytest
from sqlalchemy import func, insert, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.billing.models import StripeEvent
from tests.factories.billing import (
    build_stripe_event,
    build_stripe_event_column_values,
)
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import add_and_flush, count_rows
from tests.support.table_catalog import read_index_definitions, read_trigger_definitions

pytestmark = [allure.feature("billing")]

TABLE_STORY = "DATA_MODEL §3.8"
RETENTION_STORY = "DATA_MODEL §5"

# The error code of Postgres for RAISE EXCEPTION.
TRIGGER_ERROR_SQLSTATE = "P0001"


async def _add_stripe_event_with_age(session: AsyncSession, age: str) -> None:
    # The age is counted from `now()` of the database, so it is exact. The
    # inner CAST keeps the age a text for the database driver.
    created_at = text("now() - CAST(CAST(:age AS text) AS interval)").bindparams(
        age=age
    )
    await session.execute(
        insert(StripeEvent).values(
            build_stripe_event_column_values() | {"created_at": created_at}
        )
    )


async def test_stripe_event_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    stripe_event = build_stripe_event(id="evt_1")
    await add_and_flush(test_database_session, stripe_event)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert stripe_event.id == "evt_1"
    assert stripe_event.created_at == current_time


def test_stripe_events_has_no_column_for_the_content_of_an_event() -> None:
    allure.dynamic.story("SECURITY §14")

    # Assert: `alembic check` proves that the database has the same columns.
    assert set(StripeEvent.__table__.columns.keys()) == {
        "id",
        "event_type",
        "processed_at",
        "created_at",
    }


@pytest.mark.parametrize("missing_column_name", ["id", "event_type", "processed_at"])
async def test_insert_stripe_event_fails_when_required_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT that sends NULL. Leaving out the primary key
    # would only give a warning of SQLAlchemy.
    column_values = build_stripe_event_column_values(**{missing_column_name: None})
    stripe_events_table = Base.metadata.tables["stripe_events"]

    # Act and assert: none of these columns has a default.
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(stripe_events_table).values(column_values)
        )


@pytest.mark.parametrize("column_name", ["id", "event_type"])
async def test_stripe_event_rejects_empty_text(
    test_database_session: AsyncSession, column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert
    with pytest.raises(
        IntegrityError, match=f'"ck_stripe_events_{column_name}_not_empty"'
    ):
        await add_and_flush(
            test_database_session, build_stripe_event(**{column_name: ""})
        )


async def test_stripe_event_is_rejected_when_it_was_processed_already(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("SECURITY §14")

    # Arrange
    await add_and_flush(test_database_session, build_stripe_event(id="evt_1"))

    # Act and assert: a plain INSERT, so the session cannot find the double
    # row before the database does.
    with pytest.raises(IntegrityError, match="pk_stripe_events"):
        await test_database_session.execute(
            insert(StripeEvent).values(build_stripe_event_column_values(id="evt_1"))
        )


# --- Kept for 1 year, never changed ---


async def test_delete_is_rejected_for_event_younger_than_one_year(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RETENTION_STORY)

    # Arrange
    await _add_stripe_event_with_age(test_database_session, "11 months")

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, text("DELETE FROM public.stripe_events")
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await count_rows(test_database_session, StripeEvent) == 1


@pytest.mark.parametrize("age", ["1 year", "13 months"])
async def test_delete_is_allowed_for_event_of_one_year_or_older(
    test_database_session: AsyncSession, age: str
) -> None:
    allure.dynamic.story(RETENTION_STORY)

    # Arrange: `now()` is the same in the whole database transaction, so the
    # first event is exactly 1 year old when it is deleted.
    await _add_stripe_event_with_age(test_database_session, age)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, text("DELETE FROM public.stripe_events")
    )

    # Assert: the retention job needs this (ARCHITECTURE §7.10).
    assert sqlstate is None
    assert await count_rows(test_database_session, StripeEvent) == 0


async def test_delete_error_names_the_table_and_the_period(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RETENTION_STORY)

    # Arrange
    await add_and_flush(test_database_session, build_stripe_event())

    # Act and assert
    with pytest.raises(DBAPIError, match="stripe_events rows are kept for 1 year"):
        await test_database_session.execute(text("DELETE FROM public.stripe_events"))


@pytest.mark.parametrize("age", ["0 months", "2 years"])
@pytest.mark.parametrize(
    "changed_column",
    [
        "event_type = 'invoice.voided'",
        "processed_at = now()",
        # An older date would open the way to an early delete.
        "created_at = now() - interval '2 years'",
    ],
    ids=["event_type", "processed_at", "created_at"],
)
async def test_update_is_rejected_for_young_and_old_events(
    test_database_session: AsyncSession, changed_column: str, age: str
) -> None:
    allure.dynamic.story(RETENTION_STORY)

    # Arrange
    await _add_stripe_event_with_age(test_database_session, age)

    # Act: the text comes from the list above, never from a user.
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        text(f"UPDATE public.stripe_events SET {changed_column}"),  # noqa: S608
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


# --- What the migration built ---


async def test_stripe_events_table_has_both_triggers(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "stripe_events"
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER reject_delete_before_retention_period_on_stripe_events "
        "BEFORE DELETE ON public.stripe_events FOR EACH ROW "
        "EXECUTE FUNCTION reject_delete_before_retention_period('1 year')",
        "CREATE TRIGGER reject_update_on_stripe_events "
        "BEFORE UPDATE ON public.stripe_events "
        "FOR EACH ROW EXECUTE FUNCTION reject_update()",
    ]


async def test_stripe_events_table_has_only_its_primary_key_index(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(
        test_database_session, "stripe_events"
    )

    # Assert
    assert index_definitions == [
        "CREATE UNIQUE INDEX pk_stripe_events ON public.stripe_events USING btree (id)"
    ]
