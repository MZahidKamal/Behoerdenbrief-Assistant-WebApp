"""API tests: a user tries a failed chat answer again (API_DESIGN §4.6, T-258)."""

from dataclasses import replace
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.core.rate_limit import RateLimit
from app.features.letters.constants import LetterProcessingStatus
from app.features.letters.models import Letter
from app.features.replies.chat_question_service import (
    retry_reply_chat_answer,
    send_reply_chat_question,
)
from app.features.replies.constants import (
    ANSWER_CHAT_MESSAGE_TASK_NAME,
    ChatKind,
    ChatMessageErrorCode,
    ChatMessageStatus,
    ChatSenderRole,
    GenerationStatus,
)
from app.features.replies.models import ReplyPreview
from app.features.transactions.models import Transaction
from tests.factories.replies import build_reply_document
from tests.support.authenticated_requests import NOW, assert_problem
from tests.support.database_rows import save_and_commit_rows
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.encrypted_reply_rows import (
    save_ready_chat_message,
    save_ready_preview,
    save_user_messages,
)
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    save_letter_user,
    save_ready_letter,
)
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.reply_chat_requests import (
    PREVIEW_TEXT,
    REASON_NOT_FAILED,
    REASON_OPEN_ANSWER,
    TEST_LETTER_USAGE_LIMIT,
    assert_invalid_state,
    list_chat_rows,
    retry_answer,
    save_answer_without_text,
    save_letter_for_chat,
    send_question,
)
from tests.support.sessions_at_once import run_second_while_first_is_open
from tests.support.single_connection_pool import use_one_database_connection

pytestmark = [allure.feature("replies")]

ROUTE_STORY = "API_DESIGN §4.6"
PLAN_LIMIT = 9


@pytest.fixture(autouse=True)
def _use_test_encryption_keys(access_level_application: FastAPI) -> None:
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS


async def _read_answer_state(
    engine: AsyncEngine, letter_id: UUID
) -> tuple[str, str | None, int]:
    answer = (await list_chat_rows(engine, letter_id))[-1]
    return (answer.processing_status, answer.error_code, answer.work_start_count)


# --- A retry that is accepted ---


@pytest.mark.parametrize("error_code", list(ChatMessageErrorCode))
async def test_retry_lets_the_failed_answer_wait_again(
    error_code: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange: all questions are used, because a retry is no new one.
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_user_messages(engine, letter_id, PLAN_LIMIT)
    answer_id = await save_answer_without_text(
        engine, letter_id, error_code=error_code, work_start_count=6
    )

    # Act
    response = await retry_answer(server_error_client, letter_id, answer_id, header)

    # Assert
    assert response.status_code == 202
    assert await _read_answer_state(engine, letter_id) == ("queued", None, 0)
    assert task_sender.sent_tasks == [(ANSWER_CHAT_MESSAGE_TASK_NAME, answer_id)]
    later_response = await server_error_client.get(
        f"{LETTERS_ROUTE_PATH}/{letter_id}/reply", headers=header
    )
    assert response.json() == later_response.json()
    chat = response.json().get("chat")
    assert chat.get("user_messages_used") == PLAN_LIMIT
    assert len(chat.get("messages")) == PLAN_LIMIT + 1
    assert chat.get("messages")[-1].get("processing_status") == "queued"


async def test_retry_needs_only_one_database_connection(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    answer_id = await save_answer_without_text(engine, letter_id)

    async with use_one_database_connection(access_level_application, engine):
        response = await retry_answer(server_error_client, letter_id, answer_id, header)

    assert response.status_code == 202


# --- Who can try again ---


async def test_retry_returns_404_for_messages_that_the_user_does_not_have(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("API_DESIGN §2.3")

    # Arrange: failed answers of another user, of another own letter and of the
    # other chat.
    engine = test_database_engine
    user_id, header, letter_id = await save_letter_for_chat(engine, signing_key)
    _, _, foreign_letter_id = await save_letter_for_chat(engine, signing_key)
    foreign_answer_id = await save_answer_without_text(engine, foreign_letter_id)
    other_letter_id = await save_ready_letter(engine, user_id)
    other_answer_id = await save_answer_without_text(engine, other_letter_id)
    explanation_id = await save_answer_without_text(
        engine, letter_id, chat_kind=ChatKind.EXPLANATION
    )

    # Act
    foreign_letter_response = await retry_answer(
        server_error_client, foreign_letter_id, foreign_answer_id, header
    )
    message_responses = [
        await retry_answer(server_error_client, letter_id, message_id, header)
        for message_id in (foreign_answer_id, other_answer_id, explanation_id, uuid4())
    ]

    # Assert
    assert_problem(foreign_letter_response, 404, "not_found", "Letter not found")
    for response in message_responses:
        assert_problem(response, 404, "not_found", "Chat message not found")
    for saved_letter_id in (letter_id, foreign_letter_id, other_letter_id):
        state = await _read_answer_state(engine, saved_letter_id)
        assert state == ("failed", "internal_error", 0)
    assert task_sender.sent_tasks == []


async def test_retry_returns_403_when_the_plan_has_ended(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD B-09")
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key, is_read_only=True)
    letter_id = await save_ready_letter(engine, user_id)
    await save_ready_preview(engine, letter_id, PREVIEW_TEXT)
    answer_id = await save_answer_without_text(engine, letter_id)

    response = await retry_answer(server_error_client, letter_id, answer_id, header)

    assert response.status_code == 403
    assert response.json().get("code") == "account_read_only"
    assert (await _read_answer_state(engine, letter_id))[0] == "failed"


async def test_retry_returns_401_without_a_login(
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    response = await retry_answer(server_error_client, uuid4(), uuid4(), {})

    assert_problem(response, 401, "authentication_required", "Authentication required")


async def test_retry_and_question_share_one_rate_limit(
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
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    answer_id = await save_answer_without_text(engine, letter_id)
    await send_question(server_error_client, letter_id, header, "")

    response = await retry_answer(server_error_client, letter_id, answer_id, header)

    assert response.status_code == 429
    assert response.json().get("code") == "rate_limited"
    assert (await _read_answer_state(engine, letter_id))[0] == "failed"


async def test_retry_returns_422_for_an_id_in_a_wrong_form(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")
    _, header, letter_id = await save_letter_for_chat(test_database_engine, signing_key)

    response = await server_error_client.post(
        f"{LETTERS_ROUTE_PATH}/{letter_id}/reply/chat-messages/keine-id/retry",
        headers=header,
    )

    assert response.status_code == 422


# --- The state of the message and of the reply ---


@pytest.mark.parametrize(
    "processing_status", [ChatMessageStatus.QUEUED, ChatMessageStatus.PROCESSING]
)
async def test_retry_returns_409_for_an_open_answer(
    processing_status: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    answer_id = await save_answer_without_text(
        engine, letter_id, processing_status, work_start_count=1
    )

    response = await retry_answer(server_error_client, letter_id, answer_id, header)

    assert_invalid_state(response, REASON_NOT_FAILED)
    state = await _read_answer_state(engine, letter_id)
    assert state == (processing_status, None, 1)
    assert task_sender.sent_tasks == []


@pytest.mark.parametrize("sender_role", [ChatSenderRole.USER, ChatSenderRole.ASSISTANT])
async def test_retry_returns_409_for_a_finished_message(
    sender_role: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    message_id = await save_ready_chat_message(engine, letter_id, sender_role, "উত্তর")

    response = await retry_answer(server_error_client, letter_id, message_id, header)

    assert_invalid_state(response, REASON_NOT_FAILED)
    assert (await _read_answer_state(engine, letter_id))[0] == "ready"


async def test_retry_returns_409_for_a_failed_answer_that_is_not_the_newest(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange: the chat went on after the first failed answer.
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    old_answer_id = await save_answer_without_text(engine, letter_id)
    await save_user_messages(engine, letter_id, 1)
    await save_answer_without_text(engine, letter_id)

    response = await retry_answer(server_error_client, letter_id, old_answer_id, header)

    assert_invalid_state(response, REASON_NOT_FAILED)
    rows = await list_chat_rows(engine, letter_id)
    assert [row.processing_status for row in rows] == ["failed", "ready", "failed"]
    assert task_sender.sent_tasks == []


@pytest.mark.parametrize("wrong_part", ["letter", "preview", "draft"])
async def test_retry_follows_the_same_rules_as_a_new_question(
    wrong_part: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    answer_id = await save_answer_without_text(engine, letter_id)
    if wrong_part == "draft":
        draft = build_reply_document(
            letter_id, generation_status=GenerationStatus.PROCESSING
        )
        await save_and_commit_rows(engine, draft)
    async with engine.begin() as connection:
        if wrong_part == "letter":
            await connection.execute(
                update(Letter)
                .where(Letter.id == letter_id)
                .values(processing_status=LetterProcessingStatus.PROCESSING)
            )
        if wrong_part == "preview":
            await connection.execute(
                update(ReplyPreview)
                .where(ReplyPreview.letter_id == letter_id)
                .values(
                    generation_status=GenerationStatus.QUEUED,
                    bengali_preview_encrypted=None,
                    open_questions_encrypted=None,
                    text_changed_at=None,
                )
            )

    response = await retry_answer(server_error_client, letter_id, answer_id, header)

    assert response.status_code == 409
    assert response.json().get("code") == "invalid_state"
    assert (await _read_answer_state(engine, letter_id))[0] == "failed"


async def test_retry_returns_409_when_only_the_index_knows_the_open_answer(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("MEMORY D-336")
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_answer_without_text(engine, letter_id, ChatMessageStatus.QUEUED)
    answer_id = await save_answer_without_text(engine, letter_id)

    response = await retry_answer(server_error_client, letter_id, answer_id, header)

    assert_invalid_state(response, REASON_OPEN_ANSWER)
    assert (await _read_answer_state(engine, letter_id))[0] == "failed"


async def test_retry_fails_when_the_letter_has_no_transaction(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("MEMORY D-333")
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    answer_id = await save_answer_without_text(engine, letter_id)
    async with engine.begin() as connection:
        await connection.execute(update(Transaction).values(letter_id=None))

    response = await retry_answer(server_error_client, letter_id, answer_id, header)

    assert response.status_code == 500
    assert (await _read_answer_state(engine, letter_id))[0] == "failed"
    assert task_sender.sent_tasks == []


# --- Two requests at the same moment ---


@pytest.mark.parametrize("first_action", ["question", "retry"])
@pytest.mark.parametrize("second_action", ["question", "retry"])
async def test_question_and_retry_at_the_same_moment_start_one_answer(
    first_action: str,
    second_action: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("MEMORY D-336")

    # Arrange: the last answer has failed, so both actions are possible.
    engine = test_database_engine
    user_id, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_user_messages(engine, letter_id, 1)
    answer_id = await save_answer_without_text(engine, letter_id)
    second = (
        send_question(server_error_client, letter_id, header)
        if second_action == "question"
        else retry_answer(server_error_client, letter_id, answer_id, header)
    )

    async with create_session_factory(engine)() as first_session:
        if first_action == "question":
            await send_reply_chat_question(
                first_session,
                user_id=user_id,
                letter_id=letter_id,
                question_text="Erste Frage",
                now=NOW,
                letter_usage_limit=TEST_LETTER_USAGE_LIMIT,
                encryption_keys=TEST_ENCRYPTION_KEYS,
                task_sender=RecordedTaskSender(),
            )
        else:
            await retry_reply_chat_answer(
                first_session,
                user_id=user_id,
                letter_id=letter_id,
                chat_message_id=answer_id,
                letter_usage_limit=TEST_LETTER_USAGE_LIMIT,
                task_sender=RecordedTaskSender(),
            )

        # Act
        response, has_waited = await run_second_while_first_is_open(
            engine, first_session, second, first_commits=True
        )

    # Assert
    assert has_waited
    assert_invalid_state(
        response,
        REASON_OPEN_ANSWER if second_action == "question" else REASON_NOT_FAILED,
    )
    rows = await list_chat_rows(engine, letter_id)
    assert [row.processing_status for row in rows].count("queued") == 1
    assert len(rows) == (4 if first_action == "question" else 2)
