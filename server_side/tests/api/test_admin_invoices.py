"""API tests: `GET /api/v1/admin/invoices` (T-328, API_DESIGN §5.7).

The rules of the period are tested in `test_admin_list_periods.py`, the access
in `test_admin_overviews_access.py`.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import allure
import pytest

from app.features.billing.constants import (
    InvoiceStatus,
    PaymentMethodType,
    SubscriptionStatus,
)
from tests.factories.billing import build_invoice
from tests.support.admin_lists import (
    INVOICES_PATH,
    AdminListTest,
    save_listed_account,
    save_purged_account,
)
from tests.support.admin_requests import fail_every_audit_entry, read_audit_rows
from tests.support.database_rows import save_and_commit_rows, save_subscription_of_user
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("admin")]

STORY = "AD-09"
ISSUED_AT = datetime(2026, 5, 4, 9, 0, tzinfo=UTC)
VIEW_ENTRY = {
    "action_type": "view",
    "target_table": "invoices",
    "target_id": None,
    "change_details": None,
}


async def _save_invoice(
    list_test: AdminListTest,
    user_id: UUID,
    invoice_number: str | None,
    invoice_status: str = InvoiceStatus.OPEN,
    **column_values: object,
) -> None:
    # Each invoice has its own subscription.
    subscription_id = await save_subscription_of_user(
        list_test.engine, user_id, SubscriptionStatus.ACTIVE
    )
    await save_and_commit_rows(
        list_test.engine,
        build_invoice(
            user_id,
            subscription_id,
            invoice_status,
            invoice_number=invoice_number,
            **column_values,
        ),
    )


async def _read_numbers(
    list_test: AdminListTest, parameters: dict[str, str | int]
) -> list[str | None]:
    response = await list_test.get(INVOICES_PATH, parameters)
    assert response.status_code == 200
    return [item["invoice_number"] for item in response.json()["items"]]


async def test_list_invoices_returns_exactly_the_documented_fields(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    user_id = await save_listed_account(
        admin_list_test.engine,
        customer_number="C-700001",
        email="rahim@example.test",
        stripe_customer_id="cus_invented",
    )
    subscription_id = await save_subscription_of_user(
        admin_list_test.engine,
        user_id,
        SubscriptionStatus.ACTIVE,
        payment_method_type=PaymentMethodType.VISA,
    )
    await save_and_commit_rows(
        admin_list_test.engine,
        build_invoice(
            user_id,
            subscription_id,
            InvoiceStatus.PAID,
            invoice_number="INV-1",
            issued_at=ISSUED_AT,
            paid_at=ISSUED_AT + timedelta(hours=2),
        ),
    )

    # Act
    response = await admin_list_test.get(INVOICES_PATH)

    # Assert: no email, no name, no id and no link of Stripe.
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "invoice_number": "INV-1",
                "customer_number": "C-700001",
                "amount_cents": 650,
                "currency": "EUR",
                "invoice_status": "paid",
                "payment_method_type": "visa",
                "issued_at": "2026-05-04T09:00:00Z",
                "paid_at": "2026-05-04T11:00:00Z",
            }
        ],
        "page": 1,
        "page_size": 20,
        "total_items": 1,
        "total_pages": 1,
    }


async def test_list_invoices_shows_a_draft_and_a_purged_account(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange: billing data outlives the account (SECURITY §2).
    user_id = await save_purged_account(
        admin_list_test.engine, customer_number="C-700002"
    )
    subscription_id = await save_subscription_of_user(
        admin_list_test.engine,
        user_id,
        SubscriptionStatus.ACTIVE,
        payment_method_type=None,
    )
    await save_and_commit_rows(
        admin_list_test.engine,
        build_invoice(user_id, subscription_id, InvoiceStatus.DRAFT),
    )

    # Act
    response = await admin_list_test.get(INVOICES_PATH)

    # Assert
    assert response.status_code == 200
    assert response.json()["items"] == [
        {
            "invoice_number": None,
            "customer_number": "C-700002",
            "amount_cents": 650,
            "currency": "EUR",
            "invoice_status": "draft",
            "payment_method_type": None,
            "issued_at": None,
            "paid_at": None,
        }
    ]


@pytest.mark.parametrize("invoice_status", list(InvoiceStatus))
async def test_list_invoices_has_only_the_wanted_status(
    admin_list_test: AdminListTest, invoice_status: InvoiceStatus
) -> None:
    allure.dynamic.story(STORY)

    # Arrange: one invoice for each status.
    for status in InvoiceStatus:
        await _save_invoice(
            admin_list_test, admin_list_test.admin_user_id, f"INV-{status}", status
        )

    # Act
    numbers = await _read_numbers(admin_list_test, {"invoice_status": invoice_status})

    # Assert
    assert numbers == [f"INV-{invoice_status}"]


async def test_list_invoices_combines_the_status_and_the_period(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    user_id = admin_list_test.admin_user_id
    june = ISSUED_AT + timedelta(days=31)
    await _save_invoice(admin_list_test, user_id, "OPEN-MAY", issued_at=ISSUED_AT)
    await _save_invoice(admin_list_test, user_id, "OPEN-JUNE", issued_at=june)
    await _save_invoice(
        admin_list_test, user_id, "VOID-MAY", InvoiceStatus.VOID, issued_at=ISSUED_AT
    )

    # Act
    numbers = await _read_numbers(
        admin_list_test,
        {"invoice_status": "open", "from": "2026-05-01", "to": "2026-05-31"},
    )

    # Assert
    assert numbers == ["OPEN-MAY"]


async def test_list_invoices_returns_422_when_the_status_is_unknown(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story(STORY)

    response = await admin_list_test.get(INVOICES_PATH, {"invoice_status": "refunded"})

    assert response.status_code == 422
    assert [error["pointer"] for error in response.json().get("errors", [])] == [
        "/query/invoice_status"
    ]
    assert (
        await read_audit_rows(admin_list_test.engine, admin_list_test.admin_user_id)
        == []
    )


async def test_list_invoices_has_each_invoice_once_with_the_drafts_first(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("API_DESIGN §1.6")

    # Arrange: two drafts, one newest invoice and three with the same time.
    user_id = admin_list_test.admin_user_id
    for number in ("SAME-1", "SAME-2", "SAME-3"):
        await _save_invoice(admin_list_test, user_id, number, issued_at=ISSUED_AT)
    await _save_invoice(
        admin_list_test, user_id, "NEWEST", issued_at=ISSUED_AT + timedelta(seconds=1)
    )
    for number in ("DRAFT-1", "DRAFT-2"):
        await _save_invoice(admin_list_test, user_id, number, InvoiceStatus.DRAFT)

    # Act
    pages = [
        await _read_numbers(admin_list_test, {"page": page, "page_size": 1})
        for page in range(1, 8)
    ]

    # Assert
    numbers = [str(number) for page in pages for number in page]
    assert sorted(numbers[:2]) == ["DRAFT-1", "DRAFT-2"]
    assert numbers[2] == "NEWEST"
    assert sorted(numbers[3:]) == ["SAME-1", "SAME-2", "SAME-3"]


async def test_list_invoices_writes_one_view_entry_for_each_page(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("AD-13")

    # Act: an empty list, then a list with an invoice, its page 2 and a filter.
    entry_counts = []
    parameters: list[dict[str, str | int]] = [
        {},
        {"page_size": 1},
        {"page": 2, "page_size": 1},
        {"invoice_status": "void", "from": "2026-05-01"},
    ]
    for page_parameters in parameters:
        response = await admin_list_test.get(INVOICES_PATH, page_parameters)
        assert response.status_code == 200
        audit_rows = await read_audit_rows(
            admin_list_test.engine, admin_list_test.admin_user_id
        )
        entry_counts.append(len(audit_rows))
        if len(entry_counts) == 1:
            await _save_invoice(admin_list_test, admin_list_test.admin_user_id, "INV-1")

    # Assert: no filter and no id.
    assert entry_counts == [1, 2, 3, 4]
    assert audit_rows == [VIEW_ENTRY] * 4


async def test_list_invoices_gives_no_data_when_the_audit_entry_fails(
    admin_list_test: AdminListTest, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("AD-13")

    # Arrange
    await _save_invoice(admin_list_test, admin_list_test.admin_user_id, "INV-SECRET")
    fail_every_audit_entry(monkeypatch)

    # Act
    response = await admin_list_test.get(INVOICES_PATH)

    # Assert
    assert response.status_code == 500
    assert response.json().get("code") == "internal_error"
    assert "INV-SECRET" not in response.text


async def test_list_invoices_needs_the_same_queries_for_1_and_20_invoices(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("ARCHITECTURE §5")

    # Arrange, act: every invoice belongs to another account.
    statement_counts = []
    for numbers in (range(1), range(1, 20)):
        for number in numbers:
            user_id = await save_listed_account(admin_list_test.engine)
            await _save_invoice(admin_list_test, user_id, f"INV-{number}")
        with record_sql_statements(admin_list_test.engine, "") as statements:
            response = await admin_list_test.get(INVOICES_PATH)
        assert len(response.json().get("items", [])) == numbers.stop
        statement_counts.append(len(statements))

    # Assert
    assert statement_counts[0] == statement_counts[1]
