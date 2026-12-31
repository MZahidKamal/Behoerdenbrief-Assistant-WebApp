"""API tests: a user reads one own letter (API_DESIGN §4.5)."""

from datetime import date, timedelta
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.letters.constants import (
    AuthorityRecognitionConfidence,
    LetterErrorCode,
    LetterProcessingStatus,
    LetterProcessingStep,
)
from app.features.letters.models import Letter, LetterPage
from app.features.transactions.models import Transaction
from tests.factories.authorities import build_authority
from tests.factories.letters import build_letter_page
from tests.support.authenticated_requests import NOW, assert_problem
from tests.support.database_rows import save_and_commit_rows
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    build_page_files,
    save_letter,
    save_letter_user,
    with_upload_key,
)
from tests.support.uploaded_file_samples import JPEG_START, PNG_START

pytestmark = [allure.feature("letters")]

ROUTE_STORY = "API_DESIGN §4.5"
OWNERSHIP_STORY = "API_DESIGN §2.3"
ERROR_STORY = "API_DESIGN §3.4"

# The list of API_DESIGN §3.4, written again on purpose.
RETRYABLE_ERROR_CODES = {"invalid_llm_output", "llm_unavailable", "internal_error"}


async def test_get_letter_shows_exactly_the_planned_fields(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange: a finished letter; the user has chosen another authority. The
    # second page is saved after the third one.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    recognised_authority = build_authority(display_name="Erste Behörde")
    authority_id = UUID("aaaaaaaa-0000-4000-8000-000000000001")
    await save_and_commit_rows(
        test_database_engine,
        recognised_authority,
        build_authority(id=authority_id, display_name="Zweite Behörde"),
    )
    letter_id, transaction_number = await save_letter(
        test_database_engine,
        user_id,
        LetterProcessingStatus.READY,
        authority_id=authority_id,
        recognised_authority_id=recognised_authority.id,
        authority_recognition_confidence=AuthorityRecognitionConfidence.LOW,
        authority_changed_by_user_at=NOW,
        letter_date=date(2026, 11, 30),
        extracted_deadline=date(2026, 12, 20),
        user_deadline=date(2026, 12, 18),
        created_at=NOW - timedelta(days=1),
    )
    for page_number, content_type in ((3, "application/pdf"), (2, "image/png")):
        await save_and_commit_rows(
            test_database_engine,
            build_letter_page(
                letter_id, page_number=page_number, content_type=content_type
            ),
        )
    async with create_session_factory(test_database_engine)() as session:
        page_ids = {
            page.page_number: str(page.id)
            for page in await session.scalars(select(LetterPage))
        }

    # Act
    response = await server_error_client.get(
        f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
    )

    # Assert: no storage path, no user id, and no field without data.
    assert response.status_code == 200
    assert response.json() == {
        "id": str(letter_id),
        "authority": {"id": str(authority_id), "display_name": "Zweite Behörde"},
        "transaction_number": transaction_number,
        "processing_status": "ready",
        "processing_step": None,
        "error_code": None,
        "is_retryable": False,
        "authority_recognition_confidence": "low",
        "authority_changed_by_user_at": "2026-12-05T12:00:00Z",
        "letter_kind": "uploaded",
        "letter_date": "2026-11-30",
        "is_header_confirmed": False,
        "deadline": {
            "extracted_deadline": "2026-12-20",
            "user_deadline": "2026-12-18",
            "effective_deadline": "2026-12-18",
        },
        "pages": [
            {"id": page_ids[1], "page_number": 1, "content_type": "image/jpeg"},
            {"id": page_ids[2], "page_number": 2, "content_type": "image/png"},
            {"id": page_ids[3], "page_number": 3, "content_type": "application/pdf"},
        ],
        "explanation_chat": {
            "user_messages_used": 0,
            "user_message_limit": 9,
            "is_usage_limit_reached": False,
            "messages": [],
        },
        "created_at": "2026-12-04T12:00:00Z",
    }


async def test_get_letter_returns_the_same_answer_as_the_upload(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange
    _, header = await save_letter_user(test_database_engine, signing_key)
    upload_response = await server_error_client.post(
        LETTERS_ROUTE_PATH,
        files=build_page_files(JPEG_START, PNG_START),
        headers=with_upload_key(header),
    )

    # Act
    response = await server_error_client.get(
        f"{LETTERS_ROUTE_PATH}/{upload_response.json().get('id')}", headers=header
    )

    # Assert
    assert upload_response.status_code == 202
    assert response.status_code == 200
    assert response.json() == upload_response.json()


async def test_get_letter_hides_letters_that_the_user_does_not_have(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OWNERSHIP_STORY)

    # Arrange: a letter of another user, a deleted one and an unknown id.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    other_user_id, other_header = await save_letter_user(
        test_database_engine, signing_key
    )
    foreign_id, _ = await save_letter(test_database_engine, other_user_id)
    deleted_id, _ = await save_letter(test_database_engine, user_id)
    async with test_database_engine.begin() as connection:
        await connection.execute(delete(Letter).where(Letter.id == deleted_id))

    # Act
    responses = [
        await server_error_client.get(
            f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
        )
        for letter_id in (foreign_id, deleted_id, uuid4())
    ]
    owner_response = await server_error_client.get(
        f"{LETTERS_ROUTE_PATH}/{foreign_id}", headers=other_header
    )

    # Assert: the answers differ only in the address of the request.
    for response in responses:
        assert_problem(response, 404, "not_found", "Letter not found")
    bodies = [response.json() for response in responses]
    for body in bodies:
        body.pop("instance", None)
    assert bodies[0] == bodies[1] == bodies[2]
    assert owner_response.status_code == 200


async def test_get_letter_is_not_found_when_it_is_just_deleted(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD H-04")

    # Arrange: the second query finds this state when another request deletes
    # the letter between the two.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id, _ = await save_letter(test_database_engine, user_id)
    async with test_database_engine.begin() as connection:
        await connection.execute(update(Transaction).values(letter_id=None))

    # Act
    response = await server_error_client.get(
        f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
    )

    # Assert
    assert_problem(response, 404, "not_found", "Letter not found")


@pytest.mark.parametrize(
    ("processing_status", "visible_step"),
    [
        pytest.param(LetterProcessingStatus.QUEUED, None, id="queued"),
        pytest.param(LetterProcessingStatus.PROCESSING, "reading", id="processing"),
        pytest.param(LetterProcessingStatus.READY, None, id="ready"),
        pytest.param(LetterProcessingStatus.FAILED, None, id="failed"),
    ],
)
async def test_get_letter_shows_the_step_only_while_it_is_processing(
    processing_status: str,
    visible_step: str | None,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("MEMORY D-222")

    # Arrange: the row keeps its last step in every status.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    authority = build_authority()
    await save_and_commit_rows(test_database_engine, authority)
    letter_id, _ = await save_letter(
        test_database_engine,
        user_id,
        processing_status,
        authority_id=authority.id,
        processing_step=LetterProcessingStep.READING,
    )

    # Act
    response = await server_error_client.get(
        f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
    )

    # Assert
    assert response.json().get("processing_status") == processing_status
    assert response.json().get("processing_step", "missing") == visible_step


@pytest.mark.parametrize("error_code", list(LetterErrorCode))
async def test_get_letter_says_which_errors_the_user_can_retry(
    error_code: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id, _ = await save_letter(
        test_database_engine,
        user_id,
        LetterProcessingStatus.FAILED,
        error_code=error_code,
    )

    # Act
    response = await server_error_client.get(
        f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
    )

    # Assert
    assert response.json().get("error_code") == error_code
    is_retryable = error_code in RETRYABLE_ERROR_CODES
    assert response.json().get("is_retryable") == is_retryable


async def test_get_letter_works_for_a_read_only_account(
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
    response = await server_error_client.get(
        f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
    )

    # Assert
    assert response.status_code == 200
    assert response.json().get("id") == str(letter_id)


async def test_get_letter_refuses_a_stranger(
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    # Act
    response = await server_error_client.get(f"{LETTERS_ROUTE_PATH}/{uuid4()}")

    # Assert
    assert_problem(response, 401, "authentication_required", "Authentication required")
