"""API tests: a user reads the history of the own letters (API_DESIGN §4.5)."""

from datetime import date, timedelta
from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.letters.constants import LetterProcessingStatus
from app.features.transactions.models import Transaction
from tests.factories.authorities import build_authority
from tests.factories.replies import build_reply_document
from tests.support.authenticated_requests import NOW, assert_problem
from tests.support.database_rows import save_and_commit_rows
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    save_letter,
    save_letter_user,
)
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("letters")]

HISTORY_STORY = "PRD H-01"
ROUTE_STORY = "API_DESIGN §4.5"
OWNERSHIP_STORY = "API_DESIGN §2.3"

EXTRACTED_DATE = date(2026, 12, 20)
USER_DATE = date(2026, 12, 18)


async def test_list_letters_shows_exactly_the_planned_fields(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(HISTORY_STORY)

    # Arrange: a finished letter, and a newer one that nobody has read yet.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    authority_id = UUID("aaaaaaaa-0000-4000-8000-000000000001")
    await save_and_commit_rows(
        test_database_engine,
        build_authority(id=authority_id, display_name="Erfundene Behörde"),
    )
    ready_id, ready_number = await save_letter(
        test_database_engine,
        user_id,
        LetterProcessingStatus.READY,
        authority_id=authority_id,
        extracted_deadline=EXTRACTED_DATE,
        reply_needed=True,
        created_at=NOW - timedelta(days=1),
    )
    queued_id, queued_number = await save_letter(
        test_database_engine, user_id, created_at=NOW
    )

    # Act
    response = await server_error_client.get(LETTERS_ROUTE_PATH, headers=header)

    # Assert
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": str(queued_id),
                "authority": None,
                "transaction_number": queued_number,
                "processing_status": "queued",
                "effective_deadline": None,
                "reply_needed": None,
                "latest_version_number": None,
                "is_sent": False,
                "created_at": "2026-12-05T12:00:00Z",
            },
            {
                "id": str(ready_id),
                "authority": {
                    "id": str(authority_id),
                    "display_name": "Erfundene Behörde",
                },
                "transaction_number": ready_number,
                "processing_status": "ready",
                "effective_deadline": "2026-12-20",
                "reply_needed": True,
                "latest_version_number": None,
                "is_sent": False,
                "created_at": "2026-12-04T12:00:00Z",
            },
        ],
        "page": 1,
        "page_size": 20,
        "total_items": 2,
        "total_pages": 1,
    }


async def test_list_letters_puts_the_newest_first_and_then_uses_the_id(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(HISTORY_STORY)

    # Arrange: three letters of one moment, saved in another order than their
    # ids, and one older and one newer letter.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    ids = [UUID(f"{number}0000000-0000-4000-8000-000000000000") for number in range(5)]
    days_and_ids = [(2, ids[0]), (1, ids[3]), (1, ids[1]), (0, ids[4]), (1, ids[2])]
    for days, letter_id in days_and_ids:
        await save_letter(
            test_database_engine,
            user_id,
            id=letter_id,
            created_at=NOW - timedelta(days=days),
        )

    # Act: pages of 2, and one page behind the last one.
    pages = [
        (
            await server_error_client.get(
                LETTERS_ROUTE_PATH,
                params={"page": page, "page_size": 2},
                headers=header,
            )
        ).json()
        for page in (1, 2, 3, 4)
    ]

    # Assert: every letter exactly once.
    assert [[item.get("id") for item in page.get("items")] for page in pages] == [
        [str(ids[4]), str(ids[1])],
        [str(ids[2]), str(ids[3])],
        [str(ids[0])],
        [],
    ]
    assert [page.get("total_items") for page in pages] == [5, 5, 5, 5]


@pytest.mark.parametrize(
    ("extracted_deadline", "user_deadline", "effective_deadline"),
    [
        pytest.param(None, None, None, id="no-date"),
        pytest.param(EXTRACTED_DATE, None, "2026-12-20", id="only-the-ai"),
        pytest.param(None, USER_DATE, "2026-12-18", id="only-the-user"),
        pytest.param(EXTRACTED_DATE, USER_DATE, "2026-12-18", id="both"),
    ],
)
async def test_list_letters_prefers_the_deadline_of_the_user(
    extracted_deadline: date | None,
    user_deadline: date | None,
    effective_deadline: str | None,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD E-07")

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    await save_letter(
        test_database_engine,
        user_id,
        extracted_deadline=extracted_deadline,
        user_deadline=user_deadline,
    )

    # Act
    response = await server_error_client.get(LETTERS_ROUTE_PATH, headers=header)

    # Assert
    [item] = response.json().get("items")
    assert item.get("effective_deadline") == effective_deadline


async def test_list_letters_never_shows_letters_of_another_user(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OWNERSHIP_STORY)

    # Arrange: two letters of one user, one letter of the other.
    first_user_id, first_header = await save_letter_user(
        test_database_engine, signing_key
    )
    second_user_id, second_header = await save_letter_user(
        test_database_engine, signing_key
    )
    first_ids = {
        str((await save_letter(test_database_engine, first_user_id))[0])
        for _ in range(2)
    }
    second_id, _ = await save_letter(test_database_engine, second_user_id)

    # Act
    first_answer = (
        await server_error_client.get(LETTERS_ROUTE_PATH, headers=first_header)
    ).json()
    second_answer = (
        await server_error_client.get(LETTERS_ROUTE_PATH, headers=second_header)
    ).json()

    # Assert: also the number of letters says nothing about the other user.
    assert {item.get("id") for item in first_answer.get("items")} == first_ids
    assert first_answer.get("total_items") == 2
    assert [item.get("id") for item in second_answer.get("items")] == [str(second_id)]
    assert second_answer.get("total_items") == 1


async def test_list_letters_needs_the_same_number_of_queries_for_every_page(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §1.6")

    # Arrange: six letters, each with its own authority and two versions. The
    # first request writes the last activity, so it is not measured.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    for _ in range(6):
        authority = build_authority()
        await save_and_commit_rows(test_database_engine, authority)
        letter_id, _ = await save_letter(
            test_database_engine, user_id, authority_id=authority.id
        )
        await save_and_commit_rows(
            test_database_engine,
            build_reply_document(letter_id, "sent"),
            build_reply_document(letter_id, "locked", version_number=2),
        )
    await server_error_client.get(LETTERS_ROUTE_PATH, headers=header)

    # Act
    counts = []
    for page_size in (1, 6):
        with record_sql_statements(test_database_engine, "SELECT") as statements:
            response = await server_error_client.get(
                LETTERS_ROUTE_PATH, params={"page_size": page_size}, headers=header
            )
        assert len(response.json().get("items")) == page_size
        counts.append(len(statements))

    # Assert
    assert counts[0] == counts[1]


@pytest.mark.parametrize(
    ("documents", "latest_version_number", "is_sent"),
    [
        pytest.param([], None, False, id="no-reply"),
        pytest.param([("draft", None)], None, False, id="only-a-draft"),
        pytest.param([("locked", 1)], 1, False, id="one-locked"),
        pytest.param([("sent", 1)], 1, True, id="one-sent"),
        pytest.param([("sent", 1), ("draft", None)], 1, True, id="sent-and-draft"),
        pytest.param([("sent", 1), ("locked", 2)], 2, False, id="only-old-one-sent"),
        pytest.param([("locked", 1), ("sent", 2)], 2, True, id="only-new-one-sent"),
        # The number decides, not the order of saving and not the text order.
        pytest.param([("sent", 10), ("locked", 9)], 10, True, id="other-order"),
    ],
)
async def test_list_letters_shows_the_newest_version_and_whether_it_is_sent(
    documents: list[tuple[str, int | None]],
    latest_version_number: int | None,
    is_sent: bool,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(HISTORY_STORY)

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id, _ = await save_letter(test_database_engine, user_id)
    for document_status, version_number in documents:
        await save_and_commit_rows(
            test_database_engine,
            build_reply_document(
                letter_id, document_status, version_number=version_number
            ),
        )

    # Act
    response = await server_error_client.get(LETTERS_ROUTE_PATH, headers=header)

    # Assert
    [item] = response.json().get("items")
    assert item.get("latest_version_number") == latest_version_number
    assert item.get("is_sent") is is_sent


async def test_list_letters_keeps_the_versions_of_many_letters_apart(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(HISTORY_STORY)

    # Arrange: letter number n has n versions. Only the newest version of every
    # second letter is sent.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    expected_values: dict[str, tuple[int | None, bool]] = {}
    for version_count in range(8):
        letter_id, _ = await save_letter(test_database_engine, user_id)
        is_sent = version_count > 0 and version_count % 2 == 0
        for version_number in range(1, version_count + 1):
            is_newest = version_number == version_count
            await save_and_commit_rows(
                test_database_engine,
                build_reply_document(
                    letter_id,
                    "sent" if is_newest and is_sent else "locked",
                    version_number=version_number,
                ),
            )
        expected_values[str(letter_id)] = (version_count or None, is_sent)

    # Act
    response = await server_error_client.get(LETTERS_ROUTE_PATH, headers=header)

    # Assert
    values = {
        item.get("id"): (item.get("latest_version_number"), item.get("is_sent"))
        for item in response.json().get("items")
    }
    assert values == expected_values


async def test_list_letters_never_shows_versions_of_another_user(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OWNERSHIP_STORY)

    # Arrange: only the letter of the other user has a version.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    other_user_id, _ = await save_letter_user(test_database_engine, signing_key)
    letter_id, _ = await save_letter(test_database_engine, user_id)
    other_letter_id, _ = await save_letter(test_database_engine, other_user_id)
    await save_and_commit_rows(
        test_database_engine, build_reply_document(other_letter_id, "sent")
    )

    # Act
    response = await server_error_client.get(LETTERS_ROUTE_PATH, headers=header)

    # Assert
    [item] = response.json().get("items")
    assert item.get("id") == str(letter_id)
    assert item.get("latest_version_number") is None
    assert item.get("is_sent") is False


async def test_list_letters_leaves_out_a_letter_that_is_just_deleted(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD H-04")

    # Arrange: the second query of the list finds this state when another
    # request deletes the letter between the two.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    deleted_id, _ = await save_letter(test_database_engine, user_id)
    kept_id, _ = await save_letter(test_database_engine, user_id)
    async with test_database_engine.begin() as connection:
        await connection.execute(
            update(Transaction)
            .where(Transaction.letter_id == deleted_id)
            .values(letter_id=None)
        )

    # Act
    response = await server_error_client.get(LETTERS_ROUTE_PATH, headers=header)

    # Assert
    assert response.status_code == 200
    assert [item.get("id") for item in response.json().get("items")] == [str(kept_id)]


async def test_list_letters_works_for_a_read_only_account(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD B-09")

    # Arrange
    user_id, header = await save_letter_user(
        test_database_engine, signing_key, is_read_only=True
    )
    letter_id, _ = await save_letter(test_database_engine, user_id)

    # Act
    response = await server_error_client.get(LETTERS_ROUTE_PATH, headers=header)

    # Assert
    assert response.status_code == 200
    assert [item.get("id") for item in response.json().get("items")] == [str(letter_id)]


async def test_list_letters_refuses_a_stranger(
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Act
    response = await server_error_client.get(LETTERS_ROUTE_PATH)

    # Assert
    assert_problem(response, 401, "authentication_required", "Authentication required")


async def test_list_letters_is_empty_for_a_new_user(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange
    _, header = await save_letter_user(test_database_engine, signing_key)

    # Act
    response = await server_error_client.get(LETTERS_ROUTE_PATH, headers=header)

    # Assert
    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "page": 1,
        "page_size": 20,
        "total_items": 0,
        "total_pages": 0,
    }
