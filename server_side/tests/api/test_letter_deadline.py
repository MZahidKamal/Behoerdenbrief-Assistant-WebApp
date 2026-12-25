"""API tests: `PATCH /api/v1/letters/{letter_id}`, the deadline (API_DESIGN §4.5)."""

import asyncio
from datetime import date
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.letters.constants import LetterProcessingStatus
from app.features.letters.models import Letter
from tests.factories.authorities import build_authority
from tests.support.authenticated_requests import assert_problem
from tests.support.database_rows import save_and_commit_rows
from tests.support.knowledge_requests import wait_until_a_statement_waits
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    save_letter,
    save_letter_user,
)
from tests.support.problem_details import read_field_errors, read_problem_code

pytestmark = [allure.feature("letters")]

DEADLINE_STORY = "PRD E-07"
OWNERSHIP_STORY = "API_DESIGN §2.3"

AI_DATE = date(2026, 12, 20)
OLD_USER_DATE = date(2026, 12, 15)


async def _save_letter_with_dates(
    engine: AsyncEngine,
    user_id: UUID,
    processing_status: str = LetterProcessingStatus.READY,
) -> UUID:
    # A letter with a date of the AI and an older date of the user.
    authority_id = uuid4()
    await save_and_commit_rows(engine, build_authority(id=authority_id))
    letter_id, _ = await save_letter(
        engine,
        user_id,
        processing_status,
        authority_id=authority_id,
        extracted_deadline=AI_DATE,
        user_deadline=OLD_USER_DATE,
    )
    return letter_id


async def _read_dates(
    engine: AsyncEngine, letter_id: UUID
) -> tuple[date | None, date | None]:
    # The date of the AI and the date of the user, as the database has them.
    async with create_session_factory(engine)() as session:
        letter = await session.get_one(Letter, letter_id)
        return letter.extracted_deadline, letter.user_deadline


@pytest.mark.parametrize(
    ("body", "user_date", "valid_date"),
    [
        ({"user_deadline": "2026-12-24"}, "2026-12-24", "2026-12-24"),
        # The user can correct an old letter.
        ({"user_deadline": "2025-01-31"}, "2025-01-31", "2025-01-31"),
        ({"user_deadline": "2000-01-01"}, "2000-01-01", "2000-01-01"),
        ({"user_deadline": "2100-12-31"}, "2100-12-31", "2100-12-31"),
        ({"user_deadline": None}, None, "2026-12-20"),
        ({}, "2026-12-15", "2026-12-15"),
    ],
    ids=["later", "in_the_past", "earliest", "latest", "null", "empty_body"],
)
async def test_update_letter_changes_only_the_date_of_the_user(
    body: dict[str, str | None],
    user_date: str | None,
    valid_date: str,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(DEADLINE_STORY)

    # Arrange: a read-only user may do this too. The second letter must stay.
    user_id, header = await save_letter_user(
        test_database_engine, signing_key, is_read_only=True
    )
    letter_id = await _save_letter_with_dates(test_database_engine, user_id)
    second_letter_id = await _save_letter_with_dates(test_database_engine, user_id)
    path = f"{LETTERS_ROUTE_PATH}/{letter_id}"

    # Act
    response = await access_level_client.patch(path, json=body, headers=header)

    # Assert: the answer is the whole letter, the same as in GET.
    assert response.status_code == 200
    assert response.json().get("deadline") == {
        "extracted_deadline": "2026-12-20",
        "user_deadline": user_date,
        "effective_deadline": valid_date,
    }
    saved_letter = await access_level_client.get(path, headers=header)
    assert response.json() == saved_letter.json()
    second_dates = await _read_dates(test_database_engine, second_letter_id)
    assert second_dates == (AI_DATE, OLD_USER_DATE)


@pytest.mark.parametrize(
    ("body", "expected_field_errors"),
    [
        ({"user_deadline": "1999-12-31"}, [("/user_deadline", "out_of_range")]),
        ({"user_deadline": "2101-01-01"}, [("/user_deadline", "out_of_range")]),
        ({"user_deadline": "2026-02-30"}, [("/user_deadline", "invalid_format")]),
        ({"user_deadline": "24.12.2026"}, [("/user_deadline", "invalid_format")]),
        ({"user_deadline": 1798070400}, [("/user_deadline", "invalid_format")]),
        ({"user_deadline": ""}, [("/user_deadline", "invalid_format")]),
        (
            {"user_deadline": "2026-12-24", "extracted_deadline": "2026-12-24"},
            [("/extracted_deadline", "invalid_format")],
        ),
    ],
    ids=["too_early", "too_late", "no_day", "german", "number", "empty", "unknown"],
)
async def test_update_letter_returns_422_when_the_body_is_wrong(
    body: dict[str, object],
    expected_field_errors: list[tuple[str, str]],
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §3.3")

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id = await _save_letter_with_dates(test_database_engine, user_id)

    # Act
    response = await access_level_client.patch(
        f"{LETTERS_ROUTE_PATH}/{letter_id}", json=body, headers=header
    )

    # Assert
    assert response.status_code == 422
    assert read_problem_code(response) == "validation_failed"
    assert read_field_errors(response) == expected_field_errors
    dates = await _read_dates(test_database_engine, letter_id)
    assert dates == (AI_DATE, OLD_USER_DATE)


@pytest.mark.parametrize("processing_status", ["queued", "processing", "failed"])
async def test_update_letter_returns_409_when_the_letter_is_not_ready(
    processing_status: str,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(DEADLINE_STORY)

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id = await _save_letter_with_dates(
        test_database_engine, user_id, processing_status
    )

    # Act
    response = await access_level_client.patch(
        f"{LETTERS_ROUTE_PATH}/{letter_id}",
        json={"user_deadline": "2026-12-24"},
        headers=header,
    )

    # Assert
    assert response.status_code == 409
    assert read_problem_code(response) == "invalid_state"
    detail = f"The letter is in the state {processing_status}."
    assert response.json().get("detail") == detail
    dates = await _read_dates(test_database_engine, letter_id)
    assert dates == (AI_DATE, OLD_USER_DATE)


async def test_update_letter_returns_404_for_a_letter_of_another_user(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OWNERSHIP_STORY)

    # Arrange
    _, header = await save_letter_user(test_database_engine, signing_key)
    other_user_id, _ = await save_letter_user(test_database_engine, signing_key)
    foreign_letter_id = await _save_letter_with_dates(
        test_database_engine, other_user_id
    )

    # Act: a foreign letter and an unknown one, each also with an empty body.
    responses = [
        await access_level_client.patch(
            f"{LETTERS_ROUTE_PATH}/{letter_id}", json=body, headers=header
        )
        for letter_id in (foreign_letter_id, uuid4())
        for body in ({"user_deadline": "2026-12-24"}, {})
    ]

    # Assert
    for response in responses:
        assert_problem(response, 404, "not_found", "Letter not found")
    dates = await _read_dates(test_database_engine, foreign_letter_id)
    assert dates == (AI_DATE, OLD_USER_DATE)


async def test_update_letter_never_writes_while_the_work_starts_again(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(DEADLINE_STORY)

    # Arrange: another connection has set the letter to `processing`, but has
    # not saved it yet. So the letter still looks ready.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id = await _save_letter_with_dates(test_database_engine, user_id)
    async with create_session_factory(test_database_engine)() as session:
        await session.execute(
            update(Letter).values(processing_status=LetterProcessingStatus.PROCESSING)
        )

        # Act: the change of the user waits for the other one.
        request = asyncio.create_task(
            access_level_client.patch(
                f"{LETTERS_ROUTE_PATH}/{letter_id}",
                json={"user_deadline": "2026-12-24"},
                headers=header,
            )
        )
        await wait_until_a_statement_waits(test_database_engine)
        await session.commit()
    response = await request

    # Assert
    assert response.status_code == 409
    async with create_session_factory(test_database_engine)() as session:
        saved_date = await session.scalar(select(Letter.user_deadline))
    assert saved_date == OLD_USER_DATE


async def test_update_letter_returns_401_without_a_login(
    access_level_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    response = await access_level_client.patch(
        f"{LETTERS_ROUTE_PATH}/{uuid4()}", json={}
    )

    assert response.status_code == 401
