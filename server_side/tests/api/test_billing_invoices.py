"""API tests: `GET /billing/invoices` (T-306, API_DESIGN §4.8).

Every amount, number and link is invented. The tests compare whole answers, so a
field that the user must not see is found.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.billing.constants import InvoiceStatus, SubscriptionStatus
from app.features.users.constants import AccountStatus
from tests.factories.billing import build_invoice
from tests.support.access_tokens import sign_access_token
from tests.support.authenticated_requests import (
    NOW,
    build_bearer_header,
    build_claims,
    save_user,
)
from tests.support.database_rows import save_and_commit_rows, save_subscription_of_user
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("billing")]

STORY = "PRD B-06"
INVOICES_PATH = "/api/v1/billing/invoices"
ISSUED_AT = datetime(2026, 5, 4, 9, 0, tzinfo=UTC)


async def _save_user_with_subscription(
    engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    subscription_status: str = SubscriptionStatus.ACTIVE,
) -> tuple[UUID, UUID, dict[str, str]]:
    user_id = await save_user(engine, AccountStatus.ACTIVE)
    subscription_id = await save_subscription_of_user(
        engine,
        user_id,
        subscription_status,
        current_period_end=NOW + timedelta(days=7),
    )
    access_token = sign_access_token(build_claims(user_id), signing_key)
    return user_id, subscription_id, build_bearer_header(access_token)


async def test_list_own_invoices_returns_401_without_a_login(
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    response = await server_error_client.get(INVOICES_PATH)

    assert response.status_code == 401
    assert response.json().get("code") == "authentication_required"


async def test_list_own_invoices_returns_exactly_the_documented_fields(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    user_id, subscription_id, header = await _save_user_with_subscription(
        test_database_engine, signing_key
    )
    paid_id, draft_id = uuid4(), uuid4()
    await save_and_commit_rows(
        test_database_engine,
        build_invoice(
            user_id,
            subscription_id,
            InvoiceStatus.PAID,
            id=paid_id,
            invoice_number="INV-1",
            issued_at=ISSUED_AT,
            paid_at=ISSUED_AT + timedelta(hours=2),
        ),
        build_invoice(user_id, subscription_id, InvoiceStatus.DRAFT, id=draft_id),
    )

    # Act
    response = await server_error_client.get(INVOICES_PATH, headers=header)

    # Assert: the draft first; no id of Stripe and no subscription.
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": str(draft_id),
                "invoice_number": None,
                "amount_cents": 650,
                "currency": "EUR",
                "invoice_status": "draft",
                "invoice_pdf_url": None,
                "hosted_invoice_url": None,
                "issued_at": None,
                "paid_at": None,
            },
            {
                "id": str(paid_id),
                "invoice_number": "INV-1",
                "amount_cents": 650,
                "currency": "EUR",
                "invoice_status": "paid",
                "invoice_pdf_url": "https://example.invalid/i/1/pdf",
                "hosted_invoice_url": "https://example.invalid/i/1",
                "issued_at": "2026-05-04T09:00:00Z",
                "paid_at": "2026-05-04T11:00:00Z",
            },
        ],
        "page": 1,
        "page_size": 20,
        "total_items": 2,
        "total_pages": 1,
    }


@pytest.mark.parametrize(
    "subscription_status",
    [
        SubscriptionStatus.ACTIVE,
        SubscriptionStatus.PAST_DUE,
        SubscriptionStatus.CANCELED,
    ],
)
async def test_list_own_invoices_shows_every_status_also_when_read_only(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    subscription_status: SubscriptionStatus,
) -> None:
    allure.dynamic.story("PRD B-09")

    # Arrange: a canceled or unpaid subscription makes the account read-only.
    user_id, subscription_id, header = await _save_user_with_subscription(
        test_database_engine, signing_key, subscription_status
    )
    await save_and_commit_rows(
        test_database_engine,
        *[build_invoice(user_id, subscription_id, status) for status in InvoiceStatus],
    )

    # Act
    response = await server_error_client.get(INVOICES_PATH, headers=header)

    # Assert
    assert response.status_code == 200
    assert {item["invoice_status"] for item in response.json()["items"]} == {
        "draft",
        "open",
        "paid",
        "uncollectible",
        "void",
    }


async def test_list_own_invoices_never_shows_an_invoice_of_another_user(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("SECURITY §4")

    # Arrange: each user has one invoice.
    user_id, subscription_id, header = await _save_user_with_subscription(
        test_database_engine, signing_key
    )
    other_user_id, other_subscription_id, _ = await _save_user_with_subscription(
        test_database_engine, signing_key
    )
    own_invoice_id = uuid4()
    await save_and_commit_rows(
        test_database_engine,
        build_invoice(user_id, subscription_id, id=own_invoice_id),
        build_invoice(other_user_id, other_subscription_id),
    )

    # Act: also with a parameter that names the other user.
    own_answer = await server_error_client.get(INVOICES_PATH, headers=header)
    asked_answer = await server_error_client.get(
        INVOICES_PATH, params={"user_id": str(other_user_id)}, headers=header
    )

    # Assert
    for response in (own_answer, asked_answer):
        assert response.status_code == 200
        assert [item["id"] for item in response.json()["items"]] == [
            str(own_invoice_id)
        ]
        assert response.json()["total_items"] == 1


async def test_list_own_invoices_has_each_invoice_once_on_its_pages(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §1.6")

    # Arrange: four invoices with the same time and one newer.
    user_id, subscription_id, header = await _save_user_with_subscription(
        test_database_engine, signing_key
    )
    invoice_ids = [uuid4() for _ in range(5)]
    issue_times = [ISSUED_AT] * 4 + [ISSUED_AT + timedelta(seconds=1)]
    await save_and_commit_rows(
        test_database_engine,
        *[
            build_invoice(user_id, subscription_id, id=invoice_id, issued_at=issued_at)
            for invoice_id, issued_at in zip(invoice_ids, issue_times, strict=True)
        ],
    )

    # Act
    pages = []
    for page in (1, 2, 3):
        response = await server_error_client.get(
            INVOICES_PATH, params={"page": page, "page_size": 2}, headers=header
        )
        assert response.status_code == 200
        pages.append([item["id"] for item in response.json()["items"]])

    # Assert
    assert [len(page) for page in pages] == [2, 2, 1]
    assert pages[0][0] == str(invoice_ids[-1])
    assert sorted(invoice_id for page in pages for invoice_id in page) == sorted(
        str(invoice_id) for invoice_id in invoice_ids
    )


async def test_list_own_invoices_reads_no_items_when_page_is_beyond_the_end(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §1.6")

    # Arrange
    user_id, subscription_id, header = await _save_user_with_subscription(
        test_database_engine, signing_key
    )
    await save_and_commit_rows(
        test_database_engine, build_invoice(user_id, subscription_id)
    )

    # Act: a page number that Postgres could not use as an offset.
    with record_sql_statements(test_database_engine, "OFFSET") as page_statements:
        response = await server_error_client.get(
            INVOICES_PATH, params={"page": 10**30}, headers=header
        )

    # Assert
    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total_items"] == 1
    assert page_statements == []
