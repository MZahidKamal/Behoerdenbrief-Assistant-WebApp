"""Integration tests: the table `invoices` (T-203) on the TestDB.

Most tests write rows through the model `Invoice` with a real session, so the
model and the migration are checked together. A refused row must name its own
constraint, so a test can never pass because of another error. Random rows are
in `test_billing_random_rows.py`.

Row level security, the rights and the way down and up are the same for all
billing tables. Their tests are in `test_billing_tables.py`.
"""

from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.billing.constants import Currency, InvoiceStatus
from app.features.billing.models import Invoice
from tests.factories.billing import (
    INVENTED_EVENT_TIME,
    INVENTED_PERIOD_START,
    build_invoice,
    build_invoice_column_values,
    build_subscription,
)
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import (
    add_and_flush,
    add_new_invoice,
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

# The error code of Postgres for RAISE EXCEPTION.
TRIGGER_ERROR_SQLSTATE = "P0001"

# Every index of the table, as Postgres writes it (DATA_MODEL §7).
EXPECTED_INVOICES_INDEX_DEFINITIONS = [
    "CREATE INDEX ix_invoices_subscription_id "
    "ON public.invoices USING btree (subscription_id)",
    "CREATE INDEX ix_invoices_user_id_issued_at "
    "ON public.invoices USING btree (user_id, issued_at)",
    "CREATE UNIQUE INDEX pk_invoices ON public.invoices USING btree (id)",
    "CREATE UNIQUE INDEX uq_invoices_stripe_invoice_id "
    "ON public.invoices USING btree (stripe_invoice_id)",
]


async def test_draft_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    draft = await add_new_invoice(test_database_session, "draft")

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(draft.id, UUID)
    assert draft.created_at == current_time
    assert draft.updated_at == current_time

    # Every column that may be empty is empty: Stripe fills them later.
    optional_values = {
        column.name: getattr(draft, column.name)
        for column in Invoice.__table__.columns
        if column.nullable
    }
    assert optional_values == dict.fromkeys(
        [
            "invoice_number",
            "hosted_invoice_url",
            "invoice_pdf_url",
            "issued_at",
            "paid_at",
        ]
    )


@pytest.mark.parametrize(
    "missing_column_name",
    [
        "user_id",
        "subscription_id",
        "stripe_invoice_id",
        "amount_cents",
        "currency",
        "invoice_status",
    ],
)
async def test_insert_invoice_fails_when_required_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT without the column.
    subscription = await add_new_subscription(test_database_session, "active")
    column_values = build_invoice_column_values(
        subscription.user_id, subscription.id, "draft"
    )
    del column_values[missing_column_name]
    invoices_table = Base.metadata.tables["invoices"]

    # Act and assert: none of these columns has a default.
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(invoices_table).values(column_values)
        )


@pytest.mark.parametrize(
    ("invoice_status", "changed_values"),
    [
        *(
            pytest.param(invoice_status, {}, id=invoice_status.value)
            for invoice_status in InvoiceStatus
        ),
        pytest.param(
            "draft",
            {"invoice_number": "INVENTED-1", "issued_at": INVENTED_PERIOD_START},
            id="draft with number and date",
        ),
        pytest.param("paid", {"amount_cents": 0}, id="amount 0"),
        pytest.param(
            "open", {"hosted_invoice_url": None, "invoice_pdf_url": None}, id="no links"
        ),
    ],
)
async def test_invoice_accepts_every_valid_row(
    test_database_session: AsyncSession,
    invoice_status: str,
    changed_values: dict[str, object],
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    await add_new_invoice(test_database_session, invoice_status, **changed_values)

    # Assert
    assert await count_rows(test_database_session, Invoice) == 1


@pytest.mark.parametrize(
    ("invoice_status", "changed_values", "check_name"),
    [
        pytest.param(
            "open",
            {"amount_cents": -1},
            "amount_cents_not_negative",
            id="negative amount",
        ),
        pytest.param(
            "open", {"currency": "USD"}, "currency_allowed_values", id="dollar"
        ),
        pytest.param(
            "open", {"currency": "eur"}, "currency_allowed_values", id="small letters"
        ),
        pytest.param(
            "deleted", {}, "invoice_status_allowed_values", id="unknown status"
        ),
        pytest.param(
            "paid", {"paid_at": None}, "paid_at_set_exactly_when_paid", id="no payment"
        ),
        *(
            pytest.param(
                invoice_status,
                {"paid_at": INVENTED_EVENT_TIME},
                "paid_at_set_exactly_when_paid",
                id=f"payment while {invoice_status}",
            )
            for invoice_status in ("draft", "open", "uncollectible", "void")
        ),
        *(
            pytest.param(
                invoice_status,
                {column_name: None},
                f"{column_name}_missing_only_for_draft",
                id=f"{invoice_status} without {column_name}",
            )
            for invoice_status in ("open", "paid", "uncollectible", "void")
            for column_name in ("invoice_number", "issued_at")
        ),
    ],
)
async def test_invoice_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    invoice_status: str,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: the error names exactly this rule.
    with pytest.raises(IntegrityError, match=f'"ck_invoices_{check_name}"'):
        await add_new_invoice(test_database_session, invoice_status, **changed_values)


@pytest.mark.parametrize("column_name", ["hosted_invoice_url", "invoice_pdf_url"])
@pytest.mark.parametrize(
    "wrong_link",
    [
        "",
        "https://",
        "http://example.invalid/i/1",
        "HTTPS://example.invalid/i/1",
        " https://example.invalid/i/1",
        "https://example.invalid/i 1",
        "https://example.invalid/i/1\n",
        "javascript:alert(1)//https://example.invalid",
    ],
)
async def test_invoice_rejects_link_that_is_not_https(
    test_database_session: AsyncSession, column_name: str, wrong_link: str
) -> None:
    allure.dynamic.story("SECURITY §14")

    # Act and assert
    with pytest.raises(IntegrityError, match=f'"ck_invoices_{column_name}_format"'):
        await add_new_invoice(test_database_session, **{column_name: wrong_link})


@pytest.mark.parametrize(
    ("column_name", "allowed_values"),
    [("currency", Currency), ("invoice_status", InvoiceStatus)],
    ids=["currency", "invoice_status"],
)
async def test_allowed_values_of_invoices_match_the_constants(
    test_database_session: AsyncSession,
    column_name: str,
    allowed_values: type[StrEnum],
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, f"ck_invoices_{column_name}_allowed_values"
    )

    # Assert
    assert database_values == sorted(allowed_values)


# --- Foreign keys and the unique rule ---


async def test_invoice_of_another_user_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    subscription = await add_new_subscription(test_database_session, "active")
    other_user = await add_new_user(test_database_session)

    # Act and assert: both rows exist, but they do not belong together.
    with pytest.raises(
        IntegrityError, match="fk_invoices_subscription_id_subscriptions"
    ):
        await add_and_flush(
            test_database_session, build_invoice(other_user.id, subscription.id)
        )


async def test_insert_invoice_fails_when_subscription_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    user = await add_new_user(test_database_session)

    # Act and assert
    with pytest.raises(
        IntegrityError, match="fk_invoices_subscription_id_subscriptions"
    ):
        await add_and_flush(test_database_session, build_invoice(user.id, uuid4()))


@pytest.mark.parametrize(
    ("constraint_name", "expected_definition"),
    [
        (
            "fk_invoices_user_id_users",
            "FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT",
        ),
        (
            "fk_invoices_subscription_id_subscriptions",
            "FOREIGN KEY (subscription_id, user_id) "
            "REFERENCES subscriptions(id, user_id) ON DELETE RESTRICT",
        ),
    ],
    ids=["user_id", "subscription_id"],
)
async def test_foreign_keys_of_invoices_use_restrict(
    test_database_session: AsyncSession, constraint_name: str, expected_definition: str
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act: the subscription refuses to be deleted first, and it also protects
    # the user. So the test reads the rules from the catalog.
    foreign_key_definition = await read_constraint_definition(
        test_database_session, constraint_name
    )

    # Assert: RESTRICT, not the default NO ACTION.
    assert foreign_key_definition == expected_definition


async def test_stripe_invoice_id_is_rejected_when_another_invoice_has_it(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    await add_new_invoice(test_database_session, stripe_invoice_id="in_1")

    # Act and assert
    with pytest.raises(IntegrityError, match="uq_invoices_stripe_invoice_id"):
        await add_new_invoice(test_database_session, stripe_invoice_id="in_1")


@pytest.mark.parametrize("invoice_status", ["draft", "paid"])
async def test_delete_invoice_is_rejected(
    test_database_session: AsyncSession, invoice_status: str
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    await add_new_invoice(test_database_session, invoice_status)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, text("DELETE FROM public.invoices")
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await count_rows(test_database_session, Invoice) == 1


# --- The user and the subscription never change ---


async def test_change_of_the_subscription_of_an_invoice_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange: both subscriptions have the same user, so no other rule is broken.
    subscription = await add_new_subscription(test_database_session, "active")
    second_subscription = build_subscription(
        subscription.user_id, subscription.plan_id, subscription.plan_price_id
    )
    await add_and_flush(test_database_session, second_subscription)
    await add_and_flush(
        test_database_session, build_invoice(subscription.user_id, subscription.id)
    )

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        update(Invoice).values(subscription_id=second_subscription.id),
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


async def test_change_of_the_user_of_an_invoice_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    await add_new_invoice(test_database_session)
    other_user = await add_new_user(test_database_session)

    # Act: the foreign key over both columns would refuse this change too. The
    # trigger runs first, so its own error code proves that it did the work.
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, update(Invoice).values(user_id=other_user.id)
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


async def test_move_of_an_invoice_to_the_subscription_of_another_user_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    await add_new_invoice(test_database_session)
    other_subscription = await add_new_subscription(test_database_session, "active")

    # Act: both columns together, so the foreign key is not broken.
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        update(Invoice).values(
            user_id=other_subscription.user_id, subscription_id=other_subscription.id
        ),
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


# --- Changes that Stripe sends ---


async def test_draft_becomes_open_and_then_paid(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Arrange
    invoice = await add_new_invoice(test_database_session, "draft")

    # Act: Stripe finalizes the draft, and then the user pays.
    invoice.invoice_status = InvoiceStatus.OPEN
    invoice.invoice_number = "INVENTED-0001"
    invoice.issued_at = INVENTED_PERIOD_START
    await test_database_session.flush()
    invoice.invoice_status = InvoiceStatus.PAID
    invoice.paid_at = INVENTED_EVENT_TIME
    await test_database_session.flush()

    # Assert
    await test_database_session.refresh(invoice)
    assert invoice.invoice_status == "paid"
    assert invoice.paid_at == INVENTED_EVENT_TIME


async def test_update_invoice_sets_updated_at(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: an old time, because `now()` stays the same in one transaction.
    old_time = datetime(2026, 1, 1, tzinfo=UTC)
    invoice = await add_new_invoice(test_database_session, updated_at=old_time)
    updated_at_before = invoice.updated_at

    # Act
    invoice.invoice_status = InvoiceStatus.VOID
    await test_database_session.flush()

    # Assert
    current_time = await test_database_session.scalar(select(func.now()))
    assert updated_at_before == old_time
    assert invoice.updated_at == current_time


# --- What the migration built ---


async def test_invoices_table_has_the_triggers_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "invoices"
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER reject_delete_on_invoices "
        "BEFORE DELETE ON public.invoices "
        "FOR EACH ROW EXECUTE FUNCTION reject_delete()",
        "CREATE TRIGGER reject_update_on_invoices "
        "BEFORE UPDATE OF user_id, subscription_id ON public.invoices "
        "FOR EACH ROW EXECUTE FUNCTION reject_update()",
        "CREATE TRIGGER set_updated_at_on_invoices "
        "BEFORE UPDATE ON public.invoices "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    ]


async def test_invoices_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(test_database_session, "invoices")

    # Assert
    assert index_definitions == EXPECTED_INVOICES_INDEX_DEFINITIONS
