"""API test: the whole way of a question about a letter (T-416).

The question goes in through the API, the real task answers it with the fake
model of the app, and the answer comes out in `GET /letters/{letter_id}`.
"""

import asyncio

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.encryption import EncryptionKeys, encrypt_text_column_value
from app.features.letters.models import Letter
from app.features.replies import tasks as replies_tasks
from app.integrations.llm.client import LlmClient, LlmModels
from app.integrations.llm.providers.fake import FakeLlmProvider
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.encrypted_reply_rows import save_explanation
from tests.support.explanation_chat_requests import (
    read_explanation_chat,
    read_letter,
    save_letter_without_reply,
    send_explanation_question,
)
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.reply_chat_requests import TEST_LETTER_USAGE_LIMIT

pytestmark = [allure.feature("letters")]


async def test_question_about_a_letter_gets_its_answer_in_the_letter(
    worker_runtime_on_test_database: SecretStr,
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("PRD E-14")

    # Arrange: a letter without a reply, and the fake model of the app.
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    access_level_application.state.letter_usage_limit = TEST_LETTER_USAGE_LIMIT
    monkeypatch.setattr(
        EncryptionKeys, "from_settings", lambda settings: TEST_ENCRYPTION_KEYS
    )
    fake_models = LlmModels(
        provider=FakeLlmProvider(),
        provider_name="fake",
        vision_model_name="fake-vision",
        text_model_name="fake-text",
    )
    monkeypatch.setattr(
        replies_tasks,
        "build_llm_client",
        lambda settings: LlmClient(
            primary=fake_models, fallback=None, timeout_seconds=30.0
        ),
    )
    engine = test_database_engine
    _, header, letter_id = await save_letter_without_reply(engine, signing_key)
    async with engine.begin() as connection:
        await connection.execute(
            update(Letter)
            .where(Letter.id == letter_id)
            .values(
                extracted_text_encrypted=encrypt_text_column_value(
                    "Erfundener Brief",
                    "letters",
                    "extracted_text_encrypted",
                    letter_id,
                    TEST_ENCRYPTION_KEYS,
                )
            )
        )
    await save_explanation(engine, letter_id, summary="সারাংশ")

    # Act: the question, the task that it has sent, and the page afterwards. The
    # worker has an event loop of its own, so its task runs in another thread.
    question = await send_explanation_question(server_error_client, letter_id, header)
    [(_, answer_id)] = task_sender.sent_tasks
    await asyncio.to_thread(
        replies_tasks.answer_waiting_chat_message.apply,
        args=(str(answer_id),),
        throw=False,
    )
    letter = await read_letter(server_error_client, letter_id, header)

    # Assert
    open_messages = read_explanation_chat(question).get("messages", [])
    assert [message.get("processing_status") for message in open_messages] == [
        "ready",
        "queued",
    ]
    messages = read_explanation_chat(letter).get("messages", [])
    assert [
        (message.get("id"), message.get("processing_status"), message.get("error_code"))
        for message in messages[1:]
    ] == [(str(answer_id), "ready", None)]
    assert messages[1].get("message_text") == (
        "চিঠি অনুযায়ী উত্তর দেওয়ার শেষ তারিখ 03.12.2099।"
    )
    assert messages[1].get("answer_basis") == "letter"
