"""Integration tests: the table `plans` (T-202) on the TestDB.

Most tests write rows through the model `Plan` with a real session, so the
model and the migration are checked together. A refused row must name its own
constraint, so a test can never pass because of another error.

Row level security, the rights and the way down and up are the same for all
billing tables. Their tests are in `test_billing_tables.py`.
"""

from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

import allure
import pytest
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.billing.constants import LimitScope, PlanType
from app.features.billing.models import Plan
from tests.factories.billing import build_plan, build_plan_column_values
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import add_and_flush, add_new_plan, count_rows
from tests.support.table_catalog import (
    read_allowed_values_of_check,
    read_index_definitions,
    read_trigger_definitions,
)

pytestmark = [allure.feature("billing")]

TABLE_STORY = "DATA_MODEL §3.8"

# The error code of Postgres for RAISE EXCEPTION.
TRIGGER_ERROR_SQLSTATE = "P0001"

# Every index of the table, as Postgres writes it (DATA_MODEL §7).
EXPECTED_PLANS_INDEX_DEFINITIONS = [
    "CREATE UNIQUE INDEX pk_plans ON public.plans USING btree (id)",
    "CREATE UNIQUE INDEX uq_plans_plan_type_active_trial "
    "ON public.plans USING btree (plan_type) "
    "WHERE ((plan_type = 'trial'::text) AND is_active)",
    "CREATE UNIQUE INDEX uq_plans_stripe_product_id "
    "ON public.plans USING btree (stripe_product_id)",
]


async def test_plan_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    plan = await add_new_plan(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(plan.id, UUID)
    assert plan.trial_duration_days is None
    assert plan.stripe_product_id is None
    assert plan.created_at == current_time
    assert plan.updated_at == current_time


@pytest.mark.parametrize(
    "missing_column_name",
    [
        "display_name",
        "plan_type",
        "transaction_limit",
        "limit_scope",
        "chat_message_limit_per_letter",
        "is_active",
    ],
)
async def test_insert_plan_fails_when_required_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT without the column.
    column_values = build_plan_column_values()
    del column_values[missing_column_name]
    plans_table = Base.metadata.tables["plans"]

    # Act and assert: none of these columns has a default.
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(insert(plans_table).values(column_values))


@pytest.mark.parametrize(
    ("plan_type", "changed_values"),
    [
        pytest.param("trial", {}, id="trial"),
        pytest.param("trial", {"is_active": False}, id="inactive trial"),
        pytest.param("trial", {"trial_duration_days": 1}, id="trial of 1 day"),
        pytest.param("trial", {"trial_duration_days": 365}, id="trial of 365 days"),
        pytest.param("paid", {}, id="paid"),
        pytest.param("paid", {"is_active": False}, id="inactive paid"),
        pytest.param("paid", {"stripe_product_id": "prod_1"}, id="paid in Stripe"),
        pytest.param("paid", {"limit_scope": "per_authority"}, id="per authority"),
        pytest.param("paid", {"transaction_limit": 1}, id="one transaction"),
        pytest.param("paid", {"chat_message_limit_per_letter": 0}, id="no chat"),
        pytest.param("paid", {"display_name": "A"}, id="name of 1 character"),
        pytest.param("paid", {"display_name": "ä" * 100}, id="name of 100 characters"),
    ],
)
async def test_plan_accepts_every_valid_row(
    test_database_session: AsyncSession,
    plan_type: str,
    changed_values: dict[str, object],
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    await add_new_plan(test_database_session, plan_type, **changed_values)

    # Assert
    assert await count_rows(test_database_session, Plan) == 1


@pytest.mark.parametrize(
    ("plan_type", "changed_values", "check_name"),
    [
        pytest.param("paid", {"display_name": ""}, "display_name_length", id="no name"),
        pytest.param(
            "paid", {"display_name": "a" * 101}, "display_name_length", id="long name"
        ),
        pytest.param(
            "paid", {"display_name": " A"}, "display_name_trimmed", id="space before"
        ),
        pytest.param(
            "paid", {"display_name": "A "}, "display_name_trimmed", id="space after"
        ),
        pytest.param("free", {}, "plan_type_allowed_values", id="unknown type"),
        pytest.param(
            "paid",
            {"limit_scope": "per_letter"},
            "limit_scope_allowed_values",
            id="unknown scope",
        ),
        pytest.param(
            "trial",
            {"trial_duration_days": None},
            "trial_duration_days_set_exactly_for_trial",
            id="trial without duration",
        ),
        pytest.param(
            "paid",
            {"trial_duration_days": 30},
            "trial_duration_days_set_exactly_for_trial",
            id="paid with duration",
        ),
        pytest.param(
            "trial",
            {"trial_duration_days": 0},
            "trial_duration_days_in_range",
            id="trial of 0 days",
        ),
        pytest.param(
            "trial",
            {"trial_duration_days": 366},
            "trial_duration_days_in_range",
            id="trial of 366 days",
        ),
        pytest.param(
            "paid",
            {"transaction_limit": 0},
            "transaction_limit_at_least_one",
            id="no transaction",
        ),
        pytest.param(
            "paid",
            {"chat_message_limit_per_letter": -1},
            "chat_message_limit_per_letter_not_negative",
            id="negative chat limit",
        ),
        pytest.param(
            "trial",
            {"stripe_product_id": "prod_1"},
            "stripe_product_id_only_for_paid",
            id="trial in Stripe",
        ),
    ],
)
async def test_plan_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    plan_type: str,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: the error names exactly this rule.
    with pytest.raises(IntegrityError, match=f'"ck_plans_{check_name}"'):
        await add_new_plan(test_database_session, plan_type, **changed_values)


@pytest.mark.parametrize(
    ("column_name", "allowed_values"),
    [("plan_type", PlanType), ("limit_scope", LimitScope)],
    ids=["plan_type", "limit_scope"],
)
async def test_allowed_values_of_plans_match_the_constants(
    test_database_session: AsyncSession,
    column_name: str,
    allowed_values: type[StrEnum],
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, f"ck_plans_{column_name}_allowed_values"
    )

    # Assert
    assert database_values == sorted(allowed_values)


# --- Unique rules ---


async def test_stripe_product_id_is_rejected_when_another_plan_has_it(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    await add_new_plan(test_database_session, stripe_product_id="prod_1")

    # Act and assert
    with pytest.raises(IntegrityError, match="uq_plans_stripe_product_id"):
        await add_new_plan(test_database_session, stripe_product_id="prod_1")


async def test_second_active_trial_plan_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("AD-11")

    # Arrange
    await add_new_plan(test_database_session, "trial")

    # Act and assert
    with pytest.raises(IntegrityError, match="uq_plans_plan_type_active_trial"):
        await add_new_plan(test_database_session, "trial")


async def test_activate_trial_plan_is_rejected_when_another_is_active(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("API_DESIGN §5.5")

    # Arrange
    await add_new_plan(test_database_session, "trial")
    inactive_plan = await add_new_plan(test_database_session, "trial", is_active=False)

    # Act and assert
    inactive_plan.is_active = True
    with pytest.raises(IntegrityError, match="uq_plans_plan_type_active_trial"):
        await test_database_session.flush()


async def test_many_paid_and_inactive_trial_plans_are_accepted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("AD-11")

    # Act: only a second active trial is refused, nothing else.
    for plan in (
        build_plan("trial"),
        build_plan("trial", is_active=False),
        build_plan("trial", is_active=False),
        build_plan("paid"),
        build_plan("paid"),
    ):
        await add_and_flush(test_database_session, plan)

    # Assert
    assert await count_rows(test_database_session, Plan) == 5


# --- The type never changes ---


@pytest.mark.parametrize(
    ("plan_type", "changed_values"),
    [
        ("trial", {"plan_type": "paid", "trial_duration_days": None}),
        ("paid", {"plan_type": "trial", "trial_duration_days": 14}),
    ],
    ids=["trial_to_paid", "paid_to_trial"],
)
async def test_change_of_the_plan_type_is_rejected(
    test_database_session: AsyncSession,
    plan_type: str,
    changed_values: dict[str, object],
) -> None:
    allure.dynamic.story("API_DESIGN §5.5")

    # Arrange
    await add_new_plan(test_database_session, plan_type)

    # Act: the duration changes too, so the new row breaks no other rule.
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, update(Plan).values(changed_values)
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


@pytest.mark.parametrize(
    ("plan_type", "changed_values"),
    [
        ("paid", {"display_name": "Another invented name"}),
        ("paid", {"transaction_limit": 25}),
        ("paid", {"limit_scope": "per_authority"}),
        ("paid", {"chat_message_limit_per_letter": 0}),
        ("paid", {"stripe_product_id": "prod_1"}),
        ("paid", {"is_active": False}),
        ("trial", {"trial_duration_days": 21}),
    ],
    ids=[
        "name",
        "transaction_limit",
        "limit_scope",
        "chat_limit",
        "stripe_product_id",
        "is_active",
        "trial_duration",
    ],
)
async def test_change_of_the_other_plan_columns_is_allowed(
    test_database_session: AsyncSession,
    plan_type: str,
    changed_values: dict[str, object],
) -> None:
    allure.dynamic.story("AD-11")

    # Arrange
    plan = await add_new_plan(test_database_session, plan_type)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, update(Plan).values(changed_values)
    )

    # Assert
    assert sqlstate is None
    await test_database_session.refresh(plan)
    assert {name: getattr(plan, name) for name in changed_values} == changed_values


# --- Never deleted ---


async def test_delete_plan_is_rejected(test_database_session: AsyncSession) -> None:
    allure.dynamic.story("API_DESIGN §5.5")

    # Arrange
    await add_new_plan(test_database_session, is_active=False)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, text("DELETE FROM public.plans")
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await count_rows(test_database_session, Plan) == 1


# --- What the migration built ---


async def test_update_plan_sets_updated_at(test_database_session: AsyncSession) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: an old time, because `now()` stays the same in one transaction.
    old_time = datetime(2026, 1, 1, tzinfo=UTC)
    plan = await add_new_plan(test_database_session, updated_at=old_time)
    updated_at_before = plan.updated_at

    # Act
    plan.display_name = "Another invented name"
    await test_database_session.flush()

    # Assert
    current_time = await test_database_session.scalar(select(func.now()))
    assert updated_at_before == old_time
    assert plan.updated_at == current_time


async def test_plans_table_has_the_triggers_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(test_database_session, "plans")

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER reject_delete_on_plans "
        "BEFORE DELETE ON public.plans "
        "FOR EACH ROW EXECUTE FUNCTION reject_delete()",
        "CREATE TRIGGER reject_update_on_plans "
        "BEFORE UPDATE OF plan_type ON public.plans "
        "FOR EACH ROW EXECUTE FUNCTION reject_update()",
        "CREATE TRIGGER set_updated_at_on_plans "
        "BEFORE UPDATE ON public.plans "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    ]


async def test_plans_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(test_database_session, "plans")

    # Assert
    assert index_definitions == EXPECTED_PLANS_INDEX_DEFINITIONS
