"""API tests: a user sends a question to the reply chat (API_DESIGN §4.6, T-255)."""

import logging
from dataclasses import replace
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.core.rate_limit import RateLimit
from app.core.security import AccountReadOnlyError
from app.features.letters import service as letters_service
from app.features.letters.constants import LetterProcessingStatus
from app.features.letters.models import Letter
from app.features.replies import repository
from app.features.replies.chat_question_service import send_reply_chat_question
from app.features.replies.constants import (
    ANSWER_CHAT_MESSAGE_TASK_NAME,
    ChatKind,
    ChatMessageStatus,
    ChatSenderRole,
    DocumentStatus,
    GenerationStatus,
)
from app.features.transactions.models import Transaction
from tests.factories.replies import (
    build_chat_message,
    build_reply_document,
    build_reply_preview,
)
from tests.support.authenticated_requests import NOW, assert_problem
from tests.support.database_rows import save_and_commit_rows
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.encrypted_reply_rows import (
    save_ready_chat_message,
    save_ready_preview,
    save_user_messages,
)
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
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
    QUESTION_TEXT,
    REASON_GERMAN_LETTER,
    REASON_OPEN_ANSWER,
    REASON_PREVIEW,
    TEST_LETTER_USAGE_LIMIT,
    assert_invalid_state,
    list_chat_rows,
    read_message_text,
    save_answer_without_text,
    save_letter_for_chat,
    send_question,
)
from tests.support.sessions_at_once import run_second_while_first_is_open
from tests.support.single_connection_pool import use_one_database_connection

pytestmark = [allure.feature("replies")]

ROUTE_STORY = "API_DESIGN §4.6"
LIMIT_STORY = "PRD R-12"
PRIVACY_STORY = "SECURITY §15"
PLAN_LIMIT = 9


@pytest.fixture(autouse=True)
def _use_test_encryption_keys(access_level_application: FastAPI) -> None:
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS


# --- A question that is accepted ---


async def test_question_is_saved_with_a_waiting_answer(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)

    # Act
    response = await send_question(server_error_client, letter_id, header)

    # Assert: the question comes first, and only its answer waits.
    assert response.status_code == 202
    question, answer = await list_chat_rows(engine, letter_id)
    assert (question.sender_role, question.processing_status) == ("user", "ready")
    assert read_message_text(question) == QUESTION_TEXT
    assert QUESTION_TEXT.encode() not in (question.message_text_encrypted or b"")
    assert (answer.sender_role, answer.processing_status) == ("assistant", "queued")
    assert answer.message_text_encrypted is None
    assert answer.work_start_count == 0
    assert {question.chat_kind, answer.chat_kind} == {"reply"}

    # Assert: the worker gets only the id of the answer.
    assert task_sender.sent_tasks == [(ANSWER_CHAT_MESSAGE_TASK_NAME, answer.id)]

    # Assert: the answer of the request is the new state, as a later read shows it.
    later_response = await server_error_client.get(
        f"{LETTERS_ROUTE_PATH}/{letter_id}/reply", headers=header
    )
    assert response.json() == later_response.json()
    chat = response.json().get("chat")
    assert chat.get("user_messages_used") == 1
    assert [message.get("id") for message in chat.get("messages")] == [
        str(question.id),
        str(answer.id),
    ]


@pytest.mark.parametrize(
    ("sent_text", "saved_text"),
    [
        pytest.param("x", "x", id="one-character"),
        pytest.param("ক" * 1000, "ক" * 1000, id="1000-characters"),
        pytest.param(f"  {'x' * 1000}\n\u0000\U000e0041", "x" * 1000, id="cleaned"),
        pytest.param(" a\r\nb\u0007c ", "a\nbc", id="line-break-stays"),
    ],
)
async def test_question_counts_its_length_after_the_cleaning(
    sent_text: str,
    saved_text: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("MEMORY D-075")
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)

    response = await send_question(server_error_client, letter_id, header, sent_text)

    assert response.status_code == 202
    question, _ = await list_chat_rows(engine, letter_id)
    assert read_message_text(question) == saved_text


async def test_question_is_accepted_beside_other_finished_work(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange: a finished draft, a locked version, a failed answer in this chat
    # and an open answer in the other chat stop nothing.
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_and_commit_rows(
        engine,
        build_reply_document(letter_id),
        build_reply_document(letter_id, DocumentStatus.LOCKED),
    )
    await save_answer_without_text(engine, letter_id)
    await save_answer_without_text(
        engine, letter_id, ChatMessageStatus.QUEUED, chat_kind=ChatKind.EXPLANATION
    )

    response = await send_question(server_error_client, letter_id, header)

    assert response.status_code == 202
    assert len(await list_chat_rows(engine, letter_id)) == 4


async def test_question_stays_saved_when_the_queue_is_down(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.9")
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    task_sender.is_unavailable = True

    response = await send_question(server_error_client, letter_id, header)

    # The job for stuck work sends the task later.
    assert response.status_code == 202
    assert len(await list_chat_rows(engine, letter_id)) == 2


async def test_question_needs_only_one_database_connection(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)

    async with use_one_database_connection(access_level_application, engine):
        response = await send_question(server_error_client, letter_id, header)

    assert response.status_code == 202


# --- The form of the text ---


@pytest.mark.parametrize(
    ("message_text", "code"),
    [
        pytest.param("", "too_short", id="empty"),
        pytest.param(" \n\t ", "too_short", id="spaces"),
        pytest.param("\u200b\u200d\u2060", "too_short", id="invisible-signs"),
        pytest.param("\u0000\U000e0041", "too_short", id="removed-signs"),
        pytest.param("x" * 1001, "too_long", id="1001-characters"),
        pytest.param(None, "invalid_format", id="null"),
        pytest.param(450, "invalid_format", id="number"),
    ],
)
async def test_question_returns_422_for_a_wrong_text(
    message_text: object,
    code: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("RAG §8.3")
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)

    response = await send_question(server_error_client, letter_id, header, message_text)

    assert response.status_code == 422
    assert read_field_errors(response) == [("/message_text", code)]
    assert await list_chat_rows(engine, letter_id) == []
    assert task_sender.sent_tasks == []


@pytest.mark.parametrize(
    ("raw_body", "expected_errors"),
    [
        pytest.param("{}", [("/message_text", "required")], id="missing"),
        pytest.param(
            '{"message_text": "a", "chat_kind": "explanation"}',
            [("/chat_kind", "invalid_format")],
            id="unknown-field",
        ),
        pytest.param(
            r'{"message_text": "a\ud800b"}',
            [("/message_text", "invalid_format")],
            id="half-of-a-surrogate-pair",
        ),
    ],
)
async def test_question_returns_422_for_a_wrong_body(
    raw_body: str,
    expected_errors: list[tuple[str, str]],
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)

    response = await server_error_client.post(
        f"{LETTERS_ROUTE_PATH}/{letter_id}/reply/chat-messages",
        content=raw_body,
        headers=header | {"Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert read_field_errors(response) == expected_errors
    assert await list_chat_rows(engine, letter_id) == []


# --- Who can ask ---


async def test_question_returns_404_for_letters_that_the_user_does_not_have(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("API_DESIGN §2.3")

    # Arrange: a letter of another user, a deleted one and an unknown id.
    engine = test_database_engine
    _, header, deleted_id = await save_letter_for_chat(engine, signing_key)
    _, _, foreign_id = await save_letter_for_chat(engine, signing_key)
    async with engine.begin() as connection:
        await connection.execute(delete(Letter).where(Letter.id == deleted_id))

    # Act
    responses = [
        await send_question(server_error_client, letter_id, header)
        for letter_id in (foreign_id, deleted_id, uuid4())
    ]
    # The form is checked first, so it says nothing about the letter.
    wrong_form = await send_question(server_error_client, foreign_id, header, "")

    # Assert
    for response in responses:
        assert_problem(response, 404, "not_found", "Letter not found")
    assert wrong_form.status_code == 422
    assert await list_chat_rows(engine, foreign_id) == []
    assert task_sender.sent_tasks == []


async def test_question_returns_403_when_the_plan_has_ended(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD B-09")
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key, is_read_only=True)
    letter_id = await save_ready_letter(engine, user_id)
    await save_ready_preview(engine, letter_id, PREVIEW_TEXT)

    response = await send_question(server_error_client, letter_id, header)

    assert response.status_code == 403
    assert response.json().get("code") == "account_read_only"
    assert await list_chat_rows(engine, letter_id) == []


async def test_question_is_refused_when_the_plan_ends_after_the_login_check(
    test_database_engine: AsyncEngine, signing_key: ec.EllipticCurvePrivateKey
) -> None:
    allure.dynamic.story("PRD B-09")

    # The request has passed the plan check, so the service must see it itself.
    engine = test_database_engine
    user_id, _ = await save_letter_user(engine, signing_key, is_read_only=True)
    letter_id = await save_ready_letter(engine, user_id)
    await save_ready_preview(engine, letter_id, PREVIEW_TEXT)
    task_sender = RecordedTaskSender()

    async with create_session_factory(engine)() as session:
        with pytest.raises(AccountReadOnlyError):
            await send_reply_chat_question(
                session,
                user_id=user_id,
                letter_id=letter_id,
                question_text=QUESTION_TEXT,
                now=NOW,
                letter_usage_limit=TEST_LETTER_USAGE_LIMIT,
                encryption_keys=TEST_ENCRYPTION_KEYS,
                task_sender=task_sender,
            )
        await session.commit()

    assert await list_chat_rows(engine, letter_id) == []
    assert task_sender.sent_tasks == []


async def test_question_returns_401_without_a_login(
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    response = await send_question(server_error_client, uuid4(), {})

    assert_problem(response, 401, "authentication_required", "Authentication required")


async def test_question_returns_429_over_the_rate_limit(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange: a refused question counts here, because it is a request.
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
    first_response = await send_question(server_error_client, letter_id, header, "")

    # Act: the limit is checked before the form.
    response = await send_question(server_error_client, letter_id, header, "")

    # Assert
    assert first_response.status_code == 422
    assert response.status_code == 429
    assert response.json().get("code") == "rate_limited"


async def test_question_returns_503_when_the_rate_limit_store_is_down(
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("SECURITY §11")
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    rate_limit_counter_store.is_unavailable = True

    response = await send_question(server_error_client, letter_id, header)

    assert response.status_code == 503
    assert await list_chat_rows(engine, letter_id) == []


# --- The state of the reply ---


@pytest.mark.parametrize(
    "processing_status",
    [
        LetterProcessingStatus.QUEUED,
        LetterProcessingStatus.PROCESSING,
        LetterProcessingStatus.FAILED,
    ],
)
async def test_question_returns_409_when_the_letter_is_not_ready(
    processing_status: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id, _ = await save_letter(engine, user_id, processing_status)
    await save_ready_preview(engine, letter_id, PREVIEW_TEXT)

    response = await send_question(server_error_client, letter_id, header)

    assert response.status_code == 409
    assert response.json().get("code") == "invalid_state"
    assert await list_chat_rows(engine, letter_id) == []


@pytest.mark.parametrize(
    "generation_status",
    [
        None,
        GenerationStatus.QUEUED,
        GenerationStatus.PROCESSING,
        GenerationStatus.FAILED,
    ],
)
async def test_question_returns_409_when_the_preview_is_not_ready(
    generation_status: str | None,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id = await save_ready_letter(engine, user_id)
    if generation_status is not None:
        await save_and_commit_rows(
            engine, build_reply_preview(letter_id, generation_status)
        )

    response = await send_question(server_error_client, letter_id, header)

    assert_invalid_state(response, REASON_PREVIEW)
    assert await list_chat_rows(engine, letter_id) == []


@pytest.mark.parametrize(
    "open_status", [ChatMessageStatus.QUEUED, ChatMessageStatus.PROCESSING]
)
async def test_question_returns_409_while_the_last_answer_is_open(
    open_status: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_answer_without_text(engine, letter_id, open_status)

    response = await send_question(server_error_client, letter_id, header)

    assert_invalid_state(response, REASON_OPEN_ANSWER)
    assert len(await list_chat_rows(engine, letter_id)) == 1
    assert task_sender.sent_tasks == []


@pytest.mark.parametrize(
    "open_status", [GenerationStatus.QUEUED, GenerationStatus.PROCESSING]
)
async def test_question_returns_409_while_the_german_letter_is_written(
    open_status: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_and_commit_rows(
        engine, build_reply_document(letter_id, generation_status=open_status)
    )

    response = await send_question(server_error_client, letter_id, header)

    assert_invalid_state(response, REASON_GERMAN_LETTER)
    assert await list_chat_rows(engine, letter_id) == []


async def test_question_returns_409_when_only_the_index_knows_the_open_answer(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("MEMORY D-336")

    # Arrange: the open answer is not the newest message. Our code never saves
    # this, so only the index of the table can stop the question.
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_answer_without_text(engine, letter_id, ChatMessageStatus.QUEUED)
    await save_answer_without_text(engine, letter_id)

    response = await send_question(server_error_client, letter_id, header)

    assert_invalid_state(response, REASON_OPEN_ANSWER)
    assert len(await list_chat_rows(engine, letter_id)) == 2
    assert task_sender.sent_tasks == []


async def test_other_database_errors_are_not_an_open_answer(
    test_database_engine: AsyncEngine,
) -> None:
    allure.dynamic.story("MEMORY D-336")

    async with create_session_factory(test_database_engine)() as session:
        with pytest.raises(IntegrityError, match="letter_id"):
            await repository.save_messages_with_open_answer(
                session, [build_chat_message(uuid4())]
            )


# --- The limit of the plan ---


async def test_last_free_question_is_accepted_and_the_next_one_gets_403(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange: both chats together have one free question. The questions of
    # another letter and the answers do not count.
    engine = test_database_engine
    user_id, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_user_messages(engine, letter_id, PLAN_LIMIT - 2)
    await save_ready_chat_message(
        engine, letter_id, ChatSenderRole.USER, "Frage", chat_kind=ChatKind.EXPLANATION
    )
    await save_ready_chat_message(engine, letter_id, ChatSenderRole.ASSISTANT, "উত্তর")
    other_letter_id = await save_ready_letter(engine, user_id)
    await save_user_messages(engine, other_letter_id, 2)

    # Act
    last_response = await send_question(server_error_client, letter_id, header)
    await _finish_open_answer(engine, letter_id)
    next_response = await send_question(server_error_client, letter_id, header)

    # Assert
    assert last_response.status_code == 202
    assert last_response.json().get("chat").get("user_messages_used") == PLAN_LIMIT
    assert_problem(
        next_response,
        403,
        "chat_message_limit_reached",
        "Chat message limit reached",
    )
    assert len(await list_chat_rows(engine, letter_id)) == PLAN_LIMIT + 2
    assert len(task_sender.sent_tasks) == 1


async def _finish_open_answer(engine: AsyncEngine, letter_id: UUID) -> None:
    # `failed` needs no text, and it also ends the work.
    answer = (await list_chat_rows(engine, letter_id))[-1]
    async with create_session_factory(engine).begin() as session:
        session.add(answer)
        answer.processing_status = ChatMessageStatus.FAILED
        answer.error_code = "internal_error"


async def test_open_answer_is_named_before_the_limit(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_user_messages(engine, letter_id, PLAN_LIMIT)
    await save_answer_without_text(engine, letter_id, ChatMessageStatus.QUEUED)

    response = await send_question(server_error_client, letter_id, header)

    assert_invalid_state(response, REASON_OPEN_ANSWER)


# --- Two requests at the same moment ---


@pytest.mark.parametrize("first_commits", [True, False])
async def test_second_question_waits_and_then_sees_the_first(
    first_commits: bool,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("MEMORY D-336")
    engine = test_database_engine
    user_id, header, letter_id = await save_letter_for_chat(engine, signing_key)

    async with create_session_factory(engine)() as first_session:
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
        response, has_waited = await run_second_while_first_is_open(
            engine,
            first_session,
            send_question(server_error_client, letter_id, header),
            first_commits=first_commits,
        )

    # After a rollback, the first question never existed.
    assert has_waited
    assert response.status_code == (409 if first_commits else 202)
    [question, _] = await list_chat_rows(engine, letter_id)
    assert read_message_text(question) == (
        "Erste Frage" if first_commits else QUESTION_TEXT
    )


async def test_both_chats_together_never_go_over_the_limit(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange: one free question. The letter chat (T-416) must take the same
    # lock, so this session does what it will do.
    engine = test_database_engine
    user_id, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_user_messages(engine, letter_id, PLAN_LIMIT - 1)

    async with create_session_factory(engine)() as first_session:
        await letters_service.lock_ready_letter(
            first_session, user_id=user_id, letter_id=letter_id
        )
        first_session.add(build_chat_message(letter_id, chat_kind=ChatKind.EXPLANATION))
        await first_session.flush()

        # Act
        response, has_waited = await run_second_while_first_is_open(
            engine,
            first_session,
            send_question(server_error_client, letter_id, header),
            first_commits=True,
        )

    # Assert
    assert response.json().get("code") == "chat_message_limit_reached"
    assert has_waited
    assert len(await list_chat_rows(engine, letter_id)) == PLAN_LIMIT


# --- Errors of our own data, and privacy ---


async def test_question_fails_when_the_letter_has_no_transaction(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("MEMORY D-333")
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    async with engine.begin() as connection:
        await connection.execute(update(Transaction).values(letter_id=None))

    response = await send_question(server_error_client, letter_id, header)

    # Never a free answer.
    assert response.status_code == 500
    assert response.json().get("code") == "internal_error"
    assert await list_chat_rows(engine, letter_id) == []
    assert task_sender.sent_tasks == []
    assert QUESTION_TEXT not in response.text


async def test_refused_and_accepted_questions_leave_no_text_in_the_log(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(PRIVACY_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    too_long_text = QUESTION_TEXT + "x" * 1000

    with caplog.at_level(logging.DEBUG, logger="app"):
        responses = [
            await send_question(server_error_client, letter_id, header, text)
            for text in (too_long_text, QUESTION_TEXT, QUESTION_TEXT)
        ]

    assert [response.status_code for response in responses] == [422, 202, 409]
    logged_values = " ".join(str(vars(record)) for record in caplog.records)
    assert QUESTION_TEXT not in logged_values
    assert QUESTION_TEXT not in responses[0].text + responses[2].text
