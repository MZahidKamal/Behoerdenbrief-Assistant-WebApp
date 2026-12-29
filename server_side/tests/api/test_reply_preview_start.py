"""API tests: a user starts the preview of a reply (API_DESIGN §4.6, T-252)."""

import asyncio
import logging
from dataclasses import replace
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.core.rate_limit import RateLimit
from app.features.letters.constants import LetterKind, LetterProcessingStatus
from app.features.letters.models import Letter
from app.features.replies.constants import (
    CREATE_REPLY_PREVIEW_TASK_NAME,
    GenerationStatus,
    ReplyPreviewErrorCode,
)
from app.features.replies.models import ReplyPreview
from app.features.replies.reply_preview_start_service import (
    request_reply_preview,
    start_reply_preview,
)
from app.features.transactions.constants import TokenUsageOperationType
from app.features.transactions.models import Transaction
from tests.factories.replies import build_reply_preview
from tests.support.authenticated_requests import assert_problem
from tests.support.database_rows import save_and_commit_rows
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    save_letter,
    save_letter_user,
    save_ready_letter,
)
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.reply_chat_requests import (
    TEST_LETTER_USAGE_LIMIT,
    assert_invalid_state,
    request_preview,
    save_used_tokens,
    send_question,
)
from tests.support.sessions_at_once import run_second_while_first_is_open
from tests.support.single_connection_pool import use_one_database_connection

pytestmark = [allure.feature("replies")]

ROUTE_STORY = "API_DESIGN §4.6"
RACE_STORY = "MEMORY D-336"
USAGE_STORY = "MEMORY D-349"
LIMIT = TEST_LETTER_USAGE_LIMIT.max_units
# What one call without complete counts has used at least.
UNCLEAR_UNITS = TEST_LETTER_USAGE_LIMIT.assumed_units_per_unclear_call

# Written out here, so a wrong sentence in the app fails a test.
REASON_NO_TEXT = "A letter without a text has no preview."
REASON_NOT_FAILED = "The preview is already there or being written."


@pytest.fixture(autouse=True)
def _use_test_state(access_level_application: FastAPI) -> None:
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    access_level_application.state.letter_usage_limit = TEST_LETTER_USAGE_LIMIT


async def _save_letter_without_preview(
    engine: AsyncEngine, signing_key: ec.EllipticCurvePrivateKey
) -> tuple[UUID, dict[str, str], UUID]:
    user_id, header = await save_letter_user(engine, signing_key)
    return user_id, header, await save_ready_letter(engine, user_id)


async def _save_failed_preview(
    engine: AsyncEngine, letter_id: UUID, **column_values: object
) -> UUID:
    preview_id = uuid4()
    await save_and_commit_rows(
        engine,
        build_reply_preview(
            letter_id,
            GenerationStatus.FAILED,
            **({"id": preview_id} | column_values),
        ),
    )
    return preview_id


async def _list_previews(engine: AsyncEngine) -> list[tuple[str, str | None, int]]:
    async with create_session_factory(engine)() as session:
        previews = await session.scalars(select(ReplyPreview))
        return [
            (preview.generation_status, preview.error_code, preview.work_start_count)
            for preview in previews
        ]


async def _read_preview_id(engine: AsyncEngine) -> UUID:
    async with create_session_factory(engine)() as session:
        return (await session.scalars(select(ReplyPreview.id))).one()


def _assert_limit_reached(response: httpx.Response) -> None:
    assert_problem(
        response, 403, "letter_usage_limit_reached", "Letter usage limit reached"
    )


# --- A start that is accepted ---


async def test_first_preview_waits_for_the_worker(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await _save_letter_without_preview(engine, signing_key)

    response = await request_preview(server_error_client, letter_id, header)

    assert response.status_code == 202
    assert await _list_previews(engine) == [("queued", None, 0)]
    preview_id = await _read_preview_id(engine)
    assert task_sender.sent_tasks == [(CREATE_REPLY_PREVIEW_TASK_NAME, preview_id)]
    later_response = await server_error_client.get(
        f"{LETTERS_ROUTE_PATH}/{letter_id}/reply", headers=header
    )
    assert response.json() == later_response.json()
    preview = response.json().get("preview")
    assert preview.get("generation_status") == "queued"
    assert preview.get("preview_text") is None


@pytest.mark.parametrize("error_code", list(ReplyPreviewErrorCode))
async def test_failed_preview_waits_again_in_the_same_row(
    error_code: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await _save_letter_without_preview(engine, signing_key)
    preview_id = await _save_failed_preview(
        engine, letter_id, error_code=error_code, work_start_count=6
    )

    response = await request_preview(server_error_client, letter_id, header)

    assert response.status_code == 202
    assert await _list_previews(engine) == [("queued", None, 0)]
    assert await _read_preview_id(engine) == preview_id
    assert task_sender.sent_tasks == [(CREATE_REPLY_PREVIEW_TASK_NAME, preview_id)]


async def test_preview_start_needs_only_one_database_connection(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await _save_letter_without_preview(engine, signing_key)

    async with use_one_database_connection(access_level_application, engine):
        response = await request_preview(server_error_client, letter_id, header)

    assert response.status_code == 202


async def test_task_is_never_sent_without_a_commit(
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.9")
    engine = test_database_engine
    _, _, letter_id = await _save_letter_without_preview(engine, signing_key)
    task_sender = RecordedTaskSender()

    # The function that `process_letter` will use too.
    async with create_session_factory(engine)() as session:
        await start_reply_preview(session, letter_id=letter_id, task_sender=task_sender)
        assert task_sender.sent_tasks == []
        await session.rollback()

    assert task_sender.sent_tasks == []
    assert await _list_previews(engine) == []


# --- Who can start it ---


async def test_letter_of_another_user_gets_no_preview(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("API_DESIGN §2.3")
    engine = test_database_engine
    _, header, _ = await _save_letter_without_preview(engine, signing_key)
    _, _, foreign_id = await _save_letter_without_preview(engine, signing_key)
    _, _, other_foreign_id = await _save_letter_without_preview(engine, signing_key)
    await _save_failed_preview(engine, other_foreign_id)

    responses = [
        await request_preview(server_error_client, letter_id, header)
        for letter_id in (foreign_id, other_foreign_id, uuid4())
    ]

    for response in responses:
        assert_problem(response, 404, "not_found", "Letter not found")
    assert await _list_previews(engine) == [("failed", "internal_error", 0)]
    assert task_sender.sent_tasks == []


async def test_deleted_letter_gets_no_preview(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §2.3")
    engine = test_database_engine
    _, header, letter_id = await _save_letter_without_preview(engine, signing_key)
    async with engine.begin() as connection:
        await connection.execute(delete(Letter).where(Letter.id == letter_id))

    response = await request_preview(server_error_client, letter_id, header)

    assert_problem(response, 404, "not_found", "Letter not found")


async def test_read_only_account_gets_no_preview(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("PRD B-09")
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key, is_read_only=True)
    letter_id = await save_ready_letter(engine, user_id)

    response = await request_preview(server_error_client, letter_id, header)

    assert response.status_code == 403
    assert response.json().get("code") == "account_read_only"
    assert await _list_previews(engine) == []
    assert task_sender.sent_tasks == []


async def test_preview_start_returns_401_without_a_login(
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    response = await request_preview(server_error_client, uuid4(), {})

    assert_problem(response, 401, "authentication_required", "Authentication required")


async def test_preview_start_returns_422_for_an_id_in_a_wrong_form(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")
    _, header = await save_letter_user(test_database_engine, signing_key)

    response = await request_preview(server_error_client, "keine-id", header)

    assert response.status_code == 422


async def test_preview_and_question_share_one_rate_limit(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("SECURITY §11")
    access_level_application.state.rate_limit_groups = replace(
        access_level_application.state.rate_limit_groups,
        chat=RateLimit(
            name="chat",
            limit=1,
            window_seconds=60,
            allow_requests_when_store_unavailable=False,
        ),
    )
    engine = test_database_engine
    _, header, letter_id = await _save_letter_without_preview(engine, signing_key)
    await send_question(server_error_client, letter_id, header, "")

    response = await request_preview(server_error_client, letter_id, header)

    assert response.status_code == 429
    assert response.json().get("code") == "rate_limited"
    assert await _list_previews(engine) == []


# --- The state of the letter and of the preview ---


@pytest.mark.parametrize(
    "processing_status",
    [
        LetterProcessingStatus.QUEUED,
        LetterProcessingStatus.PROCESSING,
        LetterProcessingStatus.FAILED,
    ],
)
async def test_letter_that_is_not_ready_gets_no_preview(
    processing_status: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id, _ = await save_letter(engine, user_id, processing_status)

    response = await request_preview(server_error_client, letter_id, header)

    assert response.status_code == 409
    assert response.json().get("code") == "invalid_state"
    # The state is the reason, also when the letter has no text yet.
    assert response.json().get("detail") != REASON_NO_TEXT
    assert await _list_previews(engine) == []
    assert task_sender.sent_tasks == []


async def test_composed_letter_without_a_text_gets_no_preview(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await _save_letter_without_preview(engine, signing_key)
    async with engine.begin() as connection:
        await connection.execute(
            update(Letter).values(
                letter_kind=LetterKind.COMPOSED,
                extracted_text_encrypted=None,
                letter_date=None,
            )
        )

    response = await request_preview(server_error_client, letter_id, header)

    assert_invalid_state(response, REASON_NO_TEXT)
    assert await _list_previews(engine) == []
    assert task_sender.sent_tasks == []


@pytest.mark.parametrize(
    "generation_status",
    [GenerationStatus.QUEUED, GenerationStatus.PROCESSING, GenerationStatus.READY],
)
async def test_preview_that_is_not_failed_is_never_started_again(
    generation_status: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await _save_letter_without_preview(engine, signing_key)
    await save_and_commit_rows(
        engine, build_reply_preview(letter_id, generation_status, work_start_count=1)
    )
    # Also at the limit, the state is the reason.
    await save_used_tokens(
        engine,
        letter_id,
        LIMIT,
        operation_type=TokenUsageOperationType.REPLY_PREVIEW,
    )

    response = await request_preview(server_error_client, letter_id, header)

    assert_invalid_state(response, REASON_NOT_FAILED)
    assert await _list_previews(engine) == [(generation_status, None, 1)]
    assert task_sender.sent_tasks == []


async def test_letter_without_a_transaction_gets_no_preview(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("MEMORY D-333")
    engine = test_database_engine
    _, header, letter_id = await _save_letter_without_preview(engine, signing_key)
    async with engine.begin() as connection:
        await connection.execute(update(Transaction).values(letter_id=None))

    response = await request_preview(server_error_client, letter_id, header)

    assert response.status_code == 500
    assert await _list_previews(engine) == []
    assert task_sender.sent_tasks == []


# --- The usage limit of a new try ---


@pytest.mark.parametrize("used_units", [LIMIT, LIMIT + 1])
async def test_new_try_at_the_limit_of_the_preview_is_refused(
    used_units: int,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, header, letter_id = await _save_letter_without_preview(engine, signing_key)
    await _save_failed_preview(engine, letter_id, work_start_count=4)
    await save_used_tokens(
        engine,
        letter_id,
        used_units - 1,
        1,
        operation_type=TokenUsageOperationType.REPLY_PREVIEW,
    )

    with caplog.at_level(logging.DEBUG, logger="app"):
        response = await request_preview(server_error_client, letter_id, header)

    _assert_limit_reached(response)
    assert await _list_previews(engine) == [("failed", "internal_error", 4)]
    assert task_sender.sent_tasks == []

    # No number tells the user how much is used or allowed.
    logged_values = " ".join(str(vars(record)) for record in caplog.records)
    for number in (used_units, used_units - 1, LIMIT):
        assert str(number) not in response.text
        assert str(number) not in logged_values


async def test_new_try_one_unit_below_the_limit_is_accepted(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, header, letter_id = await _save_letter_without_preview(engine, signing_key)
    await _save_failed_preview(engine, letter_id)
    await save_used_tokens(
        engine,
        letter_id,
        LIMIT - 1,
        operation_type=TokenUsageOperationType.REPLY_PREVIEW,
    )

    response = await request_preview(server_error_client, letter_id, header)

    assert response.status_code == 202


# A call that was stopped gives no count. It counts with the assumed units.
@pytest.mark.parametrize(
    ("other_units", "expected_status"),
    [(LIMIT - UNCLEAR_UNITS, 403), (LIMIT - UNCLEAR_UNITS - 1, 202)],
)
async def test_unclear_call_of_the_preview_counts_with_the_assumed_units(
    other_units: int,
    expected_status: int,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, header, letter_id = await _save_letter_without_preview(engine, signing_key)
    await _save_failed_preview(engine, letter_id)
    operation_type = TokenUsageOperationType.REPLY_PREVIEW
    await save_used_tokens(
        engine, letter_id, other_units, operation_type=operation_type
    )
    await save_used_tokens(
        engine,
        letter_id,
        0,
        operation_type=operation_type,
        token_counts_complete=False,
    )

    response = await request_preview(server_error_client, letter_id, header)

    assert response.status_code == expected_status


@pytest.mark.parametrize(
    "operation_type",
    [
        TokenUsageOperationType.EXPLANATION,
        TokenUsageOperationType.CHAT_ANSWER,
        TokenUsageOperationType.GERMAN_LETTER,
        TokenUsageOperationType.RETRIEVAL_QUERY,
    ],
)
async def test_other_steps_never_block_a_new_try(
    operation_type: TokenUsageOperationType,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, header, letter_id = await _save_letter_without_preview(engine, signing_key)
    await _save_failed_preview(engine, letter_id)
    tool_round = (
        {"tool_round_number": 1}
        if operation_type == TokenUsageOperationType.CHAT_ANSWER
        else {}
    )
    await save_used_tokens(
        engine, letter_id, LIMIT, operation_type=operation_type, **tool_round
    )

    response = await request_preview(server_error_client, letter_id, header)

    # The chats are closed, and the preview is not.
    assert response.status_code == 202
    assert response.json().get("chat").get("is_usage_limit_reached") is True


async def test_first_preview_never_asks_for_the_limit(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, header, letter_id = await _save_letter_without_preview(engine, signing_key)
    # For example the preview of an earlier authority.
    await save_used_tokens(
        engine,
        letter_id,
        LIMIT + 1,
        operation_type=TokenUsageOperationType.REPLY_PREVIEW,
    )

    response = await request_preview(server_error_client, letter_id, header)

    assert response.status_code == 202


async def test_previews_of_other_letters_do_not_use_up_the_limit(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    user_id, header, letter_id = await _save_letter_without_preview(engine, signing_key)
    await _save_failed_preview(engine, letter_id)
    other_letter_id = await save_ready_letter(engine, user_id)
    await save_used_tokens(
        engine,
        other_letter_id,
        LIMIT,
        operation_type=TokenUsageOperationType.REPLY_PREVIEW,
    )

    response = await request_preview(server_error_client, letter_id, header)

    assert response.status_code == 202


# --- Two requests at the same moment ---


@pytest.mark.parametrize("has_failed_preview", [False, True])
async def test_second_click_waits_and_starts_nothing(
    has_failed_preview: bool,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(RACE_STORY)
    engine = test_database_engine
    user_id, header, letter_id = await _save_letter_without_preview(engine, signing_key)
    if has_failed_preview:
        await _save_failed_preview(engine, letter_id)

    # Act: the first request has not committed yet.
    async with create_session_factory(engine)() as first_session:
        await request_reply_preview(
            first_session,
            user_id=user_id,
            letter_id=letter_id,
            letter_usage_limit=TEST_LETTER_USAGE_LIMIT,
            task_sender=RecordedTaskSender(),
        )
        response, has_waited = await run_second_while_first_is_open(
            engine,
            first_session,
            request_preview(server_error_client, letter_id, header),
            first_commits=True,
        )

    # Assert
    assert has_waited
    assert_invalid_state(response, REASON_NOT_FAILED)
    assert await _list_previews(engine) == [("queued", None, 0)]
    assert task_sender.sent_tasks == []


@pytest.mark.parametrize("has_failed_preview", [False, True])
async def test_two_clicks_at_the_same_moment_send_one_task(
    has_failed_preview: bool,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(RACE_STORY)
    engine = test_database_engine
    _, header, letter_id = await _save_letter_without_preview(engine, signing_key)
    if has_failed_preview:
        await _save_failed_preview(engine, letter_id)

    responses = await asyncio.gather(
        *(request_preview(server_error_client, letter_id, header) for _ in range(2))
    )

    assert sorted(response.status_code for response in responses) == [202, 409]
    assert await _list_previews(engine) == [("queued", None, 0)]
    assert len(task_sender.sent_tasks) == 1
