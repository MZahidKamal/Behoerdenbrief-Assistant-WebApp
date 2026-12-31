"""API tests: questions about a letter in the letter chat (API_DESIGN §4.5, T-416).

The rules that both chats share have their detailed tests in the files of the
reply chat. Here each of them is proven once for this chat, and everything that
differs is proven completely.
"""

import logging
from dataclasses import replace
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.rate_limit import RateLimit
from app.features.letters.constants import LetterProcessingStatus
from app.features.replies.constants import (
    ANSWER_CHAT_MESSAGE_TASK_NAME,
    ChatKind,
    ChatMessageErrorCode,
    ChatMessageStatus,
    ChatSenderRole,
    GenerationStatus,
)
from app.features.replies.models import LetterChatMessage
from app.features.transactions.models import Transaction
from tests.factories.replies import build_reply_document, build_reply_preview
from tests.support.authenticated_requests import assert_problem
from tests.support.database_rows import save_and_commit_rows
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.encrypted_reply_rows import (
    save_ready_chat_message,
    save_ready_preview,
    save_user_messages,
)
from tests.support.explanation_chat_requests import (
    EXPLANATION_QUESTION,
    REASON_NO_TEXT,
    read_explanation_chat,
    read_letter,
    retry_explanation_answer,
    save_composed_letter,
    save_explanation_questions,
    save_letter_without_reply,
    send_explanation_question,
)
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    save_letter,
    save_letter_user,
    save_ready_letter,
)
from tests.support.problem_details import read_field_errors
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.reply_chat_requests import (
    PREVIEW_TEXT,
    REASON_NOT_FAILED,
    REASON_OPEN_ANSWER,
    TEST_LETTER_USAGE_LIMIT,
    assert_invalid_state,
    list_chat_rows,
    read_message_text,
    save_answer_without_text,
    save_letter_for_chat,
    save_used_tokens,
    send_question,
)
from tests.support.single_connection_pool import use_one_database_connection

pytestmark = [allure.feature("letters")]

ROUTE_STORY = "API_DESIGN §4.5"
OWNERSHIP_STORY = "API_DESIGN §2.3"
LIMIT_STORY = "PRD R-12"
USAGE_STORY = "MEMORY D-346 (usage limit)"
LIMIT = TEST_LETTER_USAGE_LIMIT.max_units
PLAN_LIMIT = 9
EXPLANATION = ChatKind.EXPLANATION


@pytest.fixture(autouse=True)
def _use_test_state(access_level_application: FastAPI) -> None:
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    access_level_application.state.letter_usage_limit = TEST_LETTER_USAGE_LIMIT


# --- A question that is accepted ---


async def test_letter_question_is_saved_with_a_waiting_answer(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)

    # Act
    response = await send_explanation_question(server_error_client, letter_id, header)

    # Assert
    assert response.status_code == 202
    question, answer = await list_chat_rows(engine, letter_id)
    assert (question.sender_role, question.processing_status) == ("user", "ready")
    assert read_message_text(question) == EXPLANATION_QUESTION
    assert (answer.sender_role, answer.processing_status) == ("assistant", "queued")
    assert {question.chat_kind, answer.chat_kind} == {"explanation"}
    assert task_sender.sent_tasks == [(ANSWER_CHAT_MESSAGE_TASK_NAME, answer.id)]

    # Assert: the answer of the request is the letter as a later read shows it.
    later_response = await read_letter(server_error_client, letter_id, header)
    assert response.json() == later_response.json()
    assert response.json().get("id") == str(letter_id)
    chat = read_explanation_chat(response)
    assert chat.get("user_messages_used") == 1
    assert [message.get("id") for message in chat.get("messages", [])] == [
        str(question.id),
        str(answer.id),
    ]


@pytest.mark.parametrize("action", ["question", "retry"])
@pytest.mark.parametrize(
    "reply_state",
    [
        "preview_queued",
        "preview_processing",
        "preview_failed",
        "german_letter_queued",
        "german_letter_processing",
        "open_reply_answer",
    ],
)
async def test_state_of_the_reply_never_stops_the_letter_chat(
    reply_state: str,
    action: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD E-14")
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)
    answer_id = await save_answer_without_text(engine, letter_id, chat_kind=EXPLANATION)
    if reply_state.startswith("preview_"):
        generation_status = reply_state.removeprefix("preview_")
        await save_and_commit_rows(
            engine, build_reply_preview(letter_id, generation_status)
        )
    else:
        await save_ready_preview(engine, letter_id, PREVIEW_TEXT)
    if reply_state.startswith("german_letter_"):
        generation_status = reply_state.removeprefix("german_letter_")
        await save_and_commit_rows(
            engine, build_reply_document(letter_id, generation_status=generation_status)
        )
    if reply_state == "open_reply_answer":
        # Newer than the failed answer, but it belongs to the other chat.
        await save_answer_without_text(engine, letter_id, ChatMessageStatus.QUEUED)

    response = (
        await send_explanation_question(server_error_client, letter_id, header)
        if action == "question"
        else await retry_explanation_answer(
            server_error_client, letter_id, answer_id, header
        )
    )

    assert response.status_code == 202


async def test_open_letter_answer_does_not_block_the_reply_chat(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("MEMORY D-254")
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    letter_response = await send_explanation_question(
        server_error_client, letter_id, header
    )

    reply_response = await send_question(server_error_client, letter_id, header)

    assert (letter_response.status_code, reply_response.status_code) == (202, 202)
    rows = await list_chat_rows(engine, letter_id)
    open_chats = [row.chat_kind for row in rows if row.processing_status == "queued"]
    assert open_chats == ["explanation", "reply"]


async def test_letter_question_stays_saved_when_the_queue_is_down(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.9")
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)
    task_sender.is_unavailable = True

    response = await send_explanation_question(server_error_client, letter_id, header)

    assert response.status_code == 202
    assert len(await list_chat_rows(engine, letter_id)) == 2


async def test_letter_question_needs_only_one_database_connection(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)

    async with use_one_database_connection(access_level_application, engine):
        response = await send_explanation_question(
            server_error_client, letter_id, header
        )
        later_response = await read_letter(server_error_client, letter_id, header)

    assert (response.status_code, later_response.status_code) == (202, 200)


# --- The form of the text ---


@pytest.mark.parametrize(
    ("message_text", "code"),
    [
        pytest.param("", "too_short", id="empty"),
        pytest.param("\u200b\u200d\u2060", "too_short", id="invisible-signs"),
        pytest.param("\u0000\U000e0041", "too_short", id="removed-signs"),
        pytest.param("x" * 1001, "too_long", id="1001-characters"),
    ],
)
async def test_letter_question_with_a_wrong_text_is_not_counted(
    message_text: str,
    code: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("RAG §8.3")
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)

    response = await send_explanation_question(
        server_error_client, letter_id, header, message_text
    )

    assert response.status_code == 422
    assert read_field_errors(response) == [("/message_text", code)]
    assert await list_chat_rows(engine, letter_id) == []
    assert task_sender.sent_tasks == []


async def test_letter_question_refuses_an_unknown_field(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)

    response = await server_error_client.post(
        f"{LETTERS_ROUTE_PATH}/{letter_id}/explanation/chat-messages",
        json={"message_text": "a", "chat_kind": "reply"},
        headers=header,
    )

    assert response.status_code == 422
    assert read_field_errors(response) == [("/chat_kind", "invalid_format")]


# --- Who can ask ---


async def test_letter_chat_is_not_found_for_letters_of_others(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(OWNERSHIP_STORY)
    engine = test_database_engine
    _, header, _ = await save_letter_without_reply(engine, signing_key)
    _, _, foreign_id = await save_letter_without_reply(engine, signing_key)
    foreign_answer_id = await save_answer_without_text(
        engine, foreign_id, chat_kind=EXPLANATION
    )

    responses = [
        await send_explanation_question(server_error_client, foreign_id, header),
        await send_explanation_question(server_error_client, uuid4(), header),
        await retry_explanation_answer(
            server_error_client, foreign_id, foreign_answer_id, header
        ),
        await read_letter(server_error_client, foreign_id, header),
    ]

    for response in responses:
        assert_problem(response, 404, "not_found", "Letter not found")
    [answer] = await list_chat_rows(engine, foreign_id)
    assert answer.processing_status == "failed"
    assert task_sender.sent_tasks == []


async def test_retry_does_not_find_messages_outside_this_letter_chat(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(OWNERSHIP_STORY)

    # Arrange: failed answers of another user, of another own letter and of the
    # reply chat of the same letter.
    engine = test_database_engine
    user_id, header, letter_id = await save_letter_for_chat(engine, signing_key)
    _, _, foreign_id = await save_letter_without_reply(engine, signing_key)
    foreign_answer_id = await save_answer_without_text(
        engine, foreign_id, chat_kind=EXPLANATION
    )
    other_letter_id = await save_ready_letter(engine, user_id)
    other_answer_id = await save_answer_without_text(
        engine, other_letter_id, chat_kind=EXPLANATION
    )
    reply_answer_id = await save_answer_without_text(engine, letter_id)

    # Act
    responses = [
        await retry_explanation_answer(
            server_error_client, letter_id, message_id, header
        )
        for message_id in (
            foreign_answer_id,
            other_answer_id,
            reply_answer_id,
            uuid4(),
        )
    ]

    # Assert
    for response in responses:
        assert_problem(response, 404, "not_found", "Chat message not found")
    for saved_letter_id in (letter_id, foreign_id, other_letter_id):
        [answer] = await list_chat_rows(engine, saved_letter_id)
        assert answer.processing_status == "failed"
    assert task_sender.sent_tasks == []


async def test_read_only_account_reads_the_letter_chat_but_cannot_ask(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD B-09")
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key, is_read_only=True)
    letter_id = await save_ready_letter(engine, user_id)
    await save_explanation_questions(engine, letter_id, 1)
    answer_id = await save_answer_without_text(engine, letter_id, chat_kind=EXPLANATION)

    question = await send_explanation_question(server_error_client, letter_id, header)
    retry = await retry_explanation_answer(
        server_error_client, letter_id, answer_id, header
    )
    letter = await read_letter(server_error_client, letter_id, header)

    for response in (question, retry):
        assert response.status_code == 403
        assert response.json().get("code") == "account_read_only"
    assert letter.status_code == 200
    chat = read_explanation_chat(letter)
    assert (chat.get("user_messages_used"), chat.get("user_message_limit")) == (1, None)
    assert len(chat.get("messages", [])) == 2


async def test_letter_chat_refuses_a_stranger(
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    responses = [
        await send_explanation_question(server_error_client, uuid4(), {}),
        await retry_explanation_answer(server_error_client, uuid4(), uuid4(), {}),
    ]

    for response in responses:
        assert_problem(
            response, 401, "authentication_required", "Authentication required"
        )


async def test_both_chats_share_one_rate_limit(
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
    answer_id = await save_answer_without_text(engine, letter_id, chat_kind=EXPLANATION)
    await send_question(server_error_client, letter_id, header, "")

    responses = [
        await send_explanation_question(server_error_client, letter_id, header),
        await retry_explanation_answer(
            server_error_client, letter_id, answer_id, header
        ),
    ]

    for response in responses:
        assert response.status_code == 429
        assert response.json().get("code") == "rate_limited"


# --- The state of the letter and of the chat ---


@pytest.mark.parametrize("action", ["question", "retry"])
@pytest.mark.parametrize(
    "processing_status",
    [
        LetterProcessingStatus.QUEUED,
        LetterProcessingStatus.PROCESSING,
        LetterProcessingStatus.FAILED,
    ],
)
async def test_letter_chat_returns_409_when_the_letter_is_not_ready(
    processing_status: str,
    action: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id, _ = await save_letter(engine, user_id, processing_status)
    answer_id = await save_answer_without_text(engine, letter_id, chat_kind=EXPLANATION)

    response = (
        await send_explanation_question(server_error_client, letter_id, header)
        if action == "question"
        else await retry_explanation_answer(
            server_error_client, letter_id, answer_id, header
        )
    )

    assert response.status_code == 409
    assert response.json().get("code") == "invalid_state"
    [answer] = await list_chat_rows(engine, letter_id)
    assert answer.processing_status == "failed"


async def test_letter_chat_returns_409_for_a_composed_letter(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("PRD E-14")
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id = await save_composed_letter(engine, user_id)
    # Our code never saves this answer. Only the kind of the letter refuses it.
    answer_id = await save_answer_without_text(engine, letter_id, chat_kind=EXPLANATION)

    question = await send_explanation_question(server_error_client, letter_id, header)
    retry = await retry_explanation_answer(
        server_error_client, letter_id, answer_id, header
    )

    assert_invalid_state(question, REASON_NO_TEXT)
    assert_invalid_state(retry, REASON_NO_TEXT)
    [answer] = await list_chat_rows(engine, letter_id)
    assert answer.processing_status == "failed"
    assert task_sender.sent_tasks == []


@pytest.mark.parametrize(
    "open_status", [ChatMessageStatus.QUEUED, ChatMessageStatus.PROCESSING]
)
async def test_letter_chat_has_only_one_open_answer(
    open_status: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)
    answer_id = await save_answer_without_text(
        engine, letter_id, open_status, chat_kind=EXPLANATION
    )

    question = await send_explanation_question(server_error_client, letter_id, header)
    retry = await retry_explanation_answer(
        server_error_client, letter_id, answer_id, header
    )

    assert_invalid_state(question, REASON_OPEN_ANSWER)
    assert_invalid_state(retry, REASON_NOT_FAILED)
    assert len(await list_chat_rows(engine, letter_id)) == 1
    assert task_sender.sent_tasks == []


# --- A retry ---


@pytest.mark.parametrize("error_code", list(ChatMessageErrorCode))
async def test_retry_lets_the_failed_letter_answer_wait_again(
    error_code: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange: all questions are used, because a retry is no new one.
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)
    await save_explanation_questions(engine, letter_id, PLAN_LIMIT)
    answer_id = await save_answer_without_text(
        engine,
        letter_id,
        chat_kind=EXPLANATION,
        error_code=error_code,
        work_start_count=6,
    )

    response = await retry_explanation_answer(
        server_error_client, letter_id, answer_id, header
    )

    assert response.status_code == 202
    answer = (await list_chat_rows(engine, letter_id))[-1]
    assert (answer.processing_status, answer.error_code, answer.work_start_count) == (
        "queued",
        None,
        0,
    )
    assert task_sender.sent_tasks == [(ANSWER_CHAT_MESSAGE_TASK_NAME, answer_id)]
    later_response = await read_letter(server_error_client, letter_id, header)
    assert response.json() == later_response.json()


async def test_retry_refuses_letter_messages_that_are_not_the_last_failed_answer(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)
    old_answer_id = await save_answer_without_text(
        engine, letter_id, chat_kind=EXPLANATION
    )
    ready_answer_id = await save_ready_chat_message(
        engine, letter_id, ChatSenderRole.ASSISTANT, "উত্তর", chat_kind=EXPLANATION
    )

    responses = [
        await retry_explanation_answer(
            server_error_client, letter_id, message_id, header
        )
        for message_id in (old_answer_id, ready_answer_id)
    ]

    for response in responses:
        assert_invalid_state(response, REASON_NOT_FAILED)
    assert task_sender.sent_tasks == []


# --- The limit of the plan and the usage limit of the letter ---


async def test_questions_of_both_chats_count_against_one_plan_limit(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange: both chats together have one free question.
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_user_messages(engine, letter_id, 5)
    await save_explanation_questions(engine, letter_id, PLAN_LIMIT - 6)

    # Act
    last_response = await send_explanation_question(
        server_error_client, letter_id, header
    )
    reply_response = await send_question(server_error_client, letter_id, header)
    await _fail_open_answers(engine, letter_id)
    next_response = await send_explanation_question(
        server_error_client, letter_id, header
    )

    # Assert
    assert last_response.status_code == 202
    chat = read_explanation_chat(last_response)
    assert chat.get("user_messages_used") == PLAN_LIMIT
    for response in (reply_response, next_response):
        assert_problem(
            response, 403, "chat_message_limit_reached", "Chat message limit reached"
        )
    assert len(await list_chat_rows(engine, letter_id)) == PLAN_LIMIT + 1


async def _fail_open_answers(engine: AsyncEngine, letter_id: UUID) -> None:
    # `failed` needs no text, and it also ends the work.
    async with engine.begin() as connection:
        await connection.execute(
            update(LetterChatMessage)
            .where(
                LetterChatMessage.letter_id == letter_id,
                LetterChatMessage.processing_status == ChatMessageStatus.QUEUED,
            )
            .values(
                processing_status=ChatMessageStatus.FAILED,
                error_code=ChatMessageErrorCode.INTERNAL_ERROR,
            )
        )


@pytest.mark.parametrize(
    ("used_units", "status_code"), [(LIMIT - 1, 202), (LIMIT, 403), (LIMIT + 1, 403)]
)
@pytest.mark.parametrize("action", ["question", "retry"])
async def test_usage_limit_of_the_letter_closes_the_letter_chat(
    action: str,
    used_units: int,
    status_code: int,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)
    await save_used_tokens(engine, letter_id, used_units)
    answer_id = await save_answer_without_text(engine, letter_id, chat_kind=EXPLANATION)

    response = (
        await send_explanation_question(server_error_client, letter_id, header)
        if action == "question"
        else await retry_explanation_answer(
            server_error_client, letter_id, answer_id, header
        )
    )

    assert response.status_code == status_code
    is_accepted = status_code == 202
    assert len(task_sender.sent_tasks) == is_accepted
    if not is_accepted:
        assert_problem(
            response, 403, "letter_usage_limit_reached", "Letter usage limit reached"
        )
        [answer] = await list_chat_rows(engine, letter_id)
        assert answer.processing_status == "failed"
        assert str(LIMIT) not in response.text


async def test_usage_limit_is_the_last_rule_of_the_letter_chat(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)
    await save_used_tokens(engine, letter_id, LIMIT)
    await save_explanation_questions(engine, letter_id, PLAN_LIMIT)

    # Act: the limit of the plan, then an answer that is still open.
    plan_response = await send_explanation_question(
        server_error_client, letter_id, header
    )
    answer_id = await save_answer_without_text(
        engine, letter_id, ChatMessageStatus.QUEUED, chat_kind=EXPLANATION
    )
    open_response = await send_explanation_question(
        server_error_client, letter_id, header
    )
    retry_response = await retry_explanation_answer(
        server_error_client, letter_id, answer_id, header
    )

    # Assert
    assert plan_response.json().get("code") == "chat_message_limit_reached"
    assert_invalid_state(open_response, REASON_OPEN_ANSWER)
    assert_invalid_state(retry_response, REASON_NOT_FAILED)


async def test_letter_chat_fails_when_the_letter_has_no_transaction(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("MEMORY D-333")
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)
    async with engine.begin() as connection:
        await connection.execute(update(Transaction).values(letter_id=None))

    response = await send_explanation_question(server_error_client, letter_id, header)

    # Never a free answer.
    assert response.status_code == 500
    assert await list_chat_rows(engine, letter_id) == []
    assert task_sender.sent_tasks == []


# --- The chat in the letter ---


async def test_letter_shows_its_chat_with_every_planned_field(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange: one question in each chat, and an answer from a source that is gone.
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_user_messages(engine, letter_id, 1)
    question_id = await save_ready_chat_message(
        engine, letter_id, ChatSenderRole.USER, "Frage", chat_kind=EXPLANATION
    )
    chunk_id = uuid4()
    answer_id = await save_ready_chat_message(
        engine,
        letter_id,
        ChatSenderRole.ASSISTANT,
        "উত্তর",
        chat_kind=EXPLANATION,
        answer_basis="official_sources",
        source_references=[
            {
                "knowledge_chunk_id": str(chunk_id),
                "title": "Amtliche Quelle",
                "url": "https://amt.example.test/quelle",
            }
        ],
    )

    # Act
    response = await read_letter(server_error_client, letter_id, header)
    reply_response = await server_error_client.get(
        f"{LETTERS_ROUTE_PATH}/{letter_id}/reply", headers=header
    )

    # Assert: the counter counts both chats, but each one shows only its messages.
    chat = read_explanation_chat(response)
    messages = chat.pop("messages", [])
    assert chat == {
        "user_messages_used": 2,
        "user_message_limit": PLAN_LIMIT,
        "is_usage_limit_reached": False,
    }
    created_times = [message.pop("created_at") for message in messages]
    assert all(created_times)
    empty_values = {
        "processing_status": "ready",
        "error_code": None,
        "preview_was_updated": False,
    }
    assert messages == [
        {
            "id": str(question_id),
            "sender_role": "user",
            "message_text": "Frage",
            "answer_basis": None,
            "sources": [],
            **empty_values,
        },
        {
            "id": str(answer_id),
            "sender_role": "assistant",
            "message_text": "উত্তর",
            "answer_basis": "official_sources",
            "sources": [
                {
                    "title": "Amtliche Quelle",
                    "url": "https://amt.example.test/quelle",
                    "is_still_available": False,
                }
            ],
            **empty_values,
        },
    ]
    assert str(chunk_id) not in response.text
    reply_chat = reply_response.json().get("chat")
    assert reply_chat.get("user_messages_used") == 2
    assert [m.get("message_text") for m in reply_chat.get("messages")] == ["Frage 0"]


@pytest.mark.parametrize(
    ("used_units", "is_reached"), [(LIMIT - 1, False), (LIMIT, True)]
)
async def test_letter_tells_whether_its_usage_limit_is_reached(
    used_units: int,
    is_reached: bool,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)
    await save_used_tokens(engine, letter_id, used_units)

    response = await read_letter(server_error_client, letter_id, header)

    chat = read_explanation_chat(response)
    assert chat.get("is_usage_limit_reached") is is_reached
    for number in (used_units, LIMIT):
        assert str(number) not in response.text


@pytest.mark.parametrize("letter_state", ["queued", "processing", "failed", "composed"])
async def test_letter_without_a_possible_chat_shows_null(
    letter_state: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    if letter_state == "composed":
        letter_id = await save_composed_letter(engine, user_id)
    else:
        letter_id, _ = await save_letter(engine, user_id, letter_state)

    response = await read_letter(server_error_client, letter_id, header)

    assert response.status_code == 200
    # Exactly the letters whose chat answers a question with 409.
    assert response.json().get("explanation_chat", "missing") is None


async def test_corrected_deadline_comes_back_with_the_letter_chat(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)
    await save_explanation_questions(engine, letter_id, 1)

    response = await server_error_client.patch(
        f"{LETTERS_ROUTE_PATH}/{letter_id}",
        json={"user_deadline": "2027-01-29"},
        headers=header,
    )

    assert response.status_code == 200
    later_response = await read_letter(server_error_client, letter_id, header)
    assert response.json() == later_response.json()
    assert len(read_explanation_chat(response).get("messages", [])) == 1


# --- Privacy ---


async def test_letter_questions_leave_no_text_in_the_log(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("SECURITY §15")
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)
    too_long_text = EXPLANATION_QUESTION + "x" * 1000

    with caplog.at_level(logging.DEBUG, logger="app"):
        responses = [
            await send_explanation_question(
                server_error_client, letter_id, header, text
            )
            for text in (too_long_text, EXPLANATION_QUESTION, EXPLANATION_QUESTION)
        ]

    assert [response.status_code for response in responses] == [422, 202, 409]
    logged_values = " ".join(str(vars(record)) for record in caplog.records)
    assert EXPLANATION_QUESTION not in logged_values
    assert EXPLANATION_QUESTION not in responses[0].text + responses[2].text


def test_states_of_the_reply_are_the_real_ones() -> None:
    allure.dynamic.story("PRD E-14")

    # The names in the test above are written out, so a new state is noticed here.
    assert set(GenerationStatus) == {"queued", "processing", "ready", "failed"}
