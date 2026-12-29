"""Task tests: the AI answers a question of the reply chat (T-256, T-257).

The real task runs on the TestDB with a scripted model. While a model call runs,
a step of the script can change the database, as another user or job would do.
"""

import asyncio
import json
import logging
import threading
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import allure
import pytest
from celery import states
from pydantic import SecretStr
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core import repeated_save
from app.core.background_work import (
    MAXIMUM_WORK_STARTS,
    BackgroundWorkStoppedError,
    WorkStopReason,
    do_background_work,
)
from app.core.config import get_settings
from app.core.database import (
    create_database_engine,
    create_session_factory,
    open_own_transaction,
)
from app.core.encryption import (
    EncryptionKeys,
    decrypt_json_column_value,
    decrypt_text_column_value,
    encrypt_json_column_value,
    encrypt_text_column_value,
)
from app.core.letter_usage_limit import LetterUsageLimit
from app.core.repeated_save import save_in_own_transaction
from app.core.reply_preview_holder import ReplyPreviewHolder
from app.features.letters import service as letters_service
from app.features.letters.chat_letter_service import LetterForChat, find_letter_for_chat
from app.features.letters.models import Letter
from app.features.replies import chat_answer_service, repository
from app.features.replies import tasks as replies_tasks
from app.features.replies.chat_answer_service import ChatAnswerTools
from app.features.replies.chat_answer_text import build_complete_answer_text
from app.features.replies.chat_question_service import retry_reply_chat_answer
from app.features.replies.constants import ChatKind, ChatMessageStatus, ChatSenderRole
from app.features.replies.models import LetterChatMessage, ReplyPreview
from app.features.transactions.models import LlmToolCall, TokenUsage, Transaction
from app.features.users import repository as users_repository
from app.features.users.constants import AccountStatus
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm import tool_calling
from app.integrations.llm.base import (
    LlmProviderUnavailableError,
    LlmRequestRefusedError,
    LlmResult,
    LlmTextPart,
    LlmToolResultsMessage,
    LlmUserMessage,
)
from app.worker import background_tasks
from app.worker.task_base import run_async
from tests.factories.transactions import build_token_usage
from tests.support.authenticated_requests import save_user
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.encrypted_reply_rows import (
    save_explanation,
    save_ready_chat_message,
    save_ready_preview,
)
from tests.support.knowledge_search import build_arrow_provider, save_searchable_source
from tests.support.letter_requests import save_ready_letter
from tests.support.llm_tool_messages import create_tool_call
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.reply_chat_requests import (
    OPEN_QUESTION,
    PREVIEW_TEXT,
    TEST_LETTER_USAGE_LIMIT,
    list_chat_rows,
    read_message_text,
    save_answer_without_text,
)
from tests.support.tool_loop import (
    ModelStep,
    ScriptedModel,
    ask_for_tools,
    create_loop_client,
    give_answer,
)
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("replies")]

ANSWER_STORY = "ARCHITECTURE §7.2"
PREVIEW_STORY = "MEMORY D-344"
LOST_VALUE_STORY = "MEMORY D-347"
NEW_VALUE_STORY = "MEMORY D-348"
PRIVACY_STORY = "SECURITY §15"
SAVE_STORY = "MEMORY D-346 (save)"
USAGE_STORY = "MEMORY D-346 (usage limit)"

LETTER_TEXT = "Geheimer Brief an Rahim Uddin"
EARLIER_QUESTION = "Alte Frage"
EARLIER_ANSWER = "পুরোনো উত্তর"
QUESTION = "Neue Frage mit 450 Euro"
ANSWER_TEXT = "ধন্যবাদ, আমি আপনার আয়ের তথ্যটি দেখেছি।"
PAPER_SENTENCE = "আমি কাগজ পরে পাঠাব।"
INCOME_SENTENCE = "আমার আয় ৪৫০ ইউরো।"
OTHER_INCOME_SENTENCE = "আমার আয় ৫০০ ইউরো।"
NEW_PREVIEW_TEXT = PREVIEW_TEXT.replace(PAPER_SENTENCE, INCOME_SENTENCE)
OTHER_PREVIEW_TEXT = PREVIEW_TEXT.replace(PAPER_SENTENCE, OTHER_INCOME_SENTENCE)
OLD_CHANGE_TIME = datetime(2026, 11, 3, 9, 0, tzinfo=UTC)
PROMPT_VERSION = "reply_chat_answer_v2"
# Far more than a good end needs, also on a slow computer.
HANGING_WORK_SECONDS = 20

type WhileWorking = Callable[[], Awaitable[None]]


@dataclass(frozen=True, kw_only=True)
class _ChatCase:
    database_url: SecretStr
    letter_id: UUID
    preview_id: UUID
    answer_id: UUID
    given_chunk_id: UUID
    missing_chunk_id: UUID
    searched_chunk_id: UUID

    def run[ResultType](
        self, engine_function: Callable[[AsyncEngine], Awaitable[ResultType]]
    ) -> ResultType:
        async def use_engine() -> ResultType:
            engine = create_database_engine(self.database_url)
            try:
                return await engine_function(engine)
            finally:
                await engine.dispose()

        return asyncio.run(use_engine())

    def read_answer(self) -> LetterChatMessage:
        rows = self.run(lambda engine: list_chat_rows(engine, self.letter_id))
        return rows[-1]

    def read_preview(self) -> tuple[str | None, object, datetime | None]:
        async def read(session: AsyncSession) -> tuple[str | None, object, object]:
            preview = (await session.scalars(select(ReplyPreview))).one()
            return (
                decrypt_text_column_value(
                    preview.bengali_preview_encrypted,
                    "reply_previews",
                    "bengali_preview_encrypted",
                    preview.id,
                    TEST_ENCRYPTION_KEYS,
                ),
                decrypt_json_column_value(
                    preview.open_questions_encrypted,
                    "reply_previews",
                    "open_questions_encrypted",
                    preview.id,
                    TEST_ENCRYPTION_KEYS,
                ),
                preview.text_changed_at,
            )

        preview_text, open_questions, changed_at = asyncio.run(
            use_own_session(self.database_url, read)
        )
        assert changed_at is None or isinstance(changed_at, datetime)
        return preview_text, open_questions, changed_at

    def read_token_rows(self) -> list[tuple[str, str | None, int | None]]:
        async def read(session: AsyncSession) -> list[TokenUsage]:
            return list(
                await session.scalars(
                    select(TokenUsage).order_by(TokenUsage.created_at)
                )
            )

        rows = asyncio.run(use_own_session(self.database_url, read))
        # Every row belongs to the transaction of the letter.
        assert all(row.transaction_id is not None for row in rows)
        return [
            (row.operation_type, row.prompt_version, row.tool_round_number)
            for row in rows
        ]

    def read_tool_rows(self) -> list[tuple[str, str | None, int | None, bool]]:
        async def read(session: AsyncSession) -> list[LlmToolCall]:
            return list(
                await session.scalars(
                    select(LlmToolCall).order_by(LlmToolCall.created_at)
                )
            )

        rows = asyncio.run(use_own_session(self.database_url, read))
        return [
            (row.tool_name, row.operation_type, row.round_number, row.succeeded)
            for row in rows
        ]


async def _save_case(engine: AsyncEngine, database_url: SecretStr) -> _ChatCase:
    user_id = await save_user(engine, AccountStatus.ACTIVE)
    letter_id = uuid4()
    await save_ready_letter(
        engine,
        user_id,
        id=letter_id,
        extracted_text_encrypted=encrypt_text_column_value(
            LETTER_TEXT,
            "letters",
            "extracted_text_encrypted",
            letter_id,
            TEST_ENCRYPTION_KEYS,
        ),
    )

    # The explanation has used two chunks, and one of them is gone.
    async def save_chunks(session: AsyncSession) -> tuple[UUID, UUID]:
        letter = await session.get_one(Letter, letter_id)
        assert letter.authority_id is not None
        _, chunks = await save_searchable_source(
            session,
            letter.authority_id,
            [("Gegebener Text", 80), ("Gefundener Text", 0)],
            title="Amtliche Quelle",
        )
        return chunks[0].id, chunks[1].id

    given_chunk_id, searched_chunk_id = await use_own_session(database_url, save_chunks)
    missing_chunk_id = uuid4()
    await save_explanation(
        engine,
        letter_id,
        summary="সারাংশ",
        source_references=[
            {"knowledge_chunk_id": str(chunk_id), "title": "Alt", "url": None}
            for chunk_id in (missing_chunk_id, given_chunk_id)
        ],
    )
    preview_id = await save_ready_preview(
        engine,
        letter_id,
        PREVIEW_TEXT,
        [OPEN_QUESTION],
        text_changed_at=OLD_CHANGE_TIME,
    )

    # An earlier pair, a question whose answer has failed, and the new pair. The
    # other chat has a message too, but the model must not see it.
    user, assistant = ChatSenderRole.USER, ChatSenderRole.ASSISTANT
    await save_ready_chat_message(engine, letter_id, user, EARLIER_QUESTION)
    await save_ready_chat_message(engine, letter_id, assistant, EARLIER_ANSWER)
    await save_answer_without_text(engine, letter_id)
    await save_ready_chat_message(
        engine, letter_id, user, "Andere Chatfrage", chat_kind=ChatKind.EXPLANATION
    )
    await save_ready_chat_message(engine, letter_id, user, QUESTION)
    answer_id = await save_answer_without_text(
        engine, letter_id, ChatMessageStatus.QUEUED
    )
    return _ChatCase(
        database_url=database_url,
        letter_id=letter_id,
        preview_id=preview_id,
        answer_id=answer_id,
        given_chunk_id=given_chunk_id,
        missing_chunk_id=missing_chunk_id,
        searched_chunk_id=searched_chunk_id,
    )


@pytest.fixture
def chat_case(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> _ChatCase:
    """Save a letter with a chat whose last answer waits for the worker."""
    # The search finds the second chunk. It never calls a real provider.
    monkeypatch.setattr(
        replies_tasks,
        "build_embedding_model",
        lambda settings: EmbeddingModel(
            provider=build_arrow_provider(0),
            provider_name="fake",
            model_name="search-model",
        ),
    )
    monkeypatch.setattr(
        EncryptionKeys, "from_settings", lambda settings: TEST_ENCRYPTION_KEYS
    )

    async def save_case() -> _ChatCase:
        engine = create_database_engine(worker_runtime_on_test_database)
        try:
            return await _save_case(engine, worker_runtime_on_test_database)
        finally:
            await engine.dispose()

    return asyncio.run(save_case())


def _run_task(
    case: _ChatCase, monkeypatch: pytest.MonkeyPatch, steps: Sequence[ModelStep]
) -> ScriptedModel:
    # The real client with the script behind it. The task must end without an
    # error, also when the answer has failed.
    model = ScriptedModel(steps)
    monkeypatch.setattr(
        replies_tasks, "build_llm_client", lambda settings: create_loop_client(model)
    )
    replies_tasks.answer_waiting_chat_message.apply(
        args=(str(case.answer_id),), throw=False
    )
    return model


def _answer(
    basis: str = "letter",
    used_ids: Sequence[UUID] = (),
    *,
    answer_text: str = ANSWER_TEXT,
    while_working: WhileWorking | None = None,
) -> ModelStep:
    complete_answer = json.dumps(
        {
            "answer_text": answer_text,
            "answer_basis": basis,
            "used_knowledge_ids": [str(chunk_id) for chunk_id in used_ids],
        }
    )
    return replace(give_answer(complete_answer), while_working=while_working)


def _search(call_id: str = "search") -> ModelStep:
    return ask_for_tools(
        create_tool_call(
            call_id,
            tool_name="search_official_sources",
            tool_input={"query": "Frist verlängern"},
        )
    )


def _replace(old_sentence: str, new_sentence: str) -> dict[str, object]:
    pair = {"old_sentence": old_sentence, "new_sentence": new_sentence}
    return {"replaced_sentences": [pair]}


def _change_preview(
    changes: dict[str, object] | None = None, call_id: str = "preview"
) -> ModelStep:
    # Without changes: the one that makes `NEW_PREVIEW_TEXT` of `PREVIEW_TEXT`.
    return ask_for_tools(
        create_tool_call(
            call_id,
            tool_name="update_reply_preview",
            tool_input=changes or _replace(PAPER_SENTENCE, INCOME_SENTENCE),
        )
    )


def _read_first_message(model: ScriptedModel) -> str:
    [message] = model.requests[0].messages
    assert isinstance(message, LlmUserMessage)
    [part] = message.parts
    assert isinstance(part, LlmTextPart)
    return part.text


def _get_app_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.name.startswith("app.")]


# --- An answer that is saved ---


def test_answer_without_a_tool_is_saved(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(ANSWER_STORY)

    # Act
    model = _run_task(chat_case, monkeypatch, [_answer()])

    # Assert: everything is saved together, and the preview is not touched.
    answer = chat_case.read_answer()
    assert answer.processing_status == "ready"
    assert read_message_text(answer) == ANSWER_TEXT
    assert ANSWER_TEXT.encode() not in (answer.message_text_encrypted or b"")
    assert (answer.answer_basis, answer.source_references) == ("letter", [])
    assert (answer.preview_was_updated, answer.error_code) == (False, None)
    assert answer.work_start_count == 1
    assert chat_case.read_preview() == (PREVIEW_TEXT, [OPEN_QUESTION], OLD_CHANGE_TIME)

    # Assert: one row for the one model call.
    assert chat_case.read_token_rows() == [("chat_answer", PROMPT_VERSION, 1)]
    assert chat_case.read_tool_rows() == []

    # Assert: what the model has seen. The new question stands there once, and
    # neither the other chat nor the missing chunk is in it.
    message = _read_first_message(model)
    for part in (
        LETTER_TEXT,
        "Gegebener Text",
        str(chat_case.given_chunk_id),
        "আমি কাগজ পরে পাঠাব।",
        OPEN_QUESTION,
        EARLIER_QUESTION,
        EARLIER_ANSWER,
    ):
        assert message.count(part) == 1
    assert message.count(QUESTION) == 1
    assert message.index(EARLIER_QUESTION) < message.index(EARLIER_ANSWER)
    assert "Andere Chatfrage" not in message
    assert str(chat_case.missing_chunk_id) not in message


def test_answer_after_a_search_saves_its_sources(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("RAG §7.5")

    # Act: one source was given with the letter, and the search found the other.
    _run_task(
        chat_case,
        monkeypatch,
        [
            _search(),
            _answer("both", [chat_case.searched_chunk_id, chat_case.given_chunk_id]),
        ],
    )

    # Assert: the title of today, in the order in which the model got them.
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.answer_basis) == ("ready", "both")
    assert [
        (source.get("knowledge_chunk_id"), source.get("title"), "url" in source)
        for source in answer.source_references
    ] == [
        (str(chat_case.given_chunk_id), "Amtliche Quelle", True),
        (str(chat_case.searched_chunk_id), "Amtliche Quelle", True),
    ]
    assert answer.preview_was_updated is False

    # Assert: two model calls, the search query and one tool call.
    token_rows = chat_case.read_token_rows()
    assert token_rows.count(("chat_answer", PROMPT_VERSION, 1)) == 1
    assert token_rows.count(("chat_answer", PROMPT_VERSION, 2)) == 1
    assert len(token_rows) == 3
    assert chat_case.read_tool_rows() == [
        ("search_official_sources", "chat_answer", 1, True)
    ]


def test_answer_not_found_is_saved_without_a_source(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("PRD R-02")

    _run_task(chat_case, monkeypatch, [_search(), _answer("not_found")])

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.answer_basis) == ("ready", "not_found")
    assert answer.source_references == []
    # Our own text is stored, not the text of the model.
    assert read_message_text(answer) == (
        "এই প্রশ্নের উত্তর আপনার চিঠিতে বা আমাদের সরকারি তথ্যে পাওয়া যায়নি। "
        "নিশ্চিত হতে সরাসরি কর্তৃপক্ষের কাছে জিজ্ঞেস করুন।"
    )


def test_answer_saves_the_changes_of_two_calls_together(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(PREVIEW_STORY)
    started_at = datetime.now(UTC)

    # Act
    _run_task(
        chat_case,
        monkeypatch,
        [
            _change_preview(call_id="first"),
            _change_preview(
                {
                    "added_attachments": ["Lohnabrechnung"],
                    "answered_questions": [OPEN_QUESTION],
                },
                "second",
            ),
            _answer(),
        ],
    )

    # Assert
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.preview_was_updated) == ("ready", True)
    # One list for both calls. The answered question is not in it.
    assert read_message_text(answer) == (
        f"{ANSWER_TEXT}\n\n"
        "আপনার উত্তরে যা বদলেছে:\n"
        f"নতুন লেখা:\n- {INCOME_SENTENCE}\n- সংযুক্তি: Lohnabrechnung\n"
        f"বাদ দেওয়া লেখা:\n- {PAPER_SENTENCE}"
    )
    preview_text, open_questions, changed_at = chat_case.read_preview()
    assert preview_text == NEW_PREVIEW_TEXT.replace(
        "সংযুক্তি: নেই", "সংযুক্তি:\n- Lohnabrechnung"
    )
    assert open_questions == []
    assert changed_at is not None
    assert changed_at >= started_at
    assert chat_case.read_tool_rows() == [
        ("update_reply_preview", "chat_answer", 1, True),
        ("update_reply_preview", "chat_answer", 2, True),
    ]


ADDED_SENTENCE = "আমি কাজ করি।"
ADDITION: dict[str, object] = {"added_sentences": [ADDED_SENTENCE]}
WRONG_CHANGE = _replace("আমি আসব।", "আমি যাব।")


@pytest.mark.parametrize(
    ("changes", "expected_sentences"),
    [
        # The repeated call must not bring back the text without the addition.
        pytest.param(
            [None, ADDITION, None], [INCOME_SENTENCE, ADDED_SENTENCE], id="a-b-a"
        ),
        pytest.param([None, None], [INCOME_SENTENCE], id="a-a"),
        pytest.param([None, WRONG_CHANGE], [INCOME_SENTENCE], id="a-refused"),
        pytest.param([WRONG_CHANGE, None], [INCOME_SENTENCE], id="refused-a"),
        pytest.param([WRONG_CHANGE, WRONG_CHANGE], None, id="only-refused"),
    ],
)
def test_answer_saves_what_all_accepted_calls_have_changed(
    changes: list[dict[str, object] | None],
    expected_sentences: list[str] | None,
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(PREVIEW_STORY)
    calls = [
        _change_preview(change, f"call-{number}")
        for number, change in enumerate(changes)
    ]

    _run_task(chat_case, monkeypatch, [*calls, _answer()])

    answer = chat_case.read_answer()
    assert answer.processing_status == "ready"
    assert answer.preview_was_updated is (expected_sentences is not None)
    assert chat_case.read_preview()[0] == PREVIEW_TEXT.replace(
        PAPER_SENTENCE, " ".join(expected_sentences or [PAPER_SENTENCE])
    )
    # The stored text tells the same as the stored preview.
    expected_part = "আপনার উত্তরে কিছু বদলানো হয়নি।"
    if expected_sentences:
        new_lines = "".join(f"- {sentence}\n" for sentence in expected_sentences)
        expected_part = (
            f"আপনার উত্তরে যা বদলেছে:\nনতুন লেখা:\n{new_lines}"
            f"বাদ দেওয়া লেখা:\n- {PAPER_SENTENCE}"
        )
    assert read_message_text(answer) == f"{ANSWER_TEXT}\n\n{expected_part}"
    # Every call runs and is recorded, also the repeated one.
    assert len(chat_case.read_tool_rows()) == len(changes)


def test_empty_text_of_the_model_is_saved_only_beside_a_change(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(ANSWER_STORY)

    # Act: the first empty answer has no change, so the model is asked again.
    model = _run_task(
        chat_case,
        monkeypatch,
        [_answer(answer_text=""), _change_preview(), _answer(answer_text="")],
    )

    # Assert: the reader sees only our own list.
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.preview_was_updated) == ("ready", True)
    assert read_message_text(answer) == (
        "আপনার উত্তরে যা বদলেছে:\n"
        f"নতুন লেখা:\n- {INCOME_SENTENCE}\n"
        f"বাদ দেওয়া লেখা:\n- {PAPER_SENTENCE}"
    )
    assert len(model.requests) == 3


def test_call_with_a_wrong_form_tells_that_nothing_has_changed(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(PREVIEW_STORY)

    _run_task(
        chat_case, monkeypatch, [_change_preview({"unknown_field": ["x"]}), _answer()]
    )

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.preview_was_updated) == ("ready", False)
    assert read_message_text(answer) == f"{ANSWER_TEXT}\n\nআপনার উত্তরে কিছু বদলানো হয়নি।"
    assert chat_case.read_preview()[0] == PREVIEW_TEXT


def test_tool_gets_only_the_preview_of_the_letter_of_this_answer(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("SECURITY §10a.1")

    # Arrange: the same user and another user have a letter with a preview too.
    async def save_other_previews(engine: AsyncEngine) -> list[UUID]:
        async with create_session_factory(engine)() as session:
            letter = await session.get_one(Letter, chat_case.letter_id)
            own_user_id = letter.user_id
        other_user_id = await save_user(engine, AccountStatus.ACTIVE)
        letter_ids = [uuid4(), uuid4()]
        for user_id, letter_id in zip(
            (own_user_id, other_user_id), letter_ids, strict=True
        ):
            await save_ready_letter(engine, user_id, id=letter_id)
            await save_ready_preview(engine, letter_id, OTHER_PREVIEW_TEXT)
        return letter_ids

    other_letter_ids = chat_case.run(save_other_previews)
    holders: list[ReplyPreviewHolder] = []

    def create_recorded_holder(**values: Any) -> ReplyPreviewHolder:
        holders.append(ReplyPreviewHolder(**values))
        return holders[-1]

    monkeypatch.setattr(
        chat_answer_service, "ReplyPreviewHolder", create_recorded_holder
    )

    # Act
    _run_task(chat_case, monkeypatch, [_change_preview(), _answer()])

    # Assert: one holder, with this letter, and the other previews are untouched.
    assert [holder.letter_id for holder in holders] == [chat_case.letter_id]
    assert holders[0].preview_text == NEW_PREVIEW_TEXT
    # All that the model got, without the other chat and without a tool result.
    assert holders[0].source_texts == (
        LETTER_TEXT,
        "Amtliche Quelle",
        "Gegebener Text",
        EARLIER_QUESTION,
        EARLIER_ANSWER,
        QUESTION,
    )

    async def read_texts(session: AsyncSession) -> dict[UUID, str | None]:
        return {
            row.letter_id: decrypt_text_column_value(
                row.bengali_preview_encrypted,
                "reply_previews",
                "bengali_preview_encrypted",
                row.id,
                TEST_ENCRYPTION_KEYS,
            )
            for row in await session.scalars(select(ReplyPreview))
        }

    texts = asyncio.run(use_own_session(chat_case.database_url, read_texts))
    assert texts == {
        chat_case.letter_id: NEW_PREVIEW_TEXT,
        **dict.fromkeys(other_letter_ids, OTHER_PREVIEW_TEXT),
    }


def test_new_questions_with_the_same_text_keep_the_time_of_the_text(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("MEMORY D-336")

    _run_task(
        chat_case,
        monkeypatch,
        [_change_preview({"answered_questions": [OPEN_QUESTION]}), _answer()],
    )

    # A new time would make the German letter look outdated.
    assert chat_case.read_answer().preview_was_updated is True
    assert chat_case.read_preview() == (PREVIEW_TEXT, [], OLD_CHANGE_TIME)


# --- A changed sentence that has lost a value ---

LOSING_CHANGE = _replace(OTHER_INCOME_SENTENCE, INCOME_SENTENCE)


def _store_preview_with_500_euro(case: _ChatCase) -> None:
    async def write(session: AsyncSession) -> None:
        await _write_preview(
            session, case.preview_id, OTHER_PREVIEW_TEXT, [OPEN_QUESTION]
        )

    asyncio.run(use_own_session(case.database_url, write))


def _read_tool_result(model: ScriptedModel, request_number: int) -> str:
    message = model.requests[request_number].messages[-1]
    assert isinstance(message, LlmToolResultsMessage)
    [tool_result] = message.tool_results
    assert tool_result.is_error is False
    return tool_result.content


def test_preview_that_lost_a_value_is_never_saved(
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOST_VALUE_STORY)
    _store_preview_with_500_euro(chat_case)

    # Act: 500 is not there any more, and the model does not say so.
    with caplog.at_level(logging.DEBUG, logger="app"):
        model = _run_task(
            chat_case,
            monkeypatch,
            [_change_preview(LOSING_CHANGE | {"removed_values": ["70"]}), _answer()],
        )

    # Assert: the answer is saved, and the preview is the old one.
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.preview_was_updated) == ("ready", False)
    assert chat_case.read_preview() == (
        OTHER_PREVIEW_TEXT,
        [OPEN_QUESTION],
        OLD_CHANGE_TIME,
    )
    tool_result = _read_tool_result(model, 1)
    assert '"updated": false' in tool_result
    assert '"reason": "values_missing", "missing_values": ["500"]' in tool_result
    # The check has worked, so the tool row is no error.
    assert chat_case.read_tool_rows() == [
        ("update_reply_preview", "chat_answer", 1, True)
    ]

    # Assert: no value stands in any log line.
    log_text = str([vars(record) for record in _get_app_records(caplog)])
    assert log_text != "[]"
    assert "missing_values" not in log_text
    assert '"500"' not in log_text
    assert "ইউরো" not in log_text


@pytest.mark.parametrize(
    ("second_sentence", "removed_values"),
    [
        pytest.param(INCOME_SENTENCE, ["500 ইউরো"], id="named-as-removed"),
        pytest.param("আয় ৪৫০ ইউরো, আগে 500,00 €।", [], id="put-back"),
    ],
)
def test_corrected_call_after_a_lost_value_is_saved(
    second_sentence: str,
    removed_values: list[str],
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(LOST_VALUE_STORY)
    _store_preview_with_500_euro(chat_case)

    model = _run_task(
        chat_case,
        monkeypatch,
        [
            _change_preview(LOSING_CHANGE, "first"),
            _change_preview(
                _replace(OTHER_INCOME_SENTENCE, second_sentence)
                | {"removed_values": removed_values},
                "second",
            ),
            _answer(),
        ],
    )

    assert '"updated": false' in _read_tool_result(model, 1)
    assert '"updated": true' in _read_tool_result(model, 2)
    assert chat_case.read_answer().preview_was_updated is True
    assert chat_case.read_preview()[0] == OTHER_PREVIEW_TEXT.replace(
        OTHER_INCOME_SENTENCE, second_sentence
    )


def test_refused_preview_again_and_again_ends_with_the_last_round(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(LOST_VALUE_STORY)
    _store_preview_with_500_euro(chat_case)

    # Act: five rounds with tools, then the round without them.
    model = _run_task(
        chat_case,
        monkeypatch,
        [
            *(_change_preview(LOSING_CHANGE, f"call-{number}") for number in range(5)),
            _answer(),
        ],
    )

    # Assert: each call runs, gets the reason again and changes nothing.
    assert [request.tool_calls_allowed for request in model.requests] == [
        *([True] * 5),
        False,
    ]
    for request_number in range(1, 6):
        assert '"values_missing"' in _read_tool_result(model, request_number)
    assert len(chat_case.read_tool_rows()) == 5
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.preview_was_updated) == ("ready", False)
    assert chat_case.read_preview()[0] == OTHER_PREVIEW_TEXT


def test_deadline_that_only_a_tool_has_given_never_gets_into_the_preview(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(NEW_VALUE_STORY)

    # Arrange: the user has corrected the deadline, but not in this chat.
    async def correct_deadline(session: AsyncSession) -> None:
        letter = await session.get_one(Letter, chat_case.letter_id)
        letter.user_deadline = date(2027, 1, 29)

    asyncio.run(use_own_session(chat_case.database_url, correct_deadline))

    # Act
    model = _run_task(
        chat_case,
        monkeypatch,
        [
            ask_for_tools(
                create_tool_call(
                    "details", tool_name="get_letter_details", tool_input={}
                )
            ),
            _change_preview(_replace(PAPER_SENTENCE, "আমি 29.01.2027 তারিখে পাঠাব।")),
            _answer(),
        ],
    )

    # Assert: the model has read the date, but nobody has named it.
    assert "2027-01-29" in _read_tool_result(model, 1)
    tool_result = _read_tool_result(model, 2)
    assert '"value_not_named"' in tool_result
    assert '"unnamed_values": ["29.01.2027"]' in tool_result
    assert chat_case.read_answer().preview_was_updated is False
    assert chat_case.read_preview()[0] == PREVIEW_TEXT


def test_complete_text_is_built_before_the_answer_is_locked(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAVE_STORY)
    steps: list[tuple[str, int]] = []
    lock_answer = repository.lock_chat_message

    def build_recorded_text(*args: Any, **values: Any) -> str:
        steps.append(("text", threading.get_ident()))
        return build_complete_answer_text(*args, **values)

    async def lock_recorded_answer(*args: Any) -> LetterChatMessage | None:
        steps.append(("lock", threading.get_ident()))
        return await lock_answer(*args)

    monkeypatch.setattr(
        chat_answer_service, "build_complete_answer_text", build_recorded_text
    )
    monkeypatch.setattr(repository, "lock_chat_message", lock_recorded_answer)

    _run_task(chat_case, monkeypatch, [_change_preview(), _answer()])

    assert [name for name, _ in steps] == ["text", "lock"]
    # Two threads: the event loop goes on while the text is built.
    assert len({thread_id for _, thread_id in steps}) == 2
    assert chat_case.read_answer().processing_status == "ready"


# --- The preview changes while the model works ---


async def _write_preview(
    session: AsyncSession, preview_id: UUID, preview_text: str, questions: list[str]
) -> None:
    # The same values give other bytes each time, as with a new key.
    await session.execute(
        update(ReplyPreview)
        .where(ReplyPreview.id == preview_id)
        .values(
            bengali_preview_encrypted=encrypt_text_column_value(
                preview_text,
                "reply_previews",
                "bengali_preview_encrypted",
                preview_id,
                TEST_ENCRYPTION_KEYS,
            ),
            open_questions_encrypted=encrypt_json_column_value(
                list(questions),
                "reply_previews",
                "open_questions_encrypted",
                preview_id,
                TEST_ENCRYPTION_KEYS,
            ),
        )
    )


def _change_the_preview_elsewhere(case: _ChatCase, change: str) -> WhileWorking:
    async def change_preview(session: AsyncSession) -> None:
        if change == "text":
            await _write_preview(
                session, case.preview_id, OTHER_PREVIEW_TEXT, [OPEN_QUESTION]
            )
        elif change == "questions":
            await _write_preview(session, case.preview_id, PREVIEW_TEXT, [])
        elif change == "new key":
            await _write_preview(
                session, case.preview_id, PREVIEW_TEXT, [OPEN_QUESTION]
            )
        elif change == "status":
            await session.execute(
                update(ReplyPreview).values(
                    generation_status="queued",
                    bengali_preview_encrypted=None,
                    open_questions_encrypted=None,
                    text_changed_at=None,
                )
            )
        else:
            await session.execute(delete(ReplyPreview))

    async def run() -> None:
        await use_own_session(case.database_url, change_preview)
        if change == "deleted and new":
            engine = create_database_engine(case.database_url)
            try:
                # The same content, but another row: another authority wrote it.
                await save_ready_preview(
                    engine, case.letter_id, PREVIEW_TEXT, [OPEN_QUESTION]
                )
            finally:
                await engine.dispose()

    return run


@pytest.mark.parametrize(
    "change", ["text", "questions", "status", "deleted", "deleted and new"]
)
def test_changed_preview_is_never_overwritten(
    change: str,
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(PREVIEW_STORY)
    change_elsewhere = _change_the_preview_elsewhere(chat_case, change)

    # Act: the change comes after the model has written its new preview.
    with caplog.at_level(logging.INFO, logger="app"):
        model = _run_task(
            chat_case,
            monkeypatch,
            [
                _change_preview(),
                _answer(while_working=change_elsewhere),
            ],
        )

    # Assert: no second run by itself, and nothing but the cost is saved.
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == (
        "failed",
        "preview_changed",
    )
    assert answer.message_text_encrypted is None
    assert answer.preview_was_updated is False
    assert len(model.requests) == 2
    assert len(chat_case.read_token_rows()) == 2
    if change not in {"deleted", "status"}:
        assert chat_case.read_preview()[0] == (
            OTHER_PREVIEW_TEXT if change == "text" else PREVIEW_TEXT
        )

    # Assert: it is no error of the app.
    assert [
        record.levelname
        for record in _get_app_records(caplog)
        if record.levelno > logging.INFO
    ] == []
    codes = [vars(record).get("error_code") for record in _get_app_records(caplog)]
    assert codes.count("preview_changed") == 1


def test_preview_of_a_letter_of_another_user_is_never_saved(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("SECURITY §10a.1")

    async def give_letter_to_another_user() -> None:
        engine = create_database_engine(chat_case.database_url)
        try:
            other_user_id = await save_user(engine, AccountStatus.ACTIVE)
            async with create_session_factory(engine).begin() as session:
                await session.execute(update(Letter).values(user_id=other_user_id))
        finally:
            await engine.dispose()

    model = _run_task(
        chat_case,
        monkeypatch,
        [_change_preview(), _answer(while_working=give_letter_to_another_user)],
    )

    assert model.unused_step_count == 0
    assert chat_case.read_preview() == (PREVIEW_TEXT, [OPEN_QUESTION], OLD_CHANGE_TIME)
    answer = chat_case.read_answer()
    assert answer.message_text_encrypted is None
    assert answer.preview_was_updated is False


def test_new_key_of_the_preview_is_no_change(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("SECURITY §5.3")
    change_elsewhere = _change_the_preview_elsewhere(chat_case, "new key")

    _run_task(
        chat_case,
        monkeypatch,
        [_change_preview(), _answer(while_working=change_elsewhere)],
    )

    assert chat_case.read_answer().processing_status == "ready"
    assert chat_case.read_preview()[0] == NEW_PREVIEW_TEXT


def test_answer_without_a_new_preview_is_saved_beside_a_changed_one(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(PREVIEW_STORY)
    change_elsewhere = _change_the_preview_elsewhere(chat_case, "text")

    _run_task(chat_case, monkeypatch, [_answer(while_working=change_elsewhere)])

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.preview_was_updated) == ("ready", False)
    assert chat_case.read_preview()[0] == OTHER_PREVIEW_TEXT


def test_answer_without_a_ready_preview_costs_nothing(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(PREVIEW_STORY)
    asyncio.run(_run(_change_the_preview_elsewhere(chat_case, "deleted")))

    model = _run_task(chat_case, monkeypatch, [])

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == (
        "failed",
        "preview_changed",
    )
    assert model.requests == []
    assert chat_case.read_token_rows() == []


async def _run(function: WhileWorking) -> None:
    await function()


# --- The letter or the run goes away while the model works ---


# A change of the authority (T-281) deletes the chat, but not the letter.
@pytest.mark.parametrize("deleted_model", [Letter, LetterChatMessage])
def test_deleted_letter_or_chat_ends_the_work_quietly_and_keeps_its_cost(
    deleted_model: type[Letter | LetterChatMessage],
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.9")

    async def delete_rows(session: AsyncSession) -> None:
        await session.execute(delete(deleted_model))

    async def delete_elsewhere() -> None:
        await use_own_session(chat_case.database_url, delete_rows)

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        _run_task(
            chat_case,
            monkeypatch,
            [
                _change_preview(),
                _answer(while_working=delete_elsewhere),
            ],
        )

    # Assert
    rows = chat_case.run(lambda engine: list_chat_rows(engine, chat_case.letter_id))
    assert rows == []
    assert len(chat_case.read_token_rows()) == 2
    [record] = _get_app_records(caplog)
    assert record.levelname == "INFO"
    assert vars(record).get("reason") == "row_deleted"
    # Our own check found it, not an error in the code after it.
    assert vars(record).get("error_type") is None


def test_deleted_account_ends_the_work_quietly_and_keeps_its_cost(
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("PRD H-05")

    # The database part of the real deletion, while the model works.
    async def delete_account(session: AsyncSession) -> None:
        user_id = await session.scalar(
            select(Letter.user_id).where(Letter.id == chat_case.letter_id)
        )
        assert user_id is not None
        await users_repository.lock_account(session, user_id, is_shared=False)
        await users_repository.set_account_deleted(session, user_id, datetime.now(UTC))
        await letters_service.delete_all_letters_of_user(session, user_id)

    async def delete_elsewhere() -> None:
        await use_own_session(chat_case.database_url, delete_account)

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        _run_task(
            chat_case,
            monkeypatch,
            [_change_preview(), _answer(while_working=delete_elsewhere)],
        )

    # Assert
    rows = chat_case.run(lambda engine: list_chat_rows(engine, chat_case.letter_id))
    assert rows == []
    assert len(chat_case.read_token_rows()) == 2
    [record] = _get_app_records(caplog)
    assert vars(record).get("reason") == "row_deleted"


def test_answer_that_is_gone_before_the_reading_stops_the_work(
    chat_case: _ChatCase,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.9")

    # The deletion came between the start of the task and its first read.
    async def answer_unknown_message(engine: AsyncEngine) -> WorkStopReason:
        session_factory = create_session_factory(engine)
        tools = replace(
            replies_tasks.build_chat_answer_tools(get_settings()),
            session_factory=session_factory,
        )
        async with session_factory() as session:
            with pytest.raises(BackgroundWorkStoppedError) as error:
                await chat_answer_service.answer_chat_message(
                    session, uuid4(), tools=tools
                )
        return error.value.reason

    assert chat_case.run(answer_unknown_message) == WorkStopReason.ROW_DELETED


def test_unknown_letter_gives_nothing_for_the_chat(chat_case: _ChatCase) -> None:
    allure.dynamic.story("ARCHITECTURE §7.2")

    async def find_unknown_letter(session: AsyncSession) -> LetterForChat | None:
        return await find_letter_for_chat(
            session, letter_id=uuid4(), encryption_keys=TEST_ENCRYPTION_KEYS
        )

    letter = asyncio.run(use_own_session(chat_case.database_url, find_unknown_letter))

    assert letter is None


@pytest.mark.parametrize(
    ("changed_values", "reason"),
    [
        pytest.param({"work_start_count": 2}, "other_run", id="started-again"),
        pytest.param(
            {"processing_status": "failed", "error_code": "internal_error"},
            "work_ended",
            id="ended-by-somebody-else",
        ),
        # The answer of another start. It is not the result of this run.
        pytest.param(
            {
                "processing_status": "ready",
                "work_start_count": 2,
                "message_text_encrypted": b"text of the other start",
                "answer_basis": "letter",
            },
            "work_ended",
            id="answered-by-another-start",
        ),
    ],
)
def test_run_that_lost_its_answer_saves_nothing(
    changed_values: dict[str, object],
    reason: str,
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("MEMORY D-274")

    async def change_answer(session: AsyncSession) -> None:
        await session.execute(
            update(LetterChatMessage)
            .where(LetterChatMessage.id == chat_case.answer_id)
            .values(changed_values)
        )

    async def change_elsewhere() -> None:
        await use_own_session(chat_case.database_url, change_answer)

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        _run_task(
            chat_case,
            monkeypatch,
            [
                _change_preview(),
                _answer(while_working=change_elsewhere),
            ],
        )

    # Assert: neither the answer nor the preview is saved.
    answer = chat_case.read_answer()
    assert answer.message_text_encrypted == changed_values.get("message_text_encrypted")
    assert answer.processing_status == changed_values.get(
        "processing_status", "processing"
    )
    assert chat_case.read_preview()[0] == PREVIEW_TEXT
    assert [vars(record).get("reason") for record in _get_app_records(caplog)] == [
        reason
    ]


def test_answer_of_a_killed_worker_is_written_by_the_next_run(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.9")

    # Arrange: the first run was killed in the middle, so its row still says
    # that it is running.
    async def leave_running(session: AsyncSession) -> None:
        await session.execute(
            update(LetterChatMessage)
            .where(LetterChatMessage.id == chat_case.answer_id)
            .values(processing_status="processing", work_start_count=1)
        )

    asyncio.run(use_own_session(chat_case.database_url, leave_running))

    _run_task(chat_case, monkeypatch, [_answer()])

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.work_start_count) == ("ready", 2)


def test_answer_with_too_many_starts_is_not_tried_again(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.9")

    async def use_all_starts(session: AsyncSession) -> None:
        await session.execute(
            update(LetterChatMessage)
            .where(LetterChatMessage.id == chat_case.answer_id)
            .values(
                processing_status="processing", work_start_count=MAXIMUM_WORK_STARTS
            )
        )

    asyncio.run(use_own_session(chat_case.database_url, use_all_starts))

    model = _run_task(chat_case, monkeypatch, [])

    assert model.requests == []
    assert chat_case.read_answer().processing_status == "failed"


# --- Nothing is locked while the model works ---


def test_nothing_is_locked_and_the_cost_is_saved_while_the_model_works(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("MEMORY D-343")
    seen: dict[str, object] = {}

    async def look_from_outside(session: AsyncSession) -> None:
        # `NOWAIT` raises an error for a row that somebody has locked.
        for model in (Letter, ReplyPreview, LetterChatMessage, Transaction):
            await session.execute(select(model.id).with_for_update(nowait=True))
        seen["token_rows"] = len((await session.scalars(select(TokenUsage))).all())
        seen["work_transactions"] = await session.scalar(
            text(
                "SELECT count(*) FROM pg_stat_activity AS activity "
                "JOIN pg_locks AS locks ON locks.pid = activity.pid "
                "WHERE locks.locktype = 'advisory' "
                "AND activity.datname = current_database() "
                "AND activity.state = 'idle in transaction'"
            )
        )

    async def look() -> None:
        await use_own_session(chat_case.database_url, look_from_outside)

    # Act: the second model call looks at the database.
    _run_task(
        chat_case,
        monkeypatch,
        [_change_preview(), _answer(while_working=look)],
    )

    # Assert: the transaction of the work is open, and the first call is saved.
    assert seen == {"token_rows": 1, "work_transactions": 1}
    assert chat_case.read_answer().processing_status == "ready"


# --- An answer that fails ---


def test_unusable_answers_end_as_invalid_llm_output(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("RAG §8.1")

    # Arrange: the model names a source that it never got, also the chunk that
    # is gone. Two tries of the main model and one of the fallback model.
    wrong_answer = _answer("official_sources", [chat_case.missing_chunk_id, uuid4()])

    # Act
    model = _run_task(
        chat_case,
        monkeypatch,
        [_change_preview(), wrong_answer, wrong_answer, wrong_answer],
    )

    # Assert: it is not tried again by itself, and only the cost is saved.
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == (
        "failed",
        "invalid_llm_output",
    )
    assert answer.message_text_encrypted is None
    assert model.unused_step_count == 0
    assert len(chat_case.read_token_rows()) == 4
    assert chat_case.read_preview()[0] == PREVIEW_TEXT


def test_refused_requests_end_as_llm_unavailable(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("RAG §8.1")
    refused = ModelStep(ending=LlmRequestRefusedError("Invented refusal"))

    _run_task(chat_case, monkeypatch, [refused, refused, refused])

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == (
        "failed",
        "llm_unavailable",
    )


def test_loop_without_time_ends_as_llm_unavailable(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.11")
    # Less time than one call needs, so the loop ends before it.
    monkeypatch.setattr(tool_calling, "TOOL_LOOP_TIME_LIMIT_SECONDS", 1.0)

    model = _run_task(chat_case, monkeypatch, [])

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == (
        "failed",
        "llm_unavailable",
    )
    assert model.requests == []


def test_task_has_more_time_than_its_loop() -> None:
    allure.dynamic.story("ARCHITECTURE §7.11")

    # 600 seconds for the loop, and one minute to read and to save.
    assert replies_tasks.CHAT_ANSWER_TIMEOUT_SECONDS == 660
    task = replies_tasks.answer_waiting_chat_message
    assert task.time_limit is not None
    assert task.time_limit > 660


@pytest.mark.parametrize(
    ("second_changes", "expected_preview"),
    [
        pytest.param([], PREVIEW_TEXT, id="no-change"),
        pytest.param(
            [ADDITION],
            PREVIEW_TEXT.replace(PAPER_SENTENCE, f"{PAPER_SENTENCE} {ADDED_SENTENCE}"),
            id="other-change",
        ),
        # In an old holder, this sentence would not be there any more.
        pytest.param([None], NEW_PREVIEW_TEXT, id="same-change"),
    ],
)
def test_whole_loop_runs_again_after_a_temporary_error(
    second_changes: list[dict[str, object] | None],
    expected_preview: str,
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("MEMORY D-342")

    async def do_not_wait(_seconds: float) -> None:
        return None

    monkeypatch.setattr("app.integrations.llm.client.asyncio.sleep", do_not_wait)
    busy = ModelStep(ending=LlmProviderUnavailableError("Invented outage"))
    second_steps = [_change_preview(change) for change in second_changes]

    # Act: both models are busy in the second round. The next run starts from
    # the old preview, so the change of the first run is gone.
    model = _run_task(
        chat_case,
        monkeypatch,
        [_change_preview(), busy, busy, busy, *second_steps, _answer()],
    )

    # Assert
    answer = chat_case.read_answer()
    assert answer.processing_status == "ready"
    assert answer.preview_was_updated is bool(second_changes)
    assert chat_case.read_preview()[0] == expected_preview
    assert model.unused_step_count == 0


# --- Mistakes in our own data ---


def test_question_of_the_letter_chat_fails_until_it_is_built(
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("MEMORY D-274")

    async def move_to_other_chat(session: AsyncSession) -> None:
        await session.execute(
            update(LetterChatMessage)
            .where(LetterChatMessage.id == chat_case.answer_id)
            .values(chat_kind=ChatKind.EXPLANATION)
        )

    asyncio.run(use_own_session(chat_case.database_url, move_to_other_chat))

    with caplog.at_level(logging.INFO, logger="app"):
        model = _run_task(chat_case, monkeypatch, [])

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == ("failed", "internal_error")
    assert model.requests == []
    levels = [record.levelname for record in _get_app_records(caplog)]
    assert levels == ["ERROR"]


def test_answer_without_a_transaction_costs_nothing(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("MEMORY D-333")

    async def remove_transaction(session: AsyncSession) -> None:
        await session.execute(update(Transaction).values(letter_id=None))

    asyncio.run(use_own_session(chat_case.database_url, remove_transaction))

    model = _run_task(chat_case, monkeypatch, [])

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == ("failed", "internal_error")
    assert model.requests == []


# --- A paid answer is not lost ---


@pytest.fixture
def _no_save_pauses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repeated_save, "SAVE_PAUSES_SECONDS", (0.0, 0.0, 0.0))


def _cut_connection_in_save_tries(
    monkeypatch: pytest.MonkeyPatch, broken_tries: int
) -> list[int]:
    # The database really ends the connection of the save.
    save_answer = chat_answer_service._save_answer
    tries: list[int] = []

    async def save_or_lose_connection(
        save_session: AsyncSession, *arguments: object
    ) -> object:
        tries.append(len(tries) + 1)
        if len(tries) <= broken_tries:
            await save_session.execute(
                text("SELECT pg_terminate_backend(pg_backend_pid())")
            )
        return await save_answer(save_session, *arguments)  # type: ignore[arg-type]  # Passed on as they came.

    monkeypatch.setattr(chat_answer_service, "_save_answer", save_or_lose_connection)
    return tries


def _assert_saved_and_paid_once(case: _ChatCase, model: ScriptedModel) -> None:
    answer = case.read_answer()
    assert (answer.processing_status, answer.error_code) == ("ready", None)
    assert read_message_text(answer) == ANSWER_TEXT
    # A second run would count a second start.
    assert answer.work_start_count == 1
    assert len(model.requests) == 1
    assert len(case.read_token_rows()) == 1


def test_cut_connection_of_the_work_loses_no_paid_answer(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAVE_STORY)
    cut_connections: list[object] = []

    async def cut_work_connection(session: AsyncSession) -> None:
        # Only the work holds an advisory lock.
        result = await session.execute(
            text(
                "SELECT pg_terminate_backend(locks.pid) FROM pg_locks AS locks "
                "JOIN pg_database AS databases ON databases.oid = locks.database "
                "WHERE locks.locktype = 'advisory' "
                "AND databases.datname = current_database()"
            )
        )
        cut_connections.extend(result.scalars())

    async def cut() -> None:
        await use_own_session(chat_case.database_url, cut_work_connection)

    model = _run_task(chat_case, monkeypatch, [_answer(while_working=cut)])

    assert cut_connections == [True]
    _assert_saved_and_paid_once(chat_case, model)


@pytest.mark.usefixtures("_no_save_pauses")
def test_second_try_saves_the_answer_without_a_new_model_call(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAVE_STORY)
    tries = _cut_connection_in_save_tries(monkeypatch, broken_tries=1)

    model = _run_task(chat_case, monkeypatch, [_answer()])

    assert tries == [1, 2]
    _assert_saved_and_paid_once(chat_case, model)


@pytest.mark.usefixtures("_no_save_pauses")
def test_answer_that_cannot_be_saved_is_not_paid_again(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAVE_STORY)
    tries = _cut_connection_in_save_tries(monkeypatch, broken_tries=99)

    model = _run_task(chat_case, monkeypatch, [_answer(), _answer()])

    # Four tries, then the end. A second run would ask the model again.
    assert tries == [1, 2, 3, 4]
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == ("failed", "internal_error")
    assert answer.message_text_encrypted is None
    assert len(model.requests) == 1
    assert len(chat_case.read_token_rows()) == 1


@pytest.mark.usefixtures("_no_save_pauses")
def test_answer_waits_for_a_request_that_holds_the_letter(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAVE_STORY)
    monkeypatch.setattr(repeated_save, "SAVE_LOCK_TIMEOUT", timedelta(milliseconds=100))
    lock_rows = chat_answer_service._lock_letter_and_answer
    request_engine = create_database_engine(chat_case.database_url)
    request_session = create_session_factory(request_engine)()
    results: list[str] = []

    async def hold_letter() -> None:
        await request_session.execute(select(Letter.id).with_for_update())

    async def lock_and_free_the_letter(
        save_session: AsyncSession, *arguments: object
    ) -> LetterChatMessage:
        try:
            answer = await lock_rows(save_session, *arguments)  # type: ignore[arg-type]  # Passed on as they came.
        except DBAPIError as error:
            results.append(str(getattr(error.orig, "sqlstate", None)))
            # The request ends only after the first try has given up.
            await request_session.rollback()
            await request_session.close()
            await request_engine.dispose()
            raise
        results.append("locked")
        return answer

    monkeypatch.setattr(
        chat_answer_service, "_lock_letter_and_answer", lock_and_free_the_letter
    )

    model = _run_task(chat_case, monkeypatch, [_answer(while_working=hold_letter)])

    # 55P03: the lock was not free in time.
    assert results == ["55P03", "locked"]
    _assert_saved_and_paid_once(chat_case, model)


@pytest.mark.usefixtures("_no_save_pauses")
@pytest.mark.parametrize("change", [None, "text"])
def test_commit_without_a_confirmation_ends_quietly(
    change: str | None,
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(SAVE_STORY)
    commits: list[str] = []

    @asynccontextmanager
    async def lose_first_confirmation(
        session_factory: async_sessionmaker[AsyncSession], *, lock_timeout: timedelta
    ) -> AsyncIterator[AsyncSession]:
        async with open_own_transaction(
            session_factory, lock_timeout=lock_timeout
        ) as session:
            yield session
        commits.append("committed")
        raise ConnectionResetError("Invented loss of the confirmation")

    monkeypatch.setattr(repeated_save, "open_own_transaction", lose_first_confirmation)
    steps = [_answer()]
    if change is not None:
        # The same for an answer that ends as failed.
        change_elsewhere = _change_the_preview_elsewhere(chat_case, change)
        steps = [
            _change_preview(),
            _answer(while_working=change_elsewhere),
        ]

    with caplog.at_level(logging.INFO, logger="app"):
        model = _run_task(chat_case, monkeypatch, steps)

    # The second try finds the end of the first one and changes nothing.
    assert commits == ["committed"]
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == (
        ("ready", None) if change is None else ("failed", "preview_changed")
    )
    assert answer.work_start_count == 1
    assert len(model.requests) == len(steps)
    reasons = [vars(record).get("reason") for record in _get_app_records(caplog)]
    assert reasons == [None, "result_saved" if change is None else "work_ended"]


def test_late_error_never_makes_a_ready_answer_failed(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAVE_STORY)

    async def save_and_fail(*arguments: object) -> None:
        await save_in_own_transaction(*arguments)  # type: ignore[arg-type]  # Passed on as they came.
        raise RuntimeError("Invented error after the commit")

    monkeypatch.setattr(chat_answer_service, "save_in_own_transaction", save_and_fail)

    model = _run_task(chat_case, monkeypatch, [_answer()])

    _assert_saved_and_paid_once(chat_case, model)


def test_transaction_of_the_work_holds_no_lock_that_the_save_needs(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAVE_STORY)
    seen_locks: set[tuple[str, str]] = set()

    async def read_locks(session: AsyncSession) -> None:
        rows = await session.execute(
            text(
                "SELECT locktype, mode FROM pg_locks WHERE pid IN ("
                "SELECT locks.pid FROM pg_locks AS locks "
                "JOIN pg_database AS databases ON databases.oid = locks.database "
                "WHERE locks.locktype = 'advisory' "
                "AND databases.datname = current_database())"
            )
        )
        seen_locks.update((row.locktype, row.mode) for row in rows)

    async def look() -> None:
        await use_own_session(chat_case.database_url, read_locks)

    _run_task(chat_case, monkeypatch, [_answer(while_working=look)])

    # A lock on a row or a change of a row would show another mode on a table.
    assert ("advisory", "ExclusiveLock") in seen_locks
    assert {mode for locktype, mode in seen_locks if locktype == "relation"} == {
        "AccessShareLock"
    }
    assert {locktype for locktype, _ in seen_locks} == {
        "advisory",
        "relation",
        "virtualxid",
    }
    assert chat_case.read_answer().processing_status == "ready"


def test_failed_end_frees_the_work_before_the_user_can_try_again(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAVE_STORY)
    save_failure = chat_answer_service._save_failure
    work_locks: list[object] = []

    async def count_work_locks(session: AsyncSession) -> None:
        work_locks.append(
            await session.scalar(
                text(
                    "SELECT count(*) FROM pg_locks AS locks "
                    "JOIN pg_database AS databases ON databases.oid = locks.database "
                    "WHERE locks.locktype = 'advisory' "
                    "AND databases.datname = current_database()"
                )
            )
        )

    async def save_failure_and_look(*arguments: object) -> None:
        await use_own_session(chat_case.database_url, count_work_locks)
        await save_failure(*arguments)  # type: ignore[arg-type]  # Passed on as they came.
        await use_own_session(chat_case.database_url, count_work_locks)

    monkeypatch.setattr(chat_answer_service, "_save_failure", save_failure_and_look)
    change_elsewhere = _change_the_preview_elsewhere(chat_case, "text")

    _run_task(
        chat_case,
        monkeypatch,
        [_change_preview(), _answer(while_working=change_elsewhere)],
    )

    # The second look is still before the commit. With the lock, the task of a
    # quick retry would stop, and the user would wait for the job for stuck work.
    assert work_locks == [1, 0]
    assert chat_case.read_answer().error_code == "preview_changed"


def _keep_work_sessions(monkeypatch: pytest.MonkeyPatch) -> list[AsyncSession]:
    work_sessions: list[AsyncSession] = []

    async def keep_session(session: AsyncSession, **options: Any) -> None:
        work_sessions.append(session)
        await do_background_work(session, **options)

    def run_with_short_limit(
        service_function: Any, *, timeout_seconds: float
    ) -> object:
        # Work that hangs ends after a few seconds here, not after 660 seconds.
        short_limit = min(timeout_seconds, HANGING_WORK_SECONDS)
        result: object = run_async(service_function, timeout_seconds=short_limit)
        return result

    monkeypatch.setattr(background_tasks, "do_background_work", keep_session)
    monkeypatch.setattr(background_tasks, "run_async", run_with_short_limit)
    return work_sessions


def test_silent_connection_after_the_save_does_not_hold_the_task(
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(SAVE_STORY)
    work_sessions = _keep_work_sessions(monkeypatch)
    statuses_at_the_end: list[str] = []

    async def read_status(session: AsyncSession) -> None:
        answer = await session.get_one(LetterChatMessage, chat_case.answer_id)
        statuses_at_the_end.append(answer.processing_status)

    async def save_and_lose_the_work_connection(*arguments: Any) -> object:
        result: object = await save_in_own_transaction(*arguments)
        await use_own_session(chat_case.database_url, read_status)
        # From now on the driver never sees an answer of the database, and no
        # error tells it.
        [work_session] = work_sessions
        raw_connection = await (await work_session.connection()).get_raw_connection()
        driver_connection: Any = raw_connection.driver_connection
        driver_connection._transport.pause_reading()
        return result

    monkeypatch.setattr(
        chat_answer_service,
        "save_in_own_transaction",
        save_and_lose_the_work_connection,
    )

    # Act
    start_time = time.monotonic()
    with caplog.at_level(logging.INFO, logger="app"):
        model = _run_task(chat_case, monkeypatch, [_answer()])
    seconds = time.monotonic() - start_time

    # Assert: the user has the answer, and the log says so.
    assert statuses_at_the_end == ["ready"]
    _assert_saved_and_paid_once(chat_case, model)
    assert seconds < HANGING_WORK_SECONDS
    records = _get_app_records(caplog)
    assert [(record.levelname, record.getMessage()) for record in records] == [
        ("WARNING", "The session of a chat answer could not be released"),
        ("INFO", "A background task has saved its result"),
    ]
    assert vars(records[0]).get("error_type") == "TimeoutError"
    assert vars(records[1]).get("reason") == "result_saved"


def test_work_is_released_only_after_the_answer_is_saved(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAVE_STORY)
    release = chat_answer_service._release_work_session
    statuses: list[str] = []

    async def read_status(session: AsyncSession) -> None:
        answer = await session.get_one(LetterChatMessage, chat_case.answer_id)
        statuses.append(answer.processing_status)

    async def look_and_release(work_session: AsyncSession, answer_id: UUID) -> None:
        # Another connection sees only what is committed.
        await use_own_session(chat_case.database_url, read_status)
        await release(work_session, answer_id)

    monkeypatch.setattr(chat_answer_service, "_release_work_session", look_and_release)

    model = _run_task(chat_case, monkeypatch, [_answer()])

    assert statuses == ["ready"]
    _assert_saved_and_paid_once(chat_case, model)


def test_quick_retry_runs_while_the_failed_run_still_ends(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAVE_STORY)
    second_run_asks_model = threading.Event()
    first_run_has_ended = threading.Event()
    save_calls: list[str] = []
    second_runs: list[Future[object]] = []
    waits: list[bool] = []

    async def retry_as_user(session: AsyncSession) -> None:
        letter = await session.get_one(Letter, chat_case.letter_id)
        await retry_reply_chat_answer(
            session,
            user_id=letter.user_id,
            letter_id=letter.id,
            chat_message_id=chat_case.answer_id,
            letter_usage_limit=TEST_LETTER_USAGE_LIMIT,
            task_sender=RecordedTaskSender(),
        )

    def run_second_task() -> object:
        return replies_tasks.answer_waiting_chat_message.apply(
            args=(str(chat_case.answer_id),), throw=False
        ).state

    async def save_and_retry_at_once(*arguments: Any) -> object:
        result: object = await save_in_own_transaction(*arguments)
        save_calls.append("saved")
        if len(save_calls) == 1:
            # The first run has committed its failed end, but it has not ended.
            await use_own_session(chat_case.database_url, retry_as_user)
            second_runs.append(executor.submit(run_second_task))
            waits.append(
                await asyncio.to_thread(
                    second_run_asks_model.wait, HANGING_WORK_SECONDS
                )
            )
        return result

    async def wait_for_the_end_of_the_first_run() -> None:
        second_run_asks_model.set()
        waits.append(
            await asyncio.to_thread(first_run_has_ended.wait, HANGING_WORK_SECONDS)
        )

    monkeypatch.setattr(
        chat_answer_service, "save_in_own_transaction", save_and_retry_at_once
    )
    change_elsewhere = _change_the_preview_elsewhere(chat_case, "text")

    # Act
    with ThreadPoolExecutor(max_workers=1) as executor:
        model = _run_task(
            chat_case,
            monkeypatch,
            [
                _change_preview(),
                _answer(while_working=change_elsewhere),
                _answer(while_working=wait_for_the_end_of_the_first_run),
            ],
        )
        # The first run is over now, and the second one is still at work.
        answer_after_first_run = chat_case.read_answer()
        first_run_has_ended.set()
        [second_run] = second_runs
        second_state = second_run.result(timeout=HANGING_WORK_SECONDS)

    # Assert
    assert waits == [True, True]
    assert (
        answer_after_first_run.processing_status,
        answer_after_first_run.error_code,
        answer_after_first_run.work_start_count,
    ) == ("processing", None, 1)
    assert second_state == states.SUCCESS
    assert model.unused_step_count == 0
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == ("ready", None)
    assert read_message_text(answer) == ANSWER_TEXT
    assert answer.work_start_count == 1
    # The change of the user stays, and the failed run has written nothing.
    assert chat_case.read_preview()[0] == OTHER_PREVIEW_TEXT


# --- The usage limit of the letter ---


def _set_usage_limit(monkeypatch: pytest.MonkeyPatch, max_units: int) -> None:
    monkeypatch.setattr(
        LetterUsageLimit,
        "from_settings",
        lambda settings: LetterUsageLimit(
            max_units=max_units, assumed_units_per_unclear_call=50_000
        ),
    )


def _save_used_units(case: _ChatCase, input_tokens: int) -> None:
    async def save(session: AsyncSession) -> None:
        transaction_id = (await session.scalars(select(Transaction.id))).one()
        session.add(
            build_token_usage(
                transaction_id=transaction_id,
                input_tokens=input_tokens,
                output_tokens=0,
                token_counts_complete=True,
            )
        )

    asyncio.run(use_own_session(case.database_url, save))


@pytest.mark.parametrize("used_units", [1_000, 1_001])
def test_answer_at_the_usage_limit_ends_without_a_model_call(
    used_units: int, chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(USAGE_STORY)
    _set_usage_limit(monkeypatch, 1_000)
    _save_used_units(chat_case, used_units)

    model = _run_task(chat_case, monkeypatch, [_answer()])

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == (
        "failed",
        "letter_usage_limit_reached",
    )
    # No paid call, no second start and no new cost.
    assert model.requests == []
    assert answer.work_start_count == 1
    assert len(chat_case.read_token_rows()) == 1
    assert chat_case.read_preview()[0] == PREVIEW_TEXT


def test_answer_one_unit_below_the_usage_limit_is_written(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(USAGE_STORY)
    _set_usage_limit(monkeypatch, 1_000)
    _save_used_units(chat_case, 999)

    model = _run_task(chat_case, monkeypatch, [_answer()])

    assert chat_case.read_answer().processing_status == "ready"
    assert len(model.requests) == 1


@pytest.mark.parametrize(("missing_units", "may_use_tools"), [(0, False), (1, True)])
def test_usage_limit_between_two_rounds_takes_the_tools_away(
    missing_units: int,
    may_use_tools: bool,
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    first_round = _change_preview()
    assert isinstance(first_round.ending, LlmResult)
    first_round_units = (
        first_round.ending.input_tokens + 5 * first_round.ending.output_tokens
    )
    _set_usage_limit(monkeypatch, first_round_units + missing_units)

    model = _run_task(chat_case, monkeypatch, [first_round, _answer()])

    # The answer of the last round is saved in both cases.
    assert [request.tool_calls_allowed for request in model.requests] == [
        True,
        may_use_tools,
    ]
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.preview_was_updated) == ("ready", True)


# --- The history of the chat ---


def test_model_gets_exactly_the_newest_messages_up_to_the_limit(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("RAG §7.3")

    # Arrange: seven finished messages before the question, and a limit of three.
    async def ask_more(engine: AsyncEngine) -> UUID:
        async with create_session_factory(engine).begin() as session:
            await session.execute(
                delete(LetterChatMessage).where(
                    LetterChatMessage.id == chat_case.answer_id
                )
            )
        for number in range(1, 5):
            await save_ready_chat_message(
                engine,
                chat_case.letter_id,
                ChatSenderRole.USER if number % 2 else ChatSenderRole.ASSISTANT,
                f"Nachricht {number}.",
            )
        await save_ready_chat_message(
            engine, chat_case.letter_id, ChatSenderRole.USER, "Letzte Frage."
        )
        return await save_answer_without_text(
            engine, chat_case.letter_id, ChatMessageStatus.QUEUED
        )

    case = replace(chat_case, answer_id=chat_case.run(ask_more))
    build_tools = replies_tasks.build_chat_answer_tools
    monkeypatch.setattr(
        replies_tasks,
        "build_chat_answer_tools",
        lambda settings: replace(build_tools(settings), history_message_limit=3),
    )

    model = _run_task(case, monkeypatch, [_answer()])

    message = _read_first_message(model)
    texts = [
        EARLIER_QUESTION,
        EARLIER_ANSWER,
        QUESTION,
        *(f"Nachricht {number}." for number in range(1, 5)),
        "Letzte Frage.",
    ]
    assert [message.count(text) for text in texts] == [0, 0, 0, 0, 1, 1, 1, 1]


# --- Privacy ---


def test_no_text_reaches_a_log_line_an_error_or_a_repr(
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(PRIVACY_STORY)
    seen_representations: list[str] = []
    save_answer = chat_answer_service._save_answer

    async def save_and_keep_representations(*arguments: object) -> None:
        seen_representations.extend(repr(argument) for argument in arguments)
        await save_answer(*arguments)  # type: ignore[arg-type]  # Passed on as they came.
        raise RuntimeError("Invented error after the saving")

    monkeypatch.setattr(
        chat_answer_service, "_save_answer", save_and_keep_representations
    )

    # Act: an error at the worst place, when every text is in memory.
    with caplog.at_level(logging.DEBUG, logger="app"):
        _run_task(
            chat_case,
            monkeypatch,
            [_search(), _change_preview(), _answer()],
        )

    # Assert: the rollback took everything back except the cost.
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == ("failed", "internal_error")
    assert chat_case.read_preview()[0] == PREVIEW_TEXT
    assert len(chat_case.read_token_rows()) == 4
    formatter = logging.Formatter()
    output = " ".join(
        [
            *(str(vars(record)) for record in caplog.records),
            *(formatter.format(record) for record in caplog.records),
            *seen_representations,
        ]
    )
    assert "Invented error after the saving" in output
    for secret_text in (
        LETTER_TEXT,
        QUESTION,
        EARLIER_QUESTION,
        EARLIER_ANSWER,
        ANSWER_TEXT,
        "আমি কাগজ পরে পাঠাব।",
        "আমার আয় ৪৫০ ইউরো।",
        OPEN_QUESTION,
    ):
        assert secret_text not in output


def test_tools_of_the_answer_show_no_key_in_their_repr(
    chat_case: _ChatCase,
) -> None:
    allure.dynamic.story(PRIVACY_STORY)

    # The runtime of the worker is started, so the real builder works.
    tools = replies_tasks.build_chat_answer_tools(get_settings())

    assert isinstance(tools, ChatAnswerTools)
    assert repr(tools).startswith("<app.features.replies.chat_answer_service")
    assert [tool.name for tool in tools.step_tools.tools] == [
        "search_official_sources",
        "get_letter_details",
        "update_reply_preview",
    ]
    assert tools.prompt_file.prompt_version == PROMPT_VERSION


def test_task_ends_without_an_error_state(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(ANSWER_STORY)
    model = ScriptedModel([_answer()])
    monkeypatch.setattr(
        replies_tasks, "build_llm_client", lambda settings: create_loop_client(model)
    )

    result = replies_tasks.answer_waiting_chat_message.apply(
        args=(str(chat_case.answer_id),), throw=False
    )

    assert result.state == states.SUCCESS
    assert result.result is None
