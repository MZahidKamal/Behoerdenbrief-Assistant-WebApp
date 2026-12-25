"""Integration tests: the table `plan_prices` (T-202) on the TestDB.

Most tests write rows through the model `PlanPrice` with a real session, so the
model and the migration are checked together. A refused row must name its own
constraint, so a test can never pass because of another error.

Row level security, the rights and the way down and up are the same for all
billing tables. Their tests are in `test_billing_tables.py`.
"""

from enum import StrEnum
from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy import func, insert, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.billing.constants import Currency, StripeSyncStatus
from app.features.billing.models import PlanPrice
from tests.factories.billing import build_plan_price, build_plan_price_column_values
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import (
    add_and_flush,
    add_new_plan,
    add_new_plan_price,
    count_rows,
)
from tests.support.table_catalog import (
    read_allowed_values_of_check,
    read_constraint_definition,
    read_index_definitions,
    read_trigger_definitions,
)

pytestmark = [allure.feature("billing")]

TABLE_STORY = "DATA_MODEL §3.8"
PRICE_CHANGE_STORY = "AD-11"

# The error code of Postgres for RAISE EXCEPTION.
TRIGGER_ERROR_SQLSTATE = "P0001"

# Every index of the table, as Postgres writes it (DATA_MODEL §7).
EXPECTED_PLAN_PRICES_INDEX_DEFINITIONS = [
    "CREATE INDEX ix_plan_prices_plan_id ON public.plan_prices USING btree (plan_id)",
    "CREATE INDEX ix_plan_prices_stripe_sync_status "
    "ON public.plan_prices USING btree (stripe_sync_status) "
    "WHERE (stripe_sync_status = 'pending'::text)",
    "CREATE UNIQUE INDEX pk_plan_prices ON public.plan_prices USING btree (id)",
    "CREATE UNIQUE INDEX uq_plan_prices_id_plan_id "
    "ON public.plan_prices USING btree (id, plan_id)",
    "CREATE UNIQUE INDEX uq_plan_prices_plan_id_current "
    "ON public.plan_prices USING btree (plan_id) WHERE is_current",
    "CREATE UNIQUE INDEX uq_plan_prices_stripe_price_id "
    "ON public.plan_prices USING btree (stripe_price_id)",
]


async def test_plan_price_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    plan_price = await add_new_plan_price(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(plan_price.id, UUID)
    assert plan_price.stripe_price_id is None
    assert plan_price.created_at == current_time


@pytest.mark.parametrize(
    "missing_column_name",
    [
        "plan_id",
        "price_amount_cents",
        "currency",
        "stripe_sync_status",
        "is_current",
    ],
)
async def test_insert_plan_price_fails_when_required_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT without the column.
    plan = await add_new_plan(test_database_session)
    column_values = build_plan_price_column_values(plan.id)
    del column_values[missing_column_name]
    plan_prices_table = Base.metadata.tables["plan_prices"]

    # Act and assert: none of these columns has a default.
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(plan_prices_table).values(column_values)
        )


@pytest.mark.parametrize(
    ("stripe_sync_status", "changed_values"),
    [
        pytest.param("pending", {}, id="pending"),
        pytest.param("synced", {}, id="synced"),
        pytest.param("failed", {}, id="failed"),
        pytest.param("synced", {"is_current": False}, id="old price"),
        pytest.param("pending", {"price_amount_cents": 1}, id="1 cent"),
    ],
)
async def test_plan_price_accepts_every_valid_row(
    test_database_session: AsyncSession,
    stripe_sync_status: str,
    changed_values: dict[str, object],
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    await add_new_plan_price(
        test_database_session, stripe_sync_status, **changed_values
    )

    # Assert
    assert await count_rows(test_database_session, PlanPrice) == 1


@pytest.mark.parametrize(
    ("stripe_sync_status", "changed_values", "check_name"),
    [
        pytest.param(
            "pending",
            {"price_amount_cents": 0},
            "price_amount_cents_positive",
            id="price 0",
        ),
        pytest.param(
            "pending",
            {"price_amount_cents": -1},
            "price_amount_cents_positive",
            id="negative price",
        ),
        pytest.param(
            "pending", {"currency": "USD"}, "currency_allowed_values", id="dollar"
        ),
        pytest.param(
            "pending",
            {"currency": "eur"},
            "currency_allowed_values",
            id="small letters",
        ),
        pytest.param(
            "done", {}, "stripe_sync_status_allowed_values", id="unknown status"
        ),
        pytest.param(
            "synced",
            {"stripe_price_id": None},
            "stripe_price_id_set_exactly_when_synced",
            id="synced without id",
        ),
        pytest.param(
            "pending",
            {"stripe_price_id": "price_1"},
            "stripe_price_id_set_exactly_when_synced",
            id="pending with id",
        ),
        pytest.param(
            "failed",
            {"stripe_price_id": "price_1"},
            "stripe_price_id_set_exactly_when_synced",
            id="failed with id",
        ),
    ],
)
async def test_plan_price_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    stripe_sync_status: str,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: the error names exactly this rule.
    with pytest.raises(IntegrityError, match=f'"ck_plan_prices_{check_name}"'):
        await add_new_plan_price(
            test_database_session, stripe_sync_status, **changed_values
        )


@pytest.mark.parametrize(
    ("column_name", "allowed_values"),
    [("currency", Currency), ("stripe_sync_status", StripeSyncStatus)],
    ids=["currency", "stripe_sync_status"],
)
async def test_allowed_values_of_plan_prices_match_the_constants(
    test_database_session: AsyncSession,
    column_name: str,
    allowed_values: type[StrEnum],
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, f"ck_plan_prices_{column_name}_allowed_values"
    )

    # Assert
    assert database_values == sorted(allowed_values)


# --- Foreign key and unique rules ---


async def test_insert_plan_price_fails_when_plan_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert
    with pytest.raises(IntegrityError, match="fk_plan_prices_plan_id_plans"):
        await add_and_flush(test_database_session, build_plan_price(uuid4()))


async def test_foreign_key_of_plan_prices_uses_restrict(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act: a plan can never be deleted, because its own trigger refuses it
    # first. So the test reads the rule from the catalog.
    foreign_key_definition = await read_constraint_definition(
        test_database_session, "fk_plan_prices_plan_id_plans"
    )

    # Assert: RESTRICT, not the default NO ACTION.
    assert foreign_key_definition == (
        "FOREIGN KEY (plan_id) REFERENCES plans(id) ON DELETE RESTRICT"
    )


async def test_stripe_price_id_is_rejected_when_another_price_has_it(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    await add_new_plan_price(test_database_session, "synced", stripe_price_id="price_1")

    # Act and assert
    with pytest.raises(IntegrityError, match="uq_plan_prices_stripe_price_id"):
        await add_new_plan_price(
            test_database_session, "synced", stripe_price_id="price_1"
        )


async def test_second_current_price_of_a_plan_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(PRICE_CHANGE_STORY)

    # Arrange
    plan_price = await add_new_plan_price(test_database_session)

    # Act and assert
    with pytest.raises(IntegrityError, match="uq_plan_prices_plan_id_current"):
        await add_and_flush(test_database_session, build_plan_price(plan_price.plan_id))


async def test_old_prices_and_prices_of_other_plans_are_accepted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(PRICE_CHANGE_STORY)

    # Act: two old prices beside the current one, and another plan.
    plan_price = await add_new_plan_price(test_database_session)
    for _ in range(2):
        await add_and_flush(
            test_database_session,
            build_plan_price(plan_price.plan_id, is_current=False),
        )
    await add_new_plan_price(test_database_session)

    # Assert
    assert await count_rows(test_database_session, PlanPrice) == 4


# --- The amount never changes ---


@pytest.mark.parametrize(
    "changed_column",
    [
        "price_amount_cents = 499",
        "currency = 'EUR'",
        "plan_id = gen_random_uuid()",
        # A forbidden change stays forbidden beside an allowed one.
        "is_current = false, price_amount_cents = 499",
    ],
    ids=["amount", "currency", "plan", "amount_with_is_current"],
)
async def test_change_of_the_price_itself_is_rejected(
    test_database_session: AsyncSession, changed_column: str
) -> None:
    allure.dynamic.story(PRICE_CHANGE_STORY)

    # Arrange
    await add_new_plan_price(test_database_session)

    # Act: the text comes from the list above, never from a user.
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        text(f"UPDATE public.plan_prices SET {changed_column}"),  # noqa: S608
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


async def test_error_of_a_changed_amount_names_the_table(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(PRICE_CHANGE_STORY)

    # Arrange
    plan_price = await add_new_plan_price(test_database_session)

    # Act and assert
    plan_price.price_amount_cents = 499
    with pytest.raises(DBAPIError, match="plan_prices rows cannot be changed"):
        await test_database_session.flush()


@pytest.mark.parametrize(
    "changed_columns",
    [
        "is_current = false",
        "stripe_sync_status = 'failed'",
        "stripe_sync_status = 'synced', stripe_price_id = 'price_1'",
    ],
    ids=["is_current", "failed", "synced"],
)
async def test_change_of_the_other_columns_is_allowed(
    test_database_session: AsyncSession, changed_columns: str
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.6")

    # Arrange
    await add_new_plan_price(test_database_session)

    # Act: the text comes from the list above, never from a user.
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        text(f"UPDATE public.plan_prices SET {changed_columns}"),  # noqa: S608
    )

    # Assert
    assert sqlstate is None


async def test_new_price_replaces_the_current_one_in_one_transaction(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(PRICE_CHANGE_STORY)

    # Arrange
    old_price = await add_new_plan_price(test_database_session, "synced")
    await test_database_session.commit()

    # Act: first the old price, because only one can be current.
    old_price.is_current = False
    await test_database_session.flush()
    new_price = build_plan_price(old_price.plan_id, price_amount_cents=799)
    await add_and_flush(test_database_session, new_price)
    await test_database_session.commit()

    # Assert: the old row keeps its amount for its subscribers.
    prices = await test_database_session.execute(
        select(PlanPrice.id, PlanPrice.price_amount_cents, PlanPrice.is_current)
    )
    assert {tuple(price) for price in prices} == {
        (old_price.id, 650, False),
        (new_price.id, 799, True),
    }


async def test_delete_plan_price_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    await add_new_plan_price(test_database_session, is_current=False)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, text("DELETE FROM public.plan_prices")
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await count_rows(test_database_session, PlanPrice) == 1


# --- What the migration built ---


async def test_plan_prices_table_has_both_triggers(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "plan_prices"
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER reject_delete_on_plan_prices "
        "BEFORE DELETE ON public.plan_prices "
        "FOR EACH ROW EXECUTE FUNCTION reject_delete()",
        "CREATE TRIGGER reject_update_on_plan_prices "
        "BEFORE UPDATE OF plan_id, price_amount_cents, currency "
        "ON public.plan_prices "
        "FOR EACH ROW EXECUTE FUNCTION reject_update()",
    ]


async def test_plan_prices_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(
        test_database_session, "plan_prices"
    )

    # Assert
    assert index_definitions == EXPECTED_PLAN_PRICES_INDEX_DEFINITIONS
