"""Task tests: the AI answers a question of the letter chat (T-416).

The real task runs on the TestDB with a scripted model. What both chats share has
its detailed tests in `test_answer_chat_message.py`. Here is what differs, and
one proof for each shared rule that costs money or data when it is missing.
"""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from uuid import UUID, uuid4

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core import repeated_save
from app.core.database import create_database_engine
from app.core.encryption import EncryptionKeys, encrypt_text_column_value
from app.core.letter_usage_limit import LetterUsageLimit
from app.features.letters.constants import LetterKind
from app.features.letters.models import Letter, LetterExplanation
from app.features.replies import chat_answer_service
from app.features.replies import tasks as replies_tasks
from app.features.replies.constants import ChatKind, ChatMessageStatus, ChatSenderRole
from app.features.replies.models import LetterChatMessage, ReplyPreview
from app.features.transactions.models import LlmToolCall, TokenUsage, Transaction
from app.features.users.constants import AccountStatus
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm.base import (
    LlmRequest,
    LlmTextPart,
    LlmToolResultsMessage,
    LlmUserMessage,
)
from app.integrations.llm.prompt_files import PromptStep, load_prompt_file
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
from tests.support.repeated_saves import cut_connection_in_save_tries
from tests.support.reply_chat_requests import (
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

ANSWER_STORY = "PRD E-14"
SAVE_STORY = "MEMORY D-346 (save)"
USAGE_STORY = "MEMORY D-346 (usage limit)"

LETTER_TEXT = "Geheimer Brief an Rahim Uddin, Antwort bis 14.01.2027"
SUMMARY = "এই চিঠিতে আয়ের কাগজ চাওয়া হয়েছে।"
ACTION = "আয়ের প্রমাণ পাঠান"
NEEDED_DOCUMENT = "Lohnabrechnung für März"
REPLY_NEEDED_REASON = "অফিস একটি উত্তর চায়।"
UNCERTAINTY_NOTE = "টাকার অঙ্ক স্পষ্ট নয়।"
EARLIER_QUESTION = "Alte Brieffrage"
EARLIER_ANSWER = "পুরোনো ব্যাখ্যা"
QUESTION = "Bis wann muss ich antworten?"
ANSWER_TEXT = "আপনাকে 29.01.2027 তারিখের মধ্যে উত্তর দিতে হবে।"
PREVIEW_TEXT = "উদ্দেশ্য:\nগোপন উত্তর।"
OPEN_QUESTION = "আপনার আয় কত?"
AI_DEADLINE = date(2027, 1, 14)
USER_DEADLINE = date(2027, 1, 29)
PROMPT_VERSION = "explanation_chat_v1"
EXPLANATION = ChatKind.EXPLANATION
REPLY = ChatKind.REPLY


@dataclass(frozen=True, kw_only=True)
class _ChatCase:
    database_url: SecretStr
    letter_id: UUID
    answer_id: UUID
    given_chunk_id: UUID
    searched_chunk_id: UUID

    def use[ResultType](
        self, session_function: Callable[[AsyncSession], Awaitable[ResultType]]
    ) -> ResultType:
        return asyncio.run(use_own_session(self.database_url, session_function))

    def read_answer(self) -> LetterChatMessage:
        async def read(session: AsyncSession) -> LetterChatMessage:
            return await session.get_one(LetterChatMessage, self.answer_id)

        return self.use(read)

    def read_token_rows(self) -> list[tuple[str, str | None, int | None]]:
        async def read(session: AsyncSession) -> list[TokenUsage]:
            return list(
                await session.scalars(
                    select(TokenUsage).order_by(TokenUsage.created_at)
                )
            )

        return [
            (row.operation_type, row.prompt_version, row.tool_round_number)
            for row in self.use(read)
        ]

    def read_tool_rows(self) -> list[tuple[str, str | None, bool]]:
        async def read(session: AsyncSession) -> list[LlmToolCall]:
            return list(await session.scalars(select(LlmToolCall)))

        return [
            (row.tool_name, row.operation_type, row.succeeded) for row in self.use(read)
        ]


async def _save_case(engine: AsyncEngine, database_url: SecretStr) -> _ChatCase:
    user_id = await save_user(engine, AccountStatus.ACTIVE)
    letter_id = uuid4()
    await save_ready_letter(
        engine,
        user_id,
        id=letter_id,
        extracted_deadline=AI_DEADLINE,
        user_deadline=USER_DEADLINE,
        extracted_text_encrypted=encrypt_text_column_value(
            LETTER_TEXT,
            "letters",
            "extracted_text_encrypted",
            letter_id,
            TEST_ENCRYPTION_KEYS,
        ),
    )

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
    await save_explanation(
        engine,
        letter_id,
        summary=SUMMARY,
        required_actions=[
            {
                "action": ACTION,
                "needed_documents": [NEEDED_DOCUMENT],
                "due_date": "2027-01-08",
            }
        ],
        reply_needed_reason=REPLY_NEEDED_REASON,
        uncertainty_note=UNCERTAINTY_NOTE,
        source_references=[
            {"knowledge_chunk_id": str(given_chunk_id), "title": "Alt", "url": None}
        ],
    )

    # The reply has a preview, an open question and a chat. The letter chat must
    # see nothing of them.
    await save_ready_preview(engine, letter_id, PREVIEW_TEXT, [OPEN_QUESTION])
    user, assistant = ChatSenderRole.USER, ChatSenderRole.ASSISTANT
    for role, message_text, chat_kind in (
        (user, EARLIER_QUESTION, EXPLANATION),
        (assistant, EARLIER_ANSWER, EXPLANATION),
        (user, "Frage im Antwortchat", REPLY),
        (assistant, "উত্তরের চ্যাট", REPLY),
        (user, QUESTION, EXPLANATION),
    ):
        await save_ready_chat_message(
            engine, letter_id, role, message_text, chat_kind=chat_kind
        )
    answer_id = await save_answer_without_text(
        engine, letter_id, ChatMessageStatus.QUEUED, chat_kind=EXPLANATION
    )
    # Newer than the waiting answer, so the order alone does not hide it.
    await save_ready_chat_message(engine, letter_id, user, "Spätere Frage")
    return _ChatCase(
        database_url=database_url,
        letter_id=letter_id,
        answer_id=answer_id,
        given_chunk_id=given_chunk_id,
        searched_chunk_id=searched_chunk_id,
    )


@pytest.fixture
def _use_invented_parts(monkeypatch: pytest.MonkeyPatch) -> None:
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


@pytest.fixture
def chat_case(
    worker_runtime_on_test_database: SecretStr, _use_invented_parts: None
) -> _ChatCase:
    """Save a letter whose letter chat has an answer that waits for the worker."""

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
    while_working: Callable[[], Awaitable[None]] | None = None,
) -> ModelStep:
    complete_answer = json.dumps(
        {
            "answer_text": answer_text,
            "answer_basis": basis,
            "used_knowledge_ids": [str(chunk_id) for chunk_id in used_ids],
        }
    )
    return replace(give_answer(complete_answer), while_working=while_working)


def _call_tool(tool_name: str, tool_input: dict[str, object]) -> ModelStep:
    return ask_for_tools(
        create_tool_call("call", tool_name=tool_name, tool_input=tool_input)
    )


def _read_first_message(model: ScriptedModel) -> str:
    [message] = model.requests[0].messages
    assert isinstance(message, LlmUserMessage)
    [part] = message.parts
    assert isinstance(part, LlmTextPart)
    return part.text


def _read_last_tool_results(request: LlmRequest) -> str:
    message = request.messages[-1]
    assert isinstance(message, LlmToolResultsMessage)
    return str([result.content for result in message.tool_results])


# --- What the model gets, and what is saved ---


def test_letter_answer_is_saved_and_the_reply_stays_unknown(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(ANSWER_STORY)

    # Act
    model = _run_task(chat_case, monkeypatch, [_answer()])

    # Assert: the answer.
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == ("ready", None)
    assert read_message_text(answer) == ANSWER_TEXT
    assert ANSWER_TEXT.encode() not in (answer.message_text_encrypted or b"")
    assert (answer.answer_basis, answer.source_references) == ("letter", [])
    assert answer.preview_was_updated is False
    assert chat_case.read_token_rows() == [("chat_answer", PROMPT_VERSION, 1)]

    # Assert: the model gets this chat, the letter and its explanation.
    message = _read_first_message(model)
    for part in (
        LETTER_TEXT,
        SUMMARY,
        ACTION,
        NEEDED_DOCUMENT,
        REPLY_NEEDED_REASON,
        UNCERTAINTY_NOTE,
        "Gegebener Text",
        EARLIER_QUESTION,
        EARLIER_ANSWER,
        QUESTION,
    ):
        assert message.count(part) == 1
    assert message.index(EARLIER_QUESTION) < message.index(EARLIER_ANSWER)
    assert message.index(EARLIER_ANSWER) < message.index(QUESTION)

    # Assert: nothing of the reply, and no message after the question.
    for part in (
        "গোপন উত্তর",
        OPEN_QUESTION,
        "Frage im Antwortchat",
        "উত্তরের চ্যাট",
        "Spätere Frage",
        "reply_preview",
        "open_questions",
    ):
        assert part not in message

    # Assert: the prompt and the two tools of this step.
    request = model.requests[0]
    prompt_file = load_prompt_file(PromptStep.EXPLANATION_CHAT, 1)
    assert request.system_prompt == prompt_file.text
    assert sorted(tool.name for tool in request.tools) == [
        "get_letter_details",
        "search_official_sources",
    ]


@pytest.mark.parametrize(
    ("user_deadline", "expected_line"),
    [
        (USER_DEADLINE, "deadline: 29.01.2027"),
        (None, "deadline: 14.01.2027"),
    ],
)
def test_deadline_of_the_user_comes_before_the_one_of_the_ai(
    user_deadline: date | None,
    expected_line: str,
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("PRD E-07")

    async def set_deadline(session: AsyncSession) -> None:
        await session.execute(update(Letter).values(user_deadline=user_deadline))

    chat_case.use(set_deadline)

    model = _run_task(chat_case, monkeypatch, [_answer()])

    lines = _read_first_message(model).splitlines()
    assert [line for line in lines if line.startswith("deadline:")] == [expected_line]


def test_letter_answer_after_a_search_saves_its_sources(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("RAG §7.5")
    used_ids = [chat_case.searched_chunk_id, chat_case.given_chunk_id]

    _run_task(
        chat_case,
        monkeypatch,
        [
            _call_tool("search_official_sources", {"query": "Frist verlängern"}),
            _answer("both", used_ids),
        ],
    )

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.answer_basis) == ("ready", "both")
    assert [
        (source.get("knowledge_chunk_id"), source.get("title"))
        for source in answer.source_references
    ] == [
        (str(chat_case.given_chunk_id), "Amtliche Quelle"),
        (str(chat_case.searched_chunk_id), "Amtliche Quelle"),
    ]
    assert chat_case.read_tool_rows() == [
        ("search_official_sources", "chat_answer", True)
    ]


def test_letter_answer_may_use_a_given_source_without_a_search(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("RAG §7.5")
    # A search returns both chunks, so only an answer without a search proves
    # that the sources of the explanation are known.
    given_answer = _answer("official_sources", [chat_case.given_chunk_id])

    model = _run_task(chat_case, monkeypatch, [given_answer] * 3)

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.answer_basis) == (
        "ready",
        "official_sources",
    )
    assert [
        source.get("knowledge_chunk_id") for source in answer.source_references
    ] == [str(chat_case.given_chunk_id)]
    # The first answer was good, so the model was asked only once.
    assert model.unused_step_count == 2


def test_letter_answer_with_an_invented_source_is_refused(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("PRD R-02")
    # The searched chunk is real, but nobody has given it to the model.
    wrong_answer = _answer("official_sources", [chat_case.searched_chunk_id])

    model = _run_task(chat_case, monkeypatch, [wrong_answer] * 3)

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == (
        "failed",
        "invalid_llm_output",
    )
    assert model.unused_step_count == 0


def test_letter_question_without_an_answer_gets_the_fixed_text(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("PRD R-02")

    _run_task(chat_case, monkeypatch, [_answer("not_found", answer_text="")])

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.answer_basis) == ("ready", "not_found")
    assert read_message_text(answer) == (
        "এই প্রশ্নের উত্তর আপনার চিঠিতে বা আমাদের সরকারি তথ্যে পাওয়া যায়নি। "
        "নিশ্চিত হতে সরাসরি কর্তৃপক্ষের কাছে জিজ্ঞেস করুন।"
    )


def test_letter_chat_cannot_change_the_preview(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("SECURITY §10a.1")

    async def read_preview(session: AsyncSession) -> tuple[bytes | None, object]:
        preview = (await session.scalars(select(ReplyPreview))).one()
        return preview.bengali_preview_encrypted, preview.text_changed_at

    old_preview = chat_case.use(read_preview)

    # Act: a hidden instruction has made the model call the tool of the reply.
    model = _run_task(
        chat_case,
        monkeypatch,
        [
            _call_tool("update_reply_preview", {"added_sentences": ["আমি রাজি।"]}),
            _answer(),
        ],
    )

    # Assert
    assert "unknown_tool" in _read_last_tool_results(model.requests[1])
    assert chat_case.use(read_preview) == old_preview
    answer = chat_case.read_answer()
    assert answer.processing_status == "ready"
    assert answer.preview_was_updated is False
    assert read_message_text(answer) == ANSWER_TEXT


@pytest.mark.parametrize("preview_state", ["deleted", "failed", "changed"])
def test_letter_answer_does_not_need_the_preview(
    preview_state: str, chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(ANSWER_STORY)

    async def change_preview() -> None:
        async def change(session: AsyncSession) -> None:
            if preview_state == "deleted":
                await session.execute(delete(ReplyPreview))
                return
            await session.execute(
                update(ReplyPreview).values(
                    generation_status="failed",
                    error_code="internal_error",
                    bengali_preview_encrypted=None,
                    open_questions_encrypted=None,
                    text_changed_at=None,
                )
                if preview_state == "failed"
                else update(ReplyPreview).values(text_changed_at=func.now())
            )

        await use_own_session(chat_case.database_url, change)

    # Act: the reply changes while the model works.
    _run_task(chat_case, monkeypatch, [_answer(while_working=change_preview)])

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == ("ready", None)


# --- A letter that is not complete ---


@pytest.mark.parametrize("missing_part", ["explanation", "text"])
def test_letter_answer_without_its_letter_costs_nothing(
    missing_part: str,
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("MEMORY D-255")

    async def remove(session: AsyncSession) -> None:
        if missing_part == "explanation":
            await session.execute(delete(LetterExplanation))
        else:
            await session.execute(
                update(Letter).values(
                    letter_kind=LetterKind.COMPOSED,
                    extracted_text_encrypted=None,
                    letter_date=None,
                )
            )

    chat_case.use(remove)

    with caplog.at_level(logging.INFO, logger="app"):
        model = _run_task(chat_case, monkeypatch, [])

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == ("failed", "internal_error")
    assert model.requests == []
    assert chat_case.read_token_rows() == []
    logged_values = " ".join(str(vars(record)) for record in caplog.records)
    for text in (LETTER_TEXT, SUMMARY, QUESTION):
        assert text not in logged_values


# --- A run that must not save, and a save that is tried again ---


def test_lost_run_of_a_letter_answer_saves_nothing(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAVE_STORY)

    async def start_other_run() -> None:
        async def count_one_more(session: AsyncSession) -> None:
            await session.execute(
                update(LetterChatMessage)
                .where(LetterChatMessage.id == chat_case.answer_id)
                .values(work_start_count=2)
            )

        await use_own_session(chat_case.database_url, count_one_more)

    _run_task(chat_case, monkeypatch, [_answer(while_working=start_other_run)])

    # The answer belongs to the other run now. Only the cost is saved.
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.message_text_encrypted) == (
        "processing",
        None,
    )
    assert len(chat_case.read_token_rows()) == 1


def test_deleted_letter_gets_no_answer_and_no_error(
    chat_case: _ChatCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("PRD H-04")

    async def delete_letter() -> None:
        async def delete_row(session: AsyncSession) -> None:
            await session.execute(delete(Letter))

        await use_own_session(chat_case.database_url, delete_row)

    with caplog.at_level(logging.INFO, logger="app"):
        _run_task(chat_case, monkeypatch, [_answer(while_working=delete_letter)])

    async def count_messages(session: AsyncSession) -> int:
        statement = select(func.count()).select_from(LetterChatMessage)
        return (await session.execute(statement)).scalar_one()

    assert chat_case.use(count_messages) == 0
    assert "ERROR" not in {record.levelname for record in caplog.records}


def test_paid_letter_answer_survives_a_cut_connection(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAVE_STORY)
    monkeypatch.setattr(repeated_save, "SAVE_PAUSES_SECONDS", (0.0, 0.0, 0.0))
    cut_connection_in_save_tries(
        monkeypatch, chat_answer_service, "_save_answer", broken_tries=1
    )

    model = _run_task(chat_case, monkeypatch, [_answer()])

    # Saved in the second try, and paid only once.
    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.work_start_count) == ("ready", 1)
    assert len(model.requests) == 1


# --- The usage limit of the letter ---


def _use_up_units(
    case: _ChatCase, monkeypatch: pytest.MonkeyPatch, used_units: int
) -> None:
    # The limit is 1,000.
    monkeypatch.setattr(
        LetterUsageLimit,
        "from_settings",
        lambda settings: LetterUsageLimit(
            max_units=1_000, assumed_units_per_unclear_call=50_000
        ),
    )

    async def save(session: AsyncSession) -> None:
        transaction_id = (await session.scalars(select(Transaction.id))).one()
        session.add(
            build_token_usage(
                transaction_id=transaction_id,
                input_tokens=used_units,
                output_tokens=0,
                token_counts_complete=True,
            )
        )

    case.use(save)


@pytest.mark.parametrize("used_units", [1_000, 1_001])
def test_letter_answer_at_the_usage_limit_makes_no_model_call(
    used_units: int, chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(USAGE_STORY)
    _use_up_units(chat_case, monkeypatch, used_units)

    model = _run_task(chat_case, monkeypatch, [_answer()])

    answer = chat_case.read_answer()
    assert (answer.processing_status, answer.error_code) == (
        "failed",
        "letter_usage_limit_reached",
    )
    assert model.requests == []
    assert len(chat_case.read_token_rows()) == 1


def test_usage_limit_ends_the_tool_rounds_of_a_letter_answer(
    chat_case: _ChatCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(USAGE_STORY)
    _use_up_units(chat_case, monkeypatch, 999)

    # Act: the first round goes over the limit.
    model = _run_task(
        chat_case, monkeypatch, [_call_tool("get_letter_details", {}), _answer()]
    )

    # Assert: one last answer, but no more tools.
    assert [request.tool_calls_allowed for request in model.requests] == [True, False]
    assert chat_case.read_answer().processing_status == "ready"
