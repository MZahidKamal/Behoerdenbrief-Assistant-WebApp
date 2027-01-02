"""API tests: `GET /api/v1/admin/users` (T-327, API_DESIGN §5.7).

The access is tested in `test_admin_overviews_access.py`, the masked search text
in `test_admin_search_log.py`. Every name, email and address is invented.
"""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy import delete

from app.core.database import create_session_factory
from app.features.billing.constants import SubscriptionStatus
from app.features.letters.models import Letter
from app.features.replies.constants import DocumentStatus
from app.features.transactions.constants import TransactionStatus
from app.features.users.constants import AccountStatus
from app.features.users.repository import UserIdentity
from tests.factories.letters import build_letter
from tests.factories.replies import build_reply_document
from tests.factories.transactions import build_transaction
from tests.support.admin_lists import (
    USERS_PATH,
    AdminListTest,
    save_listed_account,
    save_purged_account,
)
from tests.support.admin_requests import fail_every_audit_entry, read_audit_rows
from tests.support.authenticated_requests import NOW
from tests.support.database_rows import save_and_commit_rows, save_subscription_of_user
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("admin")]

STORY = "AD-08"
CREATED_AT = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)
VIEW_ENTRY = {
    "action_type": "view",
    "target_table": "users",
    "target_id": None,
    "change_details": None,
}
SECOND_IDENTITY = UserIdentity(
    first_name="Karima", last_name="Begum", date_of_birth=date(1985, 2, 3)
)


async def _read_emails(
    list_test: AdminListTest, parameters: dict[str, str | int]
) -> list[str | None]:
    response = await list_test.get(USERS_PATH, parameters)
    assert response.status_code == 200
    return [item["email"] for item in response.json()["items"]]


async def _save_letter(list_test: AdminListTest, user_id: UUID) -> UUID:
    letter_id = uuid4()
    await save_and_commit_rows(list_test.engine, build_letter(user_id, id=letter_id))
    return letter_id


async def test_list_users_returns_exactly_the_documented_fields(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    user_id = await save_listed_account(
        admin_list_test.engine,
        customer_number="C-700001",
        email="rahim@example.test",
        stripe_customer_id="cus_invented",
        created_at=CREATED_AT,
    )
    await save_subscription_of_user(
        admin_list_test.engine, user_id, SubscriptionStatus.ACTIVE
    )

    # Act
    response = await admin_list_test.get(USERS_PATH, {"search": "C-700001"})

    # Assert: no address, no date of birth, no hash and no id of Stripe.
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "user_id": str(user_id),
                "customer_number": "C-700001",
                "email": "rahim@example.test",
                "first_name": "Rahim",
                "last_name": "Uddin",
                "account_status": "active",
                "subscription_status": "active",
                "transaction_count": 0,
                "download_count": 0,
                "created_at": "2026-03-01T09:00:00Z",
            }
        ],
        "page": 1,
        "page_size": 20,
        "total_items": 1,
        "total_pages": 1,
    }


async def test_list_users_never_reads_the_address_the_birth_date_or_the_hash(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("SECURITY §3")
    await save_listed_account(admin_list_test.engine)

    # Act: the page is the only query of the request with an offset.
    with record_sql_statements(admin_list_test.engine, "OFFSET") as page_statements:
        response = await admin_list_test.get(USERS_PATH)

    # Assert
    assert response.status_code == 200
    [page_statement] = page_statements
    assert "first_name_encrypted" in page_statement
    for column_name in (
        "address_line_encrypted",
        "postal_code_encrypted",
        "city_encrypted",
        "date_of_birth_encrypted",
        "identity_hash",
        "stripe_customer_id",
    ):
        assert column_name not in page_statement


@pytest.mark.parametrize(
    ("search_text", "expected_emails"),
    [
        ("C-700001", ["anna@example.test"]),
        ("c-700001", ["anna@example.test"]),
        ("  C-7000 ", ["bert@example.test", "anna@example.test"]),
        ("anna@example.test", ["anna@example.test"]),
        ("ANNA@Example.Test", ["anna@example.test"]),
        ("ann", ["anna@example.test"]),
        # Only the beginning counts.
        ("example.test", []),
        ("700001", []),
        # No name search: the database cannot search in encrypted names.
        ("Rahim", []),
    ],
    ids=[
        "number",
        "small-c",
        "number-prefix-with-spaces",
        "email",
        "email-capitals",
        "email-prefix",
        "inside-email",
        "inside-number",
        "name",
    ],
)
async def test_list_users_finds_a_number_or_an_email_by_its_beginning(
    admin_list_test: AdminListTest, search_text: str, expected_emails: list[str]
) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    await save_listed_account(
        admin_list_test.engine,
        customer_number="C-700001",
        email="anna@example.test",
        created_at=CREATED_AT,
    )
    await save_listed_account(
        admin_list_test.engine,
        customer_number="C-700002",
        email="bert@example.test",
        created_at=CREATED_AT + timedelta(days=1),
    )

    # Act
    emails = await _read_emails(admin_list_test, {"search": search_text})

    # Assert
    assert emails == expected_emails


@pytest.mark.parametrize(
    ("search_text", "expected_emails"),
    [
        ("a%", ["a%b@example.test"]),
        ("a_", ["a_b@example.test"]),
        ("a\\", ["a\\b@example.test"]),
        ("%%", []),
        ("__", []),
    ],
    ids=["percent", "underscore", "backslash", "two-percents", "two-underscores"],
)
async def test_list_users_takes_the_wildcards_of_sql_as_normal_characters(
    admin_list_test: AdminListTest, search_text: str, expected_emails: list[str]
) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    for email in (
        "axb@example.test",
        "a%b@example.test",
        "a_b@example.test",
        "a\\b@example.test",
    ):
        await save_listed_account(admin_list_test.engine, email=email)

    # Act
    emails = await _read_emails(admin_list_test, {"search": search_text})

    # Assert
    assert emails == expected_emails


@pytest.mark.parametrize("search_text", ["", "   "], ids=["empty", "spaces"])
async def test_list_users_shows_everyone_when_the_search_is_empty(
    admin_list_test: AdminListTest, search_text: str
) -> None:
    allure.dynamic.story(STORY)
    await save_listed_account(admin_list_test.engine)

    response = await admin_list_test.get(USERS_PATH, {"search": search_text})

    assert response.status_code == 200
    # The admin is an account too.
    assert response.json()["total_items"] == 2


@pytest.mark.parametrize(
    ("search_text", "code"),
    [
        ("a", "too_short"),
        ("  a  ", "too_short"),
        ("a" * 255, "too_long"),
        ("ab\x00", "invalid_format"),
    ],
    ids=["one-sign", "one-sign-with-spaces", "255-signs", "nul"],
)
async def test_list_users_returns_422_and_logs_nothing_when_search_is_wrong(
    admin_list_test: AdminListTest, search_text: str, code: str
) -> None:
    allure.dynamic.story(STORY)

    # Act
    response = await admin_list_test.get(USERS_PATH, {"search": search_text})

    # Assert
    assert response.status_code == 422
    assert response.json().get("code") == "validation_failed"
    assert [
        (error["pointer"], error["code"]) for error in response.json()["errors"]
    ] == [("/query/search", code)]
    assert (
        await read_audit_rows(admin_list_test.engine, admin_list_test.admin_user_id)
        == []
    )


@pytest.mark.parametrize("length", [2, 254])
async def test_list_users_allows_the_shortest_and_the_longest_search(
    admin_list_test: AdminListTest, length: int
) -> None:
    allure.dynamic.story(STORY)

    emails = await _read_emails(admin_list_test, {"search": f" {'q' * length} "})

    assert emails == []


async def test_list_users_shows_a_deleted_account_but_no_data_of_a_purged_one(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("SECURITY §3")

    # Arrange
    await save_listed_account(
        admin_list_test.engine,
        SECOND_IDENTITY,
        customer_number="C-700001",
        email="karima@example.test",
        account_status=AccountStatus.DELETED.value,
        created_at=CREATED_AT,
    )
    await save_purged_account(
        admin_list_test.engine,
        customer_number="C-700002",
        created_at=CREATED_AT + timedelta(days=1),
    )

    # Act
    response = await admin_list_test.get(USERS_PATH, {"search": "C-70000"})

    # Assert
    assert response.status_code == 200
    assert [
        (
            item["account_status"],
            item["email"],
            item["first_name"],
            item["last_name"],
        )
        for item in response.json()["items"]
    ] == [
        ("purged", None, None, None),
        ("deleted", "karima@example.test", "Karima", "Begum"),
    ]


@pytest.mark.parametrize(
    ("subscriptions", "expected_status"),
    [
        ([], None),
        ([("trialing", NOW + timedelta(seconds=1))], "trialing"),
        # The hourly job is late: the stored status is still `trialing`.
        ([("trialing", NOW)], "expired"),
        ([("expired", NOW - timedelta(days=1))], "expired"),
        ([("past_due", NOW + timedelta(days=9))], "past_due"),
        ([("canceled", NOW + timedelta(days=9))], "canceled"),
        # A late webhook of Stripe must not lock out a user who pays.
        ([("active", NOW - timedelta(days=1))], "active"),
        (
            [("trialing", NOW + timedelta(days=9)), ("active", NOW)],
            "active",
        ),
        (
            [("canceled", NOW + timedelta(days=9)), ("trialing", NOW + timedelta(1))],
            "trialing",
        ),
        (
            [("past_due", NOW + timedelta(days=9)), ("trialing", NOW + timedelta(1))],
            "trialing",
        ),
        ([("canceled", NOW + timedelta(days=9)), ("past_due", NOW)], "past_due"),
        ([("trialing", NOW), ("past_due", NOW - timedelta(days=1))], "past_due"),
        ([("canceled", NOW), ("expired", NOW - timedelta(days=1))], "canceled"),
        ([("expired", NOW), ("canceled", NOW - timedelta(days=1))], "expired"),
        ([("trialing", NOW), ("canceled", NOW - timedelta(days=1))], "expired"),
        ([("expired", NOW), ("canceled", NOW), ("active", NOW)], "active"),
    ],
    ids=[
        "none",
        "trial",
        "late-trial",
        "expired",
        "past-due",
        "canceled",
        "active-after-its-period",
        "trial-and-active",
        "canceled-and-newer-trial",
        "past-due-and-usable-trial",
        "past-due-and-canceled",
        "past-due-and-late-trial",
        "canceled-ends-last",
        "expired-ends-last",
        "late-trial-ends-last",
        "three",
    ],
)
async def test_list_users_shows_the_subscription_status_an_admin_needs(
    admin_list_test: AdminListTest,
    subscriptions: list[tuple[str, datetime]],
    expected_status: str | None,
) -> None:
    allure.dynamic.story("API_DESIGN §5.7")

    # Arrange: another account has a paid subscription, which must not count.
    user_id = await save_listed_account(
        admin_list_test.engine, customer_number="C-700001", created_at=CREATED_AT
    )
    other_user_id = await save_listed_account(
        admin_list_test.engine,
        customer_number="C-700002",
        created_at=CREATED_AT + timedelta(days=1),
    )
    await save_subscription_of_user(
        admin_list_test.engine, other_user_id, SubscriptionStatus.ACTIVE
    )
    for subscription_status, period_end in subscriptions:
        await save_subscription_of_user(
            admin_list_test.engine,
            user_id,
            subscription_status,
            current_period_end=period_end,
        )

    # Act
    response = await admin_list_test.get(USERS_PATH, {"search": "C-70000"})

    # Assert
    assert response.status_code == 200
    assert [item["subscription_status"] for item in response.json()["items"]] == [
        "active",
        expected_status,
    ]


@pytest.mark.parametrize(
    ("status_of_greater_id", "status_of_smaller_id"),
    [("canceled", "expired"), ("expired", "canceled")],
)
async def test_list_users_shows_the_greatest_id_when_the_end_times_are_equal(
    admin_list_test: AdminListTest,
    status_of_greater_id: str,
    status_of_smaller_id: str,
) -> None:
    allure.dynamic.story("API_DESIGN §5.7")

    # Arrange
    user_id = await save_listed_account(
        admin_list_test.engine, customer_number="C-700001"
    )
    for subscription_status, subscription_id in (
        (status_of_greater_id, UUID(int=2)),
        (status_of_smaller_id, UUID(int=1)),
    ):
        await save_subscription_of_user(
            admin_list_test.engine,
            user_id,
            subscription_status,
            id=subscription_id,
            current_period_end=NOW,
        )

    # Act
    response = await admin_list_test.get(USERS_PATH, {"search": "C-700001"})

    # Assert
    assert [item["subscription_status"] for item in response.json()["items"]] == [
        status_of_greater_id
    ]


async def test_list_users_counts_transactions_and_locked_versions_of_each_user(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange: 3 transactions, 2 versions of one letter, 1 of another, a draft.
    user_id = await save_listed_account(
        admin_list_test.engine, customer_number="C-700001", created_at=CREATED_AT
    )
    other_user_id = await save_listed_account(
        admin_list_test.engine,
        customer_number="C-700002",
        created_at=CREATED_AT + timedelta(days=1),
    )
    await save_and_commit_rows(
        admin_list_test.engine,
        build_transaction(user_id, transaction_status=TransactionStatus.STARTED),
        build_transaction(user_id, transaction_status=TransactionStatus.FAILED),
        build_transaction(
            user_id,
            transaction_status=TransactionStatus.COMPLETED,
            completed_at=NOW,
        ),
        build_transaction(other_user_id),
    )
    first_letter_id = await _save_letter(admin_list_test, user_id)
    second_letter_id = await _save_letter(admin_list_test, user_id)
    await save_and_commit_rows(
        admin_list_test.engine,
        build_reply_document(first_letter_id, DocumentStatus.SENT),
        build_reply_document(first_letter_id, DocumentStatus.LOCKED, version_number=2),
        build_reply_document(first_letter_id, DocumentStatus.DRAFT),
        build_reply_document(second_letter_id, DocumentStatus.LOCKED),
    )

    # Act: before and after the first letter is deleted.
    counts = []
    for _ in range(2):
        response = await admin_list_test.get(USERS_PATH, {"search": "C-70000"})
        assert response.status_code == 200
        counts.append(
            [
                (item["transaction_count"], item["download_count"])
                for item in response.json()["items"]
            ]
        )
        async with create_session_factory(admin_list_test.engine)() as session:
            await session.execute(delete(Letter).where(Letter.id == first_letter_id))
            await session.commit()

    # Assert: the versions go with their letter, the transactions stay.
    assert counts == [[(1, 0), (3, 3)], [(1, 0), (3, 1)]]


async def test_list_users_has_each_account_once_when_the_times_are_equal(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("API_DESIGN §1.6")

    # Arrange
    emails = [f"page-{number}@example.test" for number in range(5)]
    for email in emails:
        await save_listed_account(
            admin_list_test.engine, email=email, created_at=CREATED_AT
        )
    newest = "page-newest@example.test"
    await save_listed_account(
        admin_list_test.engine, email=newest, created_at=CREATED_AT + timedelta(1)
    )

    # Act
    pages = [
        await _read_emails(
            admin_list_test, {"search": "page-", "page": page, "page_size": 2}
        )
        for page in (1, 2, 3)
    ]

    # Assert
    assert [len(page) for page in pages] == [2, 2, 2]
    assert pages[0][0] == newest
    assert sorted(str(email) for page in pages for email in page) == [*emails, newest]


async def test_list_users_writes_one_view_entry_for_each_page(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("AD-13")
    await save_listed_account(admin_list_test.engine)

    # Act: a full page, the next one, one beyond the end and an empty search.
    parameters: list[dict[str, str | int]] = [
        {"page_size": 1},
        {"page_size": 1, "page": 2},
        {"page": 50},
        {"search": "nobody@example.test"},
    ]
    entry_counts = []
    for page_parameters in parameters:
        response = await admin_list_test.get(USERS_PATH, page_parameters)
        assert response.status_code == 200
        audit_rows = await read_audit_rows(
            admin_list_test.engine, admin_list_test.admin_user_id
        )
        entry_counts.append(len(audit_rows))

    # Assert: only the name of the table, no search text and no id.
    assert entry_counts == [1, 2, 3, 4]
    assert audit_rows == [VIEW_ENTRY] * 4


async def test_list_users_gives_no_data_when_the_audit_entry_fails(
    admin_list_test: AdminListTest, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("AD-13")

    # Arrange
    await save_listed_account(admin_list_test.engine, email="rahim@example.test")
    fail_every_audit_entry(monkeypatch)

    # Act
    response = await admin_list_test.get(USERS_PATH)

    # Assert
    assert response.status_code == 500
    assert response.json().get("code") == "internal_error"
    assert "rahim@example.test" not in response.text


async def test_list_users_needs_the_same_queries_for_1_and_20_accounts(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("ARCHITECTURE §5")

    # Arrange, act: every account has a subscription, a transaction and a reply.
    statement_counts = []
    for numbers in (range(1), range(1, 20)):
        for number in numbers:
            user_id = await save_listed_account(
                admin_list_test.engine, email=f"many-{number}@example.test"
            )
            await save_subscription_of_user(
                admin_list_test.engine, user_id, SubscriptionStatus.ACTIVE
            )
            letter_id = await _save_letter(admin_list_test, user_id)
            await save_and_commit_rows(
                admin_list_test.engine,
                build_transaction(user_id),
                build_reply_document(letter_id, DocumentStatus.LOCKED),
            )
        with record_sql_statements(admin_list_test.engine, "") as statements:
            response = await admin_list_test.get(USERS_PATH, {"search": "many-"})
        assert len(response.json().get("items", [])) == numbers.stop
        statement_counts.append(len(statements))

    # Assert
    assert statement_counts[0] == statement_counts[1]
