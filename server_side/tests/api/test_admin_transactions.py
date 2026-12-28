"""API tests: `GET /api/v1/admin/transactions` (T-325, API_DESIGN §5.6).

The rules of the period are tested in `test_admin_list_periods.py`, the access
in `test_admin_overviews_access.py`.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import allure
import pytest

from app.features.transactions.constants import TransactionStatus
from tests.factories.authorities import build_authority
from tests.factories.letters import build_letter
from tests.factories.transactions import build_token_usage, build_transaction
from tests.support.admin_lists import TRANSACTIONS_PATH, AdminListTest
from tests.support.admin_requests import read_audit_rows
from tests.support.database_rows import save_and_commit_rows
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("admin")]

STORY = "AD-06"
STARTED_AT = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)


async def _save_transaction(
    list_test: AdminListTest,
    number: int,
    *,
    authority_id: UUID | None = None,
    started_at: datetime = STARTED_AT,
    token_rows: tuple[tuple[int, int, bool], ...] = (),
) -> str:
    # One transaction of the admin account with its token rows: input tokens,
    # output tokens and whether the counts are complete.
    transaction_id = uuid4()
    transaction_number = f"TX-2026-{number:06d}"
    await save_and_commit_rows(
        list_test.engine,
        build_transaction(
            list_test.admin_user_id,
            id=transaction_id,
            transaction_number=transaction_number,
            authority_id=authority_id,
            started_at=started_at,
        ),
    )
    await save_and_commit_rows(
        list_test.engine,
        *[
            build_token_usage(
                transaction_id,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                token_counts_complete=is_complete,
            )
            for input_tokens, output_tokens, is_complete in token_rows
        ],
    )
    return transaction_number


async def _save_authority(list_test: AdminListTest, display_name: str) -> UUID:
    authority_id = uuid4()
    await save_and_commit_rows(
        list_test.engine, build_authority(id=authority_id, display_name=display_name)
    )
    return authority_id


async def _read_numbers(
    list_test: AdminListTest, parameters: dict[str, str | int]
) -> list[str]:
    response = await list_test.get(TRANSACTIONS_PATH, parameters)
    assert response.status_code == 200
    return [item["transaction_number"] for item in response.json()["items"]]


async def test_list_transactions_returns_exactly_the_documented_fields(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange: a finished transaction that still has its letter.
    authority_id = await _save_authority(admin_list_test, "Erfundene Kasse")
    letter_id = uuid4()
    transaction_id = uuid4()
    await save_and_commit_rows(
        admin_list_test.engine,
        build_letter(admin_list_test.admin_user_id, id=letter_id),
    )
    await save_and_commit_rows(
        admin_list_test.engine,
        build_transaction(
            admin_list_test.admin_user_id,
            id=transaction_id,
            transaction_number="TX-2026-000123",
            authority_id=authority_id,
            letter_id=letter_id,
            transaction_status=TransactionStatus.COMPLETED,
            started_at=STARTED_AT,
            completed_at=STARTED_AT + timedelta(hours=1),
        ),
    )
    await save_and_commit_rows(
        admin_list_test.engine,
        build_token_usage(transaction_id, input_tokens=1000, output_tokens=200),
        build_token_usage(transaction_id, input_tokens=50, output_tokens=7),
    )

    # Act
    response = await admin_list_test.get(TRANSACTIONS_PATH)

    # Assert: no user, no letter and no other field.
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "transaction_number": "TX-2026-000123",
                "authority": {
                    "id": str(authority_id),
                    "display_name": "Erfundene Kasse",
                },
                "transaction_status": "completed",
                "input_tokens": 1050,
                "output_tokens": 207,
                "token_counts_complete": True,
                "started_at": "2026-11-10T09:00:00Z",
                "completed_at": "2026-11-10T10:00:00Z",
            }
        ],
        "page": 1,
        "page_size": 20,
        "total_items": 1,
        "total_pages": 1,
    }
    assert str(letter_id) not in response.text
    assert str(admin_list_test.admin_user_id) not in response.text


@pytest.mark.parametrize(
    ("token_rows", "expected_sums"),
    [
        ((), (0, 0, True)),
        (((10, 1, True), (20, 2, True)), (30, 3, True)),
        (((10, 1, True), (0, 0, False), (20, 2, True)), (30, 3, False)),
        (((5, 5, False),), (5, 5, False)),
    ],
    ids=["no-row", "all-complete", "one-incomplete", "only-incomplete"],
)
async def test_list_transactions_tells_whether_the_token_counts_are_complete(
    admin_list_test: AdminListTest,
    token_rows: tuple[tuple[int, int, bool], ...],
    expected_sums: tuple[int, int, bool],
) -> None:
    allure.dynamic.story("MEMORY D-343")

    # Arrange: a second transaction, whose rows must not change the first one.
    await _save_transaction(admin_list_test, 1, token_rows=token_rows)
    await _save_transaction(
        admin_list_test,
        2,
        started_at=STARTED_AT + timedelta(days=1),
        token_rows=((7000, 7000, not expected_sums[2]),),
    )

    # Act
    response = await admin_list_test.get(TRANSACTIONS_PATH)

    # Assert
    items = {
        item["transaction_number"]: (
            item["input_tokens"],
            item["output_tokens"],
            item.get("token_counts_complete"),
        )
        for item in response.json().get("items", [])
    }
    assert items == {
        "TX-2026-000001": expected_sums,
        "TX-2026-000002": (7000, 7000, not expected_sums[2]),
    }


async def test_list_transactions_has_no_authority_when_none_was_recognised(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story(STORY)
    await _save_transaction(admin_list_test, 1)

    response = await admin_list_test.get(TRANSACTIONS_PATH)

    assert response.status_code == 200
    [item] = response.json()["items"]
    assert item["authority"] is None
    assert item["completed_at"] is None


async def test_list_transactions_combines_the_authority_and_the_period(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange: two authorities, each with a transaction in November and one in
    # December, and one transaction without an authority.
    first_id = await _save_authority(admin_list_test, "Erste Kasse")
    second_id = await _save_authority(admin_list_test, "Zweite Kasse")
    december = STARTED_AT + timedelta(days=30)
    first_november = await _save_transaction(admin_list_test, 1, authority_id=first_id)
    first_december = await _save_transaction(
        admin_list_test, 2, authority_id=first_id, started_at=december
    )
    await _save_transaction(admin_list_test, 3, authority_id=second_id)
    await _save_transaction(
        admin_list_test, 4, authority_id=second_id, started_at=december
    )
    await _save_transaction(admin_list_test, 5)
    authority: dict[str, str | int] = {"authority_id": str(first_id)}
    november: dict[str, str | int] = {"from": "2026-11-01", "to": "2026-11-30"}

    # Act
    of_authority = await _read_numbers(admin_list_test, authority)
    of_both = await _read_numbers(admin_list_test, authority | november)
    of_unknown_authority = await _read_numbers(
        admin_list_test, {"authority_id": str(uuid4())}
    )

    # Assert
    assert of_authority == [first_december, first_november]
    assert of_both == [first_november]
    assert of_unknown_authority == []


async def test_list_transactions_has_each_row_once_when_the_times_are_equal(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("API_DESIGN §1.6")

    # Arrange: the newest one is last in the database, the others are equal.
    numbers = [await _save_transaction(admin_list_test, number) for number in range(6)]
    newest = await _save_transaction(
        admin_list_test, 99, started_at=STARTED_AT + timedelta(seconds=1)
    )

    # Act
    pages = [
        await _read_numbers(admin_list_test, {"page": page, "page_size": 2})
        for page in (1, 2, 3, 4)
    ]

    # Assert
    assert [len(page) for page in pages] == [2, 2, 2, 1]
    assert pages[0][0] == newest
    assert sorted(number for page in pages for number in page) == [*numbers, newest]


async def test_list_transactions_reads_no_items_when_page_is_beyond_the_end(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("API_DESIGN §1.6")
    await _save_transaction(admin_list_test, 1)

    # Act: a page number that Postgres could not use as an offset.
    with record_sql_statements(admin_list_test.engine, "OFFSET") as page_statements:
        response = await admin_list_test.get(
            TRANSACTIONS_PATH, {"page": 10**30, "page_size": 100}
        )

    # Assert
    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total_items"] == 1
    assert response.json()["total_pages"] == 1
    assert page_statements == []


async def test_list_transactions_is_empty_and_writes_no_audit_entry(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("API_DESIGN §5")

    response = await admin_list_test.get(TRANSACTIONS_PATH)

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "page": 1,
        "page_size": 20,
        "total_items": 0,
        "total_pages": 0,
    }
    assert (
        await read_audit_rows(admin_list_test.engine, admin_list_test.admin_user_id)
        == []
    )


async def test_list_transactions_needs_the_same_queries_for_1_and_20_rows(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("ARCHITECTURE §5")

    # Arrange, act: each transaction has its own authority and a token row.
    statement_counts = []
    for numbers in (range(1), range(1, 20)):
        for number in numbers:
            authority_id = await _save_authority(admin_list_test, f"Kasse {number}")
            await _save_transaction(
                admin_list_test,
                number,
                authority_id=authority_id,
                token_rows=((1, 1, True),),
            )
        with record_sql_statements(admin_list_test.engine, "") as statements:
            response = await admin_list_test.get(TRANSACTIONS_PATH)
        assert len(response.json().get("items", [])) == numbers.stop
        statement_counts.append(len(statements))

    # Assert
    assert statement_counts[0] == statement_counts[1]
