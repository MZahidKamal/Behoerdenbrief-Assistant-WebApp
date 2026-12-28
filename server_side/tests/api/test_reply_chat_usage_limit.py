"""API tests: the usage limit of a letter closes its reply chat (T-466)."""

import logging

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.letters import service as letters_service
from app.features.replies.constants import ChatMessageStatus
from app.features.transactions.models import Transaction
from app.features.transactions.service import get_transaction_id_of_letter
from tests.factories.transactions import build_token_usage
from tests.support.authenticated_requests import assert_problem
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.encrypted_reply_rows import save_user_messages
from tests.support.letter_requests import LETTERS_ROUTE_PATH
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.reply_chat_requests import (
    REASON_NOT_FAILED,
    REASON_OPEN_ANSWER,
    TEST_LETTER_USAGE_LIMIT,
    assert_invalid_state,
    list_chat_rows,
    retry_answer,
    save_answer_without_text,
    save_letter_for_chat,
    save_used_tokens,
    send_question,
)
from tests.support.sessions_at_once import run_second_while_first_is_open

pytestmark = [allure.feature("replies")]

USAGE_STORY = "MEMORY D-346 (usage limit)"
LIMIT = TEST_LETTER_USAGE_LIMIT.max_units
PLAN_LIMIT = 9


@pytest.fixture(autouse=True)
def _use_test_state(access_level_application: FastAPI) -> None:
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    access_level_application.state.letter_usage_limit = TEST_LETTER_USAGE_LIMIT


def _assert_limit_reached(response: httpx.Response) -> None:
    assert_problem(
        response, 403, "letter_usage_limit_reached", "Letter usage limit reached"
    )


# --- A question ---


@pytest.mark.parametrize("used_units", [LIMIT, LIMIT + 1])
async def test_question_at_the_usage_limit_changes_nothing(
    used_units: int,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_used_tokens(engine, letter_id, used_units - 1, 1)

    with caplog.at_level(logging.DEBUG, logger="app"):
        response = await send_question(server_error_client, letter_id, header)

    # Neither saved nor counted nor sent.
    _assert_limit_reached(response)
    assert await list_chat_rows(engine, letter_id) == []
    assert task_sender.sent_tasks == []

    # No number tells the user how much is used or allowed.
    logged_values = " ".join(str(vars(record)) for record in caplog.records)
    for number in (used_units, used_units - 1, LIMIT):
        assert str(number) not in response.text
        assert str(number) not in logged_values


async def test_question_one_unit_below_the_usage_limit_is_accepted(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_used_tokens(engine, letter_id, LIMIT - 1)

    response = await send_question(server_error_client, letter_id, header)

    assert response.status_code == 202
    assert response.json().get("chat").get("is_usage_limit_reached") is False


async def test_other_letters_do_not_use_up_the_limit(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, _, other_letter_id = await save_letter_for_chat(engine, signing_key)
    await save_used_tokens(engine, other_letter_id, LIMIT)
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)

    response = await send_question(server_error_client, letter_id, header)

    assert response.status_code == 202


async def test_usage_limit_is_the_last_rule_of_a_question(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, _, foreign_id = await save_letter_for_chat(engine, signing_key)
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    for used_letter_id in (foreign_id, letter_id):
        await save_used_tokens(engine, used_letter_id, LIMIT)
    await save_user_messages(engine, letter_id, PLAN_LIMIT)

    # Act: the letter of somebody else, then the limit of the plan, then an
    # answer that is still open.
    foreign_response = await send_question(server_error_client, foreign_id, header)
    plan_response = await send_question(server_error_client, letter_id, header)
    await save_answer_without_text(engine, letter_id, ChatMessageStatus.QUEUED)
    open_response = await send_question(server_error_client, letter_id, header)

    # Assert
    assert_problem(foreign_response, 404, "not_found", "Letter not found")
    assert plan_response.json().get("code") == "chat_message_limit_reached"
    assert_invalid_state(open_response, REASON_OPEN_ANSWER)


async def test_question_waits_for_the_lock_before_it_reads_the_usage(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    user_id, header, letter_id = await save_letter_for_chat(engine, signing_key)

    # The first request uses up the limit while it holds the letter.
    async with create_session_factory(engine)() as first_session:
        await letters_service.lock_ready_letter(
            first_session, user_id=user_id, letter_id=letter_id
        )
        transaction_id = await get_transaction_id_of_letter(first_session, letter_id)
        first_session.add(
            build_token_usage(transaction_id, input_tokens=LIMIT, output_tokens=0)
        )
        await first_session.flush()
        response, has_waited = await run_second_while_first_is_open(
            engine,
            first_session,
            send_question(server_error_client, letter_id, header),
            first_commits=True,
        )

    assert has_waited
    _assert_limit_reached(response)


# --- A retry ---


@pytest.mark.parametrize("used_units", [LIMIT, LIMIT + 1])
async def test_retry_at_the_usage_limit_changes_nothing(
    used_units: int,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_used_tokens(engine, letter_id, used_units)
    answer_id = await save_answer_without_text(
        engine, letter_id, error_code="llm_unavailable", work_start_count=4
    )

    response = await retry_answer(server_error_client, letter_id, answer_id, header)

    _assert_limit_reached(response)
    [answer] = await list_chat_rows(engine, letter_id)
    assert (answer.processing_status, answer.error_code, answer.work_start_count) == (
        "failed",
        "llm_unavailable",
        4,
    )
    assert task_sender.sent_tasks == []


async def test_retry_one_unit_below_the_usage_limit_is_accepted(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_used_tokens(engine, letter_id, LIMIT - 1)
    answer_id = await save_answer_without_text(engine, letter_id, work_start_count=4)

    response = await retry_answer(server_error_client, letter_id, answer_id, header)

    assert response.status_code == 202
    [answer] = await list_chat_rows(engine, letter_id)
    assert (answer.processing_status, answer.work_start_count) == ("queued", 0)


async def test_usage_limit_is_the_last_rule_of_a_retry(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, _, foreign_id = await save_letter_for_chat(engine, signing_key)
    foreign_answer_id = await save_answer_without_text(engine, foreign_id)
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    open_answer_id = await save_answer_without_text(
        engine, letter_id, ChatMessageStatus.QUEUED
    )
    for used_letter_id in (foreign_id, letter_id):
        await save_used_tokens(engine, used_letter_id, LIMIT)

    foreign_response = await retry_answer(
        server_error_client, foreign_id, foreign_answer_id, header
    )
    open_response = await retry_answer(
        server_error_client, letter_id, open_answer_id, header
    )

    assert_problem(foreign_response, 404, "not_found", "Letter not found")
    assert_invalid_state(open_response, REASON_NOT_FAILED)


# --- The state of the reply ---


@pytest.mark.parametrize(
    ("used_units", "is_reached"), [(LIMIT - 1, False), (LIMIT, True)]
)
async def test_reply_state_tells_only_whether_the_limit_is_reached(
    used_units: int,
    is_reached: bool,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_used_tokens(engine, letter_id, used_units)

    response = await server_error_client.get(
        f"{LETTERS_ROUTE_PATH}/{letter_id}/reply", headers=header
    )

    assert response.status_code == 200
    chat = response.json().get("chat")
    assert chat.get("is_usage_limit_reached") is is_reached
    # The preview is still there, also at the limit.
    assert response.json().get("preview").get("generation_status") == "ready"
    assert set(chat) == {
        "user_messages_used",
        "user_message_limit",
        "is_usage_limit_reached",
        "messages",
    }
    for number in (used_units, LIMIT):
        assert str(number) not in response.text


async def test_reply_state_without_a_transaction_shows_no_limit(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    engine = test_database_engine
    _, header, letter_id = await save_letter_for_chat(engine, signing_key)
    await save_used_tokens(engine, letter_id, LIMIT)
    async with engine.begin() as connection:
        await connection.execute(update(Transaction).values(letter_id=None))

    response = await server_error_client.get(
        f"{LETTERS_ROUTE_PATH}/{letter_id}/reply", headers=header
    )

    assert response.status_code == 200
    assert response.json().get("chat").get("is_usage_limit_reached") is False
