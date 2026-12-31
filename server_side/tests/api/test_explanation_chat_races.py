"""API tests: two chat requests for one letter at the same moment (T-416).

The first request runs in an own session that stays open. The second one goes
through the app and has to wait for the lock of the letter.
"""

from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import create_session_factory
from app.features.replies.chat_question_service import send_reply_chat_question
from app.features.replies.constants import ChatKind, ChatMessageStatus, ChatSenderRole
from app.features.replies.explanation_chat_question_service import (
    retry_explanation_chat_answer,
    send_explanation_chat_question,
)
from tests.support.authenticated_requests import NOW
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.encrypted_reply_rows import save_user_messages
from tests.support.explanation_chat_requests import (
    retry_explanation_answer,
    save_explanation_questions,
    save_letter_without_reply,
    send_explanation_question,
)
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.reply_chat_requests import (
    REASON_NOT_FAILED,
    REASON_OPEN_ANSWER,
    TEST_LETTER_USAGE_LIMIT,
    assert_invalid_state,
    list_chat_rows,
    save_answer_without_text,
    save_letter_for_chat,
    send_question,
)
from tests.support.sessions_at_once import run_second_while_first_is_open

pytestmark = [allure.feature("letters")]

LIMIT_STORY = "PRD R-12"
PLAN_LIMIT = 9


@pytest.fixture(autouse=True)
def _use_test_state(access_level_application: FastAPI) -> None:
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    access_level_application.state.letter_usage_limit = TEST_LETTER_USAGE_LIMIT


async def _ask_in_session(
    session: AsyncSession, chat_kind: ChatKind, user_id: UUID, letter_id: UUID
) -> None:
    # The real service of the chat, not a copy of what it does.
    send = (
        send_explanation_chat_question
        if chat_kind == ChatKind.EXPLANATION
        else send_reply_chat_question
    )
    await send(
        session,
        user_id=user_id,
        letter_id=letter_id,
        question_text="Erste Frage",
        now=NOW,
        letter_usage_limit=TEST_LETTER_USAGE_LIMIT,
        encryption_keys=TEST_ENCRYPTION_KEYS,
        task_sender=RecordedTaskSender(),
    )


@pytest.mark.parametrize("first_commits", [True, False])
@pytest.mark.parametrize("first_chat", [ChatKind.EXPLANATION, ChatKind.REPLY])
async def test_last_question_of_both_chats_goes_to_exactly_one(
    first_chat: ChatKind,
    first_commits: bool,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange: both chats together have one free question.
    engine = test_database_engine
    user_id, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_user_messages(engine, letter_id, 4)
    await save_explanation_questions(engine, letter_id, PLAN_LIMIT - 5)
    send_second = (
        send_question
        if first_chat == ChatKind.EXPLANATION
        else send_explanation_question
    )

    # Act
    async with create_session_factory(engine)() as first_session:
        await _ask_in_session(first_session, first_chat, user_id, letter_id)
        response, has_waited = await run_second_while_first_is_open(
            engine,
            first_session,
            send_second(server_error_client, letter_id, header),
            first_commits=first_commits,
        )

    # Assert: after a rollback, the first question never existed.
    assert response.status_code == (403 if first_commits else 202)
    if first_commits:
        assert response.json().get("code") == "chat_message_limit_reached"
    assert has_waited
    rows = await list_chat_rows(engine, letter_id)
    questions = [row for row in rows if row.sender_role == ChatSenderRole.USER]
    assert len(questions) == PLAN_LIMIT
    [answer] = [row for row in rows if row.sender_role == ChatSenderRole.ASSISTANT]
    is_first_chat = answer.chat_kind == first_chat
    assert is_first_chat is first_commits


async def test_second_letter_question_waits_and_sees_the_open_answer(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("MEMORY D-336")
    engine = test_database_engine
    user_id, header, letter_id = await save_letter_without_reply(engine, signing_key)

    async with create_session_factory(engine)() as first_session:
        await _ask_in_session(first_session, ChatKind.EXPLANATION, user_id, letter_id)
        response, has_waited = await run_second_while_first_is_open(
            engine,
            first_session,
            send_explanation_question(server_error_client, letter_id, header),
            first_commits=True,
        )

    assert_invalid_state(response, REASON_OPEN_ANSWER)
    assert has_waited
    assert len(await list_chat_rows(engine, letter_id)) == 2


async def test_second_retry_of_a_letter_answer_waits_and_is_refused(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("MEMORY D-336")
    engine = test_database_engine
    user_id, header, letter_id = await save_letter_without_reply(engine, signing_key)
    answer_id = await save_answer_without_text(
        engine, letter_id, chat_kind=ChatKind.EXPLANATION
    )

    async with create_session_factory(engine)() as first_session:
        await retry_explanation_chat_answer(
            first_session,
            user_id=user_id,
            letter_id=letter_id,
            chat_message_id=answer_id,
            letter_usage_limit=TEST_LETTER_USAGE_LIMIT,
            task_sender=RecordedTaskSender(),
        )
        response, has_waited = await run_second_while_first_is_open(
            engine,
            first_session,
            retry_explanation_answer(server_error_client, letter_id, answer_id, header),
            first_commits=True,
        )

    # One answer is sent to the worker once, so it is paid once.
    assert_invalid_state(response, REASON_NOT_FAILED)
    assert has_waited
    assert task_sender.sent_tasks == []
    [answer] = await list_chat_rows(engine, letter_id)
    assert answer.processing_status == ChatMessageStatus.QUEUED
