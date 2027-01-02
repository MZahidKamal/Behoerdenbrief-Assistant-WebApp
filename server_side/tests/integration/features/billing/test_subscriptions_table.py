"""Integration tests: the table `subscriptions` (T-203) on the TestDB.

Most tests write rows through the model `Subscription` with a real session, so
the model and the migration are checked together. A refused row must name its
own constraint, so a test can never pass because of another error. Random rows
are in `test_billing_random_rows.py`.

Row level security, the rights and the way down and up are the same for all
billing tables. Their tests are in `test_billing_tables.py`.
"""

from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.billing.constants import PaymentMethodType, SubscriptionStatus
from app.features.billing.models import Subscription
from app.features.users.models import User
from tests.factories.billing import (
    INVENTED_EVENT_TIME,
    INVENTED_PERIOD_START,
    build_subscription,
    build_subscription_column_values,
)
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import (
    add_and_flush,
    add_new_plan,
    add_new_plan_price,
    add_new_subscription,
    add_new_user,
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
ONE_TRIAL_STORY = "B-01"

# The error code of Postgres for RAISE EXCEPTION.
TRIGGER_ERROR_SQLSTATE = "P0001"

TRIAL_STATUSES = ("trialing", "expired")

# Every index of the table, as Postgres writes it (DATA_MODEL §7).
EXPECTED_SUBSCRIPTIONS_INDEX_DEFINITIONS = [
    "CREATE INDEX ix_subscriptions_plan_id_plan_price_id "
    "ON public.subscriptions USING btree (plan_id, plan_price_id)",
    "CREATE INDEX ix_subscriptions_subscription_status_current_period_end "
    "ON public.subscriptions USING btree (subscription_status, current_period_end)",
    "CREATE INDEX ix_subscriptions_user_id_subscription_status "
    "ON public.subscriptions USING btree (user_id, subscription_status)",
    "CREATE UNIQUE INDEX pk_subscriptions ON public.subscriptions USING btree (id)",
    "CREATE UNIQUE INDEX uq_subscriptions_id_user_id "
    "ON public.subscriptions USING btree (id, user_id)",
    "CREATE UNIQUE INDEX uq_subscriptions_stripe_subscription_id "
    "ON public.subscriptions USING btree (stripe_subscription_id)",
    "CREATE UNIQUE INDEX uq_subscriptions_user_id_trial "
    "ON public.subscriptions USING btree (user_id) WHERE is_trial",
]


async def _build_valid_column_values(
    session: AsyncSession, subscription_status: str
) -> dict[str, object]:
    # The status decides the kind of the row: a trial, or a paid subscription
    # with a price.
    user = await add_new_user(session)
    if subscription_status in TRIAL_STATUSES:
        plan = await add_new_plan(session, "trial", is_active=False)
        return build_subscription_column_values(
            user.id, plan.id, None, subscription_status
        )
    plan_price = await add_new_plan_price(session, "synced")
    return build_subscription_column_values(
        user.id, plan_price.plan_id, plan_price.id, subscription_status
    )


async def _add_changed_subscription(
    session: AsyncSession, subscription_status: str, changed_values: dict[str, object]
) -> Subscription:
    column_values = await _build_valid_column_values(session, subscription_status)
    subscription = Subscription(**(column_values | changed_values))
    await add_and_flush(session, subscription)
    return subscription


async def test_trial_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    trial = await add_new_subscription(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(trial.id, UUID)
    assert trial.created_at == current_time
    assert trial.updated_at == current_time

    # Every column that may be empty is empty: a trial knows nothing of Stripe.
    optional_values = {
        column.name: getattr(trial, column.name)
        for column in Subscription.__table__.columns
        if column.nullable
    }
    assert optional_values == dict.fromkeys(
        [
            "plan_price_id",
            "stripe_subscription_id",
            "payment_method_type",
            "canceled_at",
            "past_due_since",
            "trial_ending_email_sent_at",
            "trial_ending_email_next_attempt_at",
        ]
    )


@pytest.mark.parametrize(
    "missing_column_name",
    [
        "user_id",
        "plan_id",
        "is_trial",
        "subscription_status",
        "current_period_start",
        "current_period_end",
    ],
)
async def test_insert_subscription_fails_when_required_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT without the column.
    column_values = await _build_valid_column_values(test_database_session, "trialing")
    del column_values[missing_column_name]
    subscriptions_table = Base.metadata.tables["subscriptions"]

    # Act and assert: none of these columns has a default.
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(subscriptions_table).values(column_values)
        )


@pytest.mark.parametrize(
    ("subscription_status", "changed_values"),
    [
        pytest.param("trialing", {}, id="trialing"),
        pytest.param("expired", {}, id="expired"),
        pytest.param(
            "trialing",
            {"trial_ending_email_sent_at": INVENTED_EVENT_TIME},
            id="trial with email",
        ),
        pytest.param(
            "trialing",
            {"trial_ending_email_next_attempt_at": INVENTED_EVENT_TIME},
            id="trial with next attempt",
        ),
        pytest.param("active", {}, id="active"),
        # No payment of it was ever successful.
        pytest.param("past_due", {}, id="past due"),
        pytest.param(
            "past_due", {"past_due_since": INVENTED_EVENT_TIME}, id="past due since"
        ),
        pytest.param("canceled", {}, id="canceled"),
        # The webhook can bring the payment method later.
        pytest.param("active", {"payment_method_type": None}, id="no payment method"),
        # The user has canceled to the end of the period.
        pytest.param(
            "active", {"canceled_at": INVENTED_EVENT_TIME}, id="active until the end"
        ),
        pytest.param(
            "past_due",
            {"canceled_at": INVENTED_EVENT_TIME},
            id="past due until the end",
        ),
    ],
)
async def test_subscription_accepts_every_valid_row(
    test_database_session: AsyncSession,
    subscription_status: str,
    changed_values: dict[str, object],
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    await _add_changed_subscription(
        test_database_session, subscription_status, changed_values
    )

    # Assert
    assert await count_rows(test_database_session, Subscription) == 1


@pytest.mark.parametrize("payment_method_type", list(PaymentMethodType))
async def test_paid_subscription_accepts_every_payment_method_type(
    test_database_session: AsyncSession, payment_method_type: PaymentMethodType
) -> None:
    allure.dynamic.story("B-04")

    # Act
    subscription = await add_new_subscription(
        test_database_session, "active", payment_method_type=payment_method_type
    )

    # Assert
    assert subscription.payment_method_type == payment_method_type


@pytest.mark.parametrize(
    ("subscription_status", "changed_values", "check_name"),
    [
        pytest.param(
            "paused", {}, "subscription_status_allowed_values", id="unknown status"
        ),
        *(
            pytest.param(
                status,
                {"past_due_since": INVENTED_EVENT_TIME},
                "past_due_since_only_for_past_due",
                id=f"{status} with a failed payment",
            )
            for status in ("trialing", "expired", "active", "canceled")
        ),
        pytest.param(
            "active",
            {"payment_method_type": "amex"},
            "payment_method_type_allowed_values",
            id="unknown payment method",
        ),
        *(
            pytest.param(
                "trialing",
                {"subscription_status": wrong_status},
                "subscription_status_fits_is_trial",
                id=f"trial that is {wrong_status}",
            )
            for wrong_status in ("active", "past_due")
        ),
        *(
            pytest.param(
                "active",
                {"subscription_status": wrong_status},
                "subscription_status_fits_is_trial",
                id=f"paid that is {wrong_status}",
            )
            for wrong_status in TRIAL_STATUSES
        ),
        pytest.param(
            "active",
            {"plan_price_id": None},
            "plan_price_id_set_exactly_for_paid",
            id="paid without price",
        ),
        pytest.param(
            "active",
            {"stripe_subscription_id": None},
            "stripe_subscription_id_set_exactly_for_paid",
            id="paid without Stripe id",
        ),
        pytest.param(
            "trialing",
            {"stripe_subscription_id": "sub_1"},
            "stripe_subscription_id_set_exactly_for_paid",
            id="trial with Stripe id",
        ),
        pytest.param(
            "trialing",
            {"payment_method_type": "visa"},
            "payment_method_type_only_for_paid",
            id="trial with payment method",
        ),
        pytest.param(
            "expired",
            {"canceled_at": INVENTED_EVENT_TIME},
            "canceled_at_only_for_paid",
            id="trial with cancellation",
        ),
        pytest.param(
            "active",
            {"trial_ending_email_sent_at": INVENTED_EVENT_TIME},
            "trial_ending_email_sent_at_only_for_trial",
            id="paid with trial email",
        ),
        pytest.param(
            "active",
            {"trial_ending_email_next_attempt_at": INVENTED_EVENT_TIME},
            "trial_ending_email_next_attempt_at_only_trial",
            id="paid with next attempt",
        ),
        pytest.param(
            "canceled",
            {"canceled_at": None},
            "canceled_has_canceled_at",
            id="canceled without time",
        ),
        pytest.param(
            "active",
            {"current_period_end": INVENTED_PERIOD_START},
            "current_period_end_after_start",
            id="empty period",
        ),
        pytest.param(
            "trialing",
            {"current_period_end": datetime(2026, 1, 1, tzinfo=UTC)},
            "current_period_end_after_start",
            id="period that ends before its start",
        ),
    ],
)
async def test_subscription_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    subscription_status: str,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: the error names exactly this rule.
    with pytest.raises(IntegrityError, match=f'"ck_subscriptions_{check_name}"'):
        await _add_changed_subscription(
            test_database_session, subscription_status, changed_values
        )


async def test_trial_with_a_price_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a price that really belongs to the plan of the row, so only the
    # rule for trials can refuse it.
    plan_price = await add_new_plan_price(test_database_session)

    # Act and assert
    with pytest.raises(
        IntegrityError, match="ck_subscriptions_plan_price_id_set_exactly_for_paid"
    ):
        await _add_changed_subscription(
            test_database_session,
            "trialing",
            {"plan_id": plan_price.plan_id, "plan_price_id": plan_price.id},
        )


@pytest.mark.parametrize(
    ("column_name", "allowed_values"),
    [
        ("subscription_status", SubscriptionStatus),
        ("payment_method_type", PaymentMethodType),
    ],
    ids=["subscription_status", "payment_method_type"],
)
async def test_allowed_values_of_subscriptions_match_the_constants(
    test_database_session: AsyncSession,
    column_name: str,
    allowed_values: type[StrEnum],
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, f"ck_subscriptions_{column_name}_allowed_values"
    )

    # Assert
    assert database_values == sorted(allowed_values)


# --- Foreign keys ---


async def test_price_of_another_plan_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    other_price = await add_new_plan_price(test_database_session, "synced")

    # Act and assert: the price exists, but not for the plan of the row.
    with pytest.raises(
        IntegrityError, match="fk_subscriptions_plan_price_id_plan_prices"
    ):
        await _add_changed_subscription(
            test_database_session, "active", {"plan_price_id": other_price.id}
        )


@pytest.mark.parametrize(
    ("column_name", "constraint_name"),
    [
        ("user_id", "fk_subscriptions_user_id_users"),
        # A trial, because its plan is checked without a price.
        ("plan_id", "fk_subscriptions_plan_id_plans"),
    ],
    ids=["user_id", "plan_id"],
)
async def test_insert_subscription_fails_when_parent_is_unknown(
    test_database_session: AsyncSession, column_name: str, constraint_name: str
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: an id that no row of the other table has.
    with pytest.raises(IntegrityError, match=constraint_name):
        await _add_changed_subscription(
            test_database_session, "trialing", {column_name: uuid4()}
        )


async def test_delete_user_is_refused_when_user_has_a_subscription(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    subscription = await add_new_subscription(test_database_session)

    # Act and assert
    with pytest.raises(IntegrityError, match="fk_subscriptions_user_id_users"):
        await test_database_session.execute(
            delete(User).where(User.id == subscription.user_id)
        )


@pytest.mark.parametrize(
    ("constraint_name", "expected_definition"),
    [
        (
            "fk_subscriptions_user_id_users",
            "FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT",
        ),
        (
            "fk_subscriptions_plan_id_plans",
            "FOREIGN KEY (plan_id) REFERENCES plans(id) ON DELETE RESTRICT",
        ),
        (
            "fk_subscriptions_plan_price_id_plan_prices",
            "FOREIGN KEY (plan_price_id, plan_id) REFERENCES plan_prices(id, plan_id) "
            "ON DELETE RESTRICT",
        ),
    ],
    ids=["user_id", "plan_id", "plan_price_id"],
)
async def test_foreign_keys_of_subscriptions_use_restrict(
    test_database_session: AsyncSession, constraint_name: str, expected_definition: str
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act: plans and prices can never be deleted, because their own triggers
    # refuse it first. So the test reads the rules from the catalog.
    foreign_key_definition = await read_constraint_definition(
        test_database_session, constraint_name
    )

    # Assert: RESTRICT, not the default NO ACTION.
    assert foreign_key_definition == expected_definition


# --- One trial per user, many paid subscriptions ---


@pytest.mark.parametrize("first_trial_status", TRIAL_STATUSES)
async def test_second_trial_of_a_user_is_rejected(
    test_database_session: AsyncSession, first_trial_status: str
) -> None:
    allure.dynamic.story(ONE_TRIAL_STORY)

    # Arrange
    first_trial = await add_new_subscription(test_database_session, first_trial_status)

    # Act and assert: an old trial counts for ever.
    with pytest.raises(IntegrityError, match="uq_subscriptions_user_id_trial"):
        await add_and_flush(
            test_database_session,
            build_subscription(first_trial.user_id, first_trial.plan_id),
        )


async def test_two_running_paid_subscriptions_beside_a_trial_are_accepted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    trial = await add_new_subscription(test_database_session, "expired")
    plan_price = await add_new_plan_price(test_database_session, "synced")

    # Act: Stripe could have taken the money for both already.
    for _ in range(2):
        await add_and_flush(
            test_database_session,
            build_subscription(trial.user_id, plan_price.plan_id, plan_price.id),
        )

    # Assert
    statuses = await test_database_session.scalars(
        select(Subscription.subscription_status).where(
            Subscription.user_id == trial.user_id
        )
    )
    assert sorted(statuses) == ["active", "active", "expired"]


async def test_trials_of_two_users_are_accepted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ONE_TRIAL_STORY)

    # Act
    await add_new_subscription(test_database_session)
    await add_new_subscription(test_database_session)

    # Assert
    assert await count_rows(test_database_session, Subscription) == 2


async def test_stripe_subscription_id_is_rejected_when_another_row_has_it(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    await add_new_subscription(
        test_database_session, "active", stripe_subscription_id="sub_1"
    )

    # Act and assert
    with pytest.raises(IntegrityError, match="uq_subscriptions_stripe_subscription_id"):
        await add_new_subscription(
            test_database_session, "active", stripe_subscription_id="sub_1"
        )


@pytest.mark.parametrize("subscription_status", ["expired", "canceled"])
async def test_delete_subscription_is_rejected(
    test_database_session: AsyncSession, subscription_status: str
) -> None:
    allure.dynamic.story(ONE_TRIAL_STORY)

    # Arrange
    await add_new_subscription(test_database_session, subscription_status)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, text("DELETE FROM public.subscriptions")
    )

    # Assert: a user without the trial row would get a second trial.
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await count_rows(test_database_session, Subscription) == 1


# --- The user and the kind never change ---


@pytest.mark.parametrize("subscription_status", ["trialing", "expired", "active"])
async def test_change_of_the_user_is_rejected(
    test_database_session: AsyncSession, subscription_status: str
) -> None:
    allure.dynamic.story(ONE_TRIAL_STORY)

    # Arrange: the other user has no subscription, so no other rule is broken.
    await add_new_subscription(test_database_session, subscription_status)
    other_user = await add_new_user(test_database_session)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, update(Subscription).values(user_id=other_user.id)
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


@pytest.mark.parametrize("trial_status", TRIAL_STATUSES)
async def test_trial_never_becomes_paid_and_blocks_a_second_trial(
    test_database_session: AsyncSession, trial_status: str
) -> None:
    allure.dynamic.story(ONE_TRIAL_STORY)

    # Arrange
    trial = await add_new_subscription(test_database_session, trial_status)
    user_id, trial_plan_id = trial.user_id, trial.plan_id
    plan_price = await add_new_plan_price(test_database_session, "synced")

    # Act: all columns of a paid row together, so no other rule is broken.
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        update(Subscription).values(
            is_trial=False,
            subscription_status="active",
            plan_id=plan_price.plan_id,
            plan_price_id=plan_price.id,
            stripe_subscription_id="sub_1",
        ),
    )

    # Assert: the old trial still counts.
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    with pytest.raises(IntegrityError, match="uq_subscriptions_user_id_trial"):
        await add_and_flush(
            test_database_session, build_subscription(user_id, trial_plan_id)
        )


async def test_paid_subscription_never_becomes_a_trial(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    await add_new_subscription(test_database_session, "active")
    trial_plan = await add_new_plan(test_database_session, "trial")

    # Act: all columns of a trial together, so no other rule is broken.
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        update(Subscription).values(
            is_trial=True,
            subscription_status="trialing",
            plan_id=trial_plan.id,
            plan_price_id=None,
            stripe_subscription_id=None,
            payment_method_type=None,
        ),
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


@pytest.mark.parametrize(
    ("subscription_status", "changed_values"),
    [
        ("trialing", {"subscription_status": "expired"}),
        ("trialing", {"trial_ending_email_sent_at": INVENTED_EVENT_TIME}),
        ("trialing", {"trial_ending_email_next_attempt_at": INVENTED_EVENT_TIME}),
        ("active", {"subscription_status": "past_due"}),
        ("past_due", {"subscription_status": "active"}),
        (
            "active",
            {"subscription_status": "canceled", "canceled_at": INVENTED_EVENT_TIME},
        ),
        ("active", {"payment_method_type": "paypal"}),
        (
            "active",
            {
                "current_period_start": datetime(2026, 2, 4, 9, 0, tzinfo=UTC),
                "current_period_end": datetime(2026, 3, 4, 9, 0, tzinfo=UTC),
            },
        ),
    ],
    ids=[
        "trial_expires",
        "trial_email",
        "trial_next_attempt",
        "active_to_past_due",
        "past_due_to_active",
        "active_to_canceled",
        "payment_method",
        "new_period",
    ],
)
async def test_change_of_the_other_subscription_columns_is_allowed(
    test_database_session: AsyncSession,
    subscription_status: str,
    changed_values: dict[str, object],
) -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Arrange
    subscription = await add_new_subscription(
        test_database_session, subscription_status
    )

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, update(Subscription).values(changed_values)
    )

    # Assert
    assert sqlstate is None
    await test_database_session.refresh(subscription)
    assert {
        name: getattr(subscription, name) for name in changed_values
    } == changed_values


async def test_change_to_another_plan_with_its_price_is_allowed(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    subscription = await add_new_subscription(test_database_session, "active")
    new_price = await add_new_plan_price(test_database_session, "synced")

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        update(Subscription).values(
            plan_id=new_price.plan_id, plan_price_id=new_price.id
        ),
    )

    # Assert
    assert sqlstate is None
    await test_database_session.refresh(subscription)
    assert subscription.plan_id == new_price.plan_id
    assert subscription.plan_price_id == new_price.id


@pytest.mark.parametrize(
    ("updated_column_names", "expected_sqlstate"),
    [
        (["subscription_status"], None),
        (["subscription_status", "user_id"], TRIGGER_ERROR_SQLSTATE),
        (["subscription_status", "is_trial"], TRIGGER_ERROR_SQLSTATE),
    ],
    ids=["status_only", "with_user_id", "with_is_trial"],
)
async def test_upsert_is_rejected_when_it_names_a_fixed_column(
    test_database_session: AsyncSession,
    updated_column_names: list[str],
    expected_sqlstate: str | None,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Arrange: the same subscription again, only with another status.
    subscription = await add_new_subscription(
        test_database_session, "active", stripe_subscription_id="sub_1"
    )
    insert_statement = postgresql.insert(Subscription).values(
        build_subscription_column_values(
            subscription.user_id,
            subscription.plan_id,
            subscription.plan_price_id,
            "past_due",
            stripe_subscription_id="sub_1",
        )
    )

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        insert_statement.on_conflict_do_update(
            index_elements=["stripe_subscription_id"],
            set_={
                name: insert_statement.excluded[name] for name in updated_column_names
            },
        ),
    )

    # Assert: the trigger looks at the named columns, not at their values.
    assert sqlstate == expected_sqlstate


# --- What the migration built ---


async def test_update_subscription_sets_updated_at(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: an old time, because `now()` stays the same in one transaction.
    old_time = datetime(2026, 1, 1, tzinfo=UTC)
    trial = await add_new_subscription(test_database_session, updated_at=old_time)
    updated_at_before = trial.updated_at

    # Act
    trial.subscription_status = SubscriptionStatus.EXPIRED
    await test_database_session.flush()

    # Assert
    current_time = await test_database_session.scalar(select(func.now()))
    assert updated_at_before == old_time
    assert trial.updated_at == current_time


async def test_subscriptions_table_has_the_triggers_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "subscriptions"
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER reject_delete_on_subscriptions "
        "BEFORE DELETE ON public.subscriptions "
        "FOR EACH ROW EXECUTE FUNCTION reject_delete()",
        "CREATE TRIGGER reject_update_on_subscriptions "
        "BEFORE UPDATE OF user_id, is_trial ON public.subscriptions "
        "FOR EACH ROW EXECUTE FUNCTION reject_update()",
        "CREATE TRIGGER set_updated_at_on_subscriptions "
        "BEFORE UPDATE ON public.subscriptions "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    ]


async def test_subscriptions_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(
        test_database_session, "subscriptions"
    )

    # Assert
    assert index_definitions == EXPECTED_SUBSCRIPTIONS_INDEX_DEFINITIONS
