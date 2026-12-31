"""Task tests: the AI writes the Bengali preview of a reply (T-249, T-250).

The real task runs on the TestDB with a scripted model. While a model call runs,
a step of the script can change the database, as another user or job would do.
"""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import Delete, Update

from app.core import repeated_save
from app.core.background_work import (
    MAXIMUM_WORK_STARTS,
    BackgroundWorkStoppedError,
    WorkStopReason,
)
from app.core.config import get_settings
from app.core.database import create_database_engine, create_session_factory
from app.core.encryption import (
    EncryptionKeys,
    decrypt_json_column_value,
    decrypt_text_column_value,
    encrypt_json_column_value,
    encrypt_text_column_value,
)
from app.core.repeated_save import SaveFailedError
from app.features.letters import service as letters_service
from app.features.letters.constants import LetterKind, LetterProcessingStatus
from app.features.letters.models import Letter, LetterExplanation
from app.features.replies import background_save, reply_preview_service
from app.features.replies import tasks as replies_tasks
from app.features.replies.constants import (
    CREATE_REPLY_PREVIEW_TASK_NAME,
    GenerationStatus,
)
from app.features.replies.models import ReplyPreview
from app.features.transactions.models import TokenUsage, Transaction
from app.features.users import repository as users_repository
from app.features.users.constants import AccountStatus
from app.integrations.embeddings.base import EmbeddingProviderUnavailableError
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm.base import (
    LlmProviderUnavailableError,
    LlmRequestRefusedError,
    LlmTextPart,
    LlmUserMessage,
)
from app.worker.background_tasks import get_background_tasks
from app.worker.celery_app import celery_app
from tests.factories.replies import build_reply_preview
from tests.support.authenticated_requests import save_user
from tests.support.database_rows import save_and_commit_rows
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.encrypted_reply_rows import save_explanation
from tests.support.error_reports import run_error_reports
from tests.support.knowledge_search import (
    ANSWER_TOKENS,
    build_arrow_provider,
    save_searchable_source,
)
from tests.support.letter_requests import save_ready_letter
from tests.support.repeated_saves import (
    cut_connection_in_save_tries,
    lose_commit_confirmations,
)
from tests.support.reply_chat_requests import OPEN_QUESTION, PREVIEW_TEXT
from tests.support.tool_loop import (
    FALLBACK_MODEL,
    MAIN_MODEL,
    ModelStep,
    ScriptedModel,
    create_loop_client,
    give_answer,
)
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("replies")]

PREVIEW_STORY = "ARCHITECTURE §7.2"
SOURCES_STORY = "RAG §6.2"
STOP_STORY = "ARCHITECTURE §7.9"
SAVE_STORY = "MEMORY D-346 (save)"
COST_STORY = "MEMORY D-349"
PRIVACY_STORY = "SECURITY §15"

LETTER_TEXT = "Geheimer Brief an Rahim Uddin"
SUMMARY = "অফিস একটি ফর্ম চায়।"
UNCERTAINTY_NOTE = "তারিখটি স্পষ্ট নয়।"
SEARCH_QUERY = "Frist verlängern"
FIRST_SOURCE_TEXT = "Erster amtlicher Text"
SECOND_SOURCE_TEXT = "Zweiter amtlicher Text"
PROMPT_VERSION = "reply_preview_v2"
MODEL_ROW = ("reply_preview", PROMPT_VERSION, None, 200, 20, True)
SEARCH_ROW = ("retrieval_query", None, None, ANSWER_TOKENS, 0, True)

type WhileWorking = Callable[[], Awaitable[None]]


@dataclass(frozen=True, kw_only=True)
class _PreviewCase:
    database_url: SecretStr
    letter_id: UUID
    preview_id: UUID
    first_chunk_id: UUID
    second_chunk_id: UUID

    def execute(self, *statements: Update | Delete) -> None:
        asyncio.run(use_own_session(self.database_url, _execute_all(*statements)))

    def while_working(self, *statements: Update | Delete) -> WhileWorking:
        async def change_elsewhere() -> None:
            await use_own_session(self.database_url, _execute_all(*statements))

        return change_elsewhere

    def list_previews(self) -> list[ReplyPreview]:
        async def read(session: AsyncSession) -> list[ReplyPreview]:
            return list(
                await session.scalars(
                    select(ReplyPreview).order_by(ReplyPreview.created_at)
                )
            )

        return asyncio.run(use_own_session(self.database_url, read))

    def read_state(self) -> tuple[str, str | None, int]:
        [preview] = self.list_previews()
        return (preview.generation_status, preview.error_code, preview.work_start_count)

    def list_token_rows(
        self,
    ) -> list[tuple[str, str | None, int | None, int, int, bool]]:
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
            (
                row.operation_type,
                row.prompt_version,
                row.tool_round_number,
                row.input_tokens,
                row.output_tokens,
                row.token_counts_complete,
            )
            for row in rows
        ]


def _execute_all(
    *statements: Update | Delete,
) -> Callable[[AsyncSession], Awaitable[None]]:
    async def execute(session: AsyncSession) -> None:
        for statement in statements:
            await session.execute(statement)

    return execute


async def _save_case(database_url: SecretStr) -> _PreviewCase:
    engine = create_database_engine(database_url)
    try:
        user_id = await save_user(engine, AccountStatus.ACTIVE)
        letter_id = uuid4()
        await save_ready_letter(
            engine,
            user_id,
            id=letter_id,
            extracted_deadline=date(2026, 12, 3),
            extracted_text_encrypted=encrypt_text_column_value(
                LETTER_TEXT,
                "letters",
                "extracted_text_encrypted",
                letter_id,
                TEST_ENCRYPTION_KEYS,
            ),
            search_queries_encrypted=encrypt_json_column_value(
                [SEARCH_QUERY],
                "letters",
                "search_queries_encrypted",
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
                [(FIRST_SOURCE_TEXT, 0), (SECOND_SOURCE_TEXT, 30)],
                title="Amtliche Quelle",
            )
            return chunks[0].id, chunks[1].id

        first_chunk_id, second_chunk_id = await use_own_session(
            database_url, save_chunks
        )
        await save_explanation(
            engine,
            letter_id,
            summary=SUMMARY,
            uncertainty_note=UNCERTAINTY_NOTE,
            # Not the order of the text: the order of the explanation counts.
            source_references=_build_references(second_chunk_id, first_chunk_id),
        )
        preview_id = uuid4()
        await save_and_commit_rows(
            engine,
            build_reply_preview(letter_id, GenerationStatus.QUEUED, id=preview_id),
        )
        return _PreviewCase(
            database_url=database_url,
            letter_id=letter_id,
            preview_id=preview_id,
            first_chunk_id=first_chunk_id,
            second_chunk_id=second_chunk_id,
        )
    finally:
        await engine.dispose()


def _build_references(*chunk_ids: UUID) -> list[dict[str, str | None]]:
    return [
        {"knowledge_chunk_id": str(chunk_id), "title": "Alt", "url": None}
        for chunk_id in chunk_ids
    ]


@pytest.fixture
def preview_case(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> _PreviewCase:
    """Save an explained letter whose preview waits for the worker."""
    monkeypatch.setattr(
        EncryptionKeys, "from_settings", lambda settings: TEST_ENCRYPTION_KEYS
    )
    _use_search_provider(monkeypatch, build_arrow_provider(0))
    return asyncio.run(_save_case(worker_runtime_on_test_database))


@pytest.fixture
def _no_pauses(monkeypatch: pytest.MonkeyPatch) -> None:
    async def do_not_wait(_seconds: float) -> None:
        return None

    monkeypatch.setattr("app.integrations.llm.client.asyncio.sleep", do_not_wait)


def _use_search_provider(
    monkeypatch: pytest.MonkeyPatch, provider: FakeEmbeddingProvider
) -> None:
    monkeypatch.setattr(
        replies_tasks,
        "build_embedding_model",
        lambda settings: EmbeddingModel(
            provider=provider, provider_name="fake", model_name="search-model"
        ),
    )


def _run_task(
    case: _PreviewCase,
    monkeypatch: pytest.MonkeyPatch,
    steps: Sequence[ModelStep],
    *,
    has_fallback: bool = True,
    timeout_seconds: float = 180.0,
) -> ScriptedModel:
    # The real client with the script behind it. The task must end without an
    # error, also when the preview has failed.
    model = ScriptedModel(steps)
    monkeypatch.setattr(
        replies_tasks,
        "build_llm_client",
        lambda settings: create_loop_client(
            model, has_fallback=has_fallback, timeout_seconds=timeout_seconds
        ),
    )
    replies_tasks.create_waiting_reply_preview.apply(
        args=(str(case.preview_id),), throw=False
    )
    return model


def _write(
    preview_text: str = PREVIEW_TEXT,
    open_questions: Sequence[str] = (OPEN_QUESTION,),
    *,
    while_working: WhileWorking | None = None,
) -> ModelStep:
    answer = json.dumps(
        {"preview_text": preview_text, "open_questions": list(open_questions)}
    )
    return replace(give_answer(answer), while_working=while_working)


# German, so the check of the step refuses it.
def _write_invalid() -> ModelStep:
    return _write("Das ist kein bengalischer Text.")


def _read_message(model: ScriptedModel) -> str:
    [message] = model.requests[0].messages
    assert isinstance(message, LlmUserMessage)
    [part] = message.parts
    assert isinstance(part, LlmTextPart)
    return part.text


def _list_reasons(caplog: pytest.LogCaptureFixture) -> list[object]:
    return [
        vars(record).get("reason")
        for record in caplog.records
        if record.name.startswith("app.")
    ]


def _decrypt(preview: ReplyPreview) -> tuple[str | None, object]:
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
    )


# --- A preview that is saved ---


@pytest.mark.parametrize("open_questions", [[OPEN_QUESTION], []])
def test_preview_is_saved_with_its_open_questions(
    open_questions: list[str],
    preview_case: _PreviewCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(PREVIEW_STORY)
    start_time = datetime.now(UTC)

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        _run_task(preview_case, monkeypatch, [_write(open_questions=open_questions)])

    # Assert: no question is an encrypted empty list, never an empty column.
    [preview] = preview_case.list_previews()
    assert (preview.generation_status, preview.error_code) == ("ready", None)
    assert preview.work_start_count == 1
    assert _decrypt(preview) == (PREVIEW_TEXT, open_questions)
    assert PREVIEW_TEXT.encode() not in (preview.bengali_preview_encrypted or b"")
    assert preview.text_changed_at is not None
    assert start_time <= preview.text_changed_at <= datetime.now(UTC)

    # Assert: one row for the one model call.
    assert preview_case.list_token_rows() == [MODEL_ROW]
    assert _list_reasons(caplog) == ["result_saved"]


def test_model_gets_the_letter_the_explanation_and_its_sources(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("RAG §7.3")

    model = _run_task(preview_case, monkeypatch, [_write()])

    message = _read_message(model)
    for part in (
        LETTER_TEXT,
        f"summary: {SUMMARY}",
        "deadline: 03.12.2026",
        f"uncertainty_note: {UNCERTAINTY_NOTE}",
    ):
        assert message.count(part) == 1
    # The order of the explanation, not the order of the source.
    assert 0 < message.find(SECOND_SOURCE_TEXT) < message.find(FIRST_SOURCE_TEXT)


def test_deadline_of_the_user_wins_over_the_one_of_the_ai(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("PRD E-07")
    preview_case.execute(update(Letter).values(user_deadline=date(2026, 12, 21)))

    model = _run_task(preview_case, monkeypatch, [_write()])

    message = _read_message(model)
    assert "deadline: 21.12.2026" in message
    assert "03.12.2026" not in message


def test_preview_of_a_killed_worker_is_written_by_the_next_run(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(STOP_STORY)
    preview_case.execute(
        update(ReplyPreview).values(generation_status="processing", work_start_count=1)
    )

    _run_task(preview_case, monkeypatch, [_write()])

    assert preview_case.read_state() == ("ready", None, 2)


def test_preview_with_too_many_starts_is_not_tried_again(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(STOP_STORY)
    preview_case.execute(
        update(ReplyPreview).values(
            generation_status="processing", work_start_count=MAXIMUM_WORK_STARTS
        )
    )

    model = _run_task(preview_case, monkeypatch, [])

    assert model.requests == []
    assert preview_case.read_state()[:2] == ("failed", "internal_error")


# --- The sources ---


def _use_missing_source(case: _PreviewCase) -> list[dict[str, str | None]]:
    references = _build_references(uuid4(), case.second_chunk_id)
    case.execute(update(LetterExplanation).values(source_references=references))
    return references


def test_missing_source_starts_a_new_search_that_is_paid(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SOURCES_STORY)
    references = _use_missing_source(preview_case)
    provider = build_arrow_provider(0)
    _use_search_provider(monkeypatch, provider)

    # Act
    model = _run_task(preview_case, monkeypatch, [_write()])

    # Assert: the new chunks in reading order, found with the stored query.
    message = _read_message(model)
    assert 0 < message.find(FIRST_SOURCE_TEXT) < message.find(SECOND_SOURCE_TEXT)
    [request] = provider.received_requests
    assert [query.text for query in request.texts] == [SEARCH_QUERY]
    assert preview_case.read_state() == ("ready", None, 1)
    assert preview_case.list_token_rows() == [SEARCH_ROW, MODEL_ROW]

    # Assert: the sources that the user sees in the explanation stay.
    async def read_references(session: AsyncSession) -> object:
        return await session.scalar(select(LetterExplanation.source_references))

    saved = asyncio.run(use_own_session(preview_case.database_url, read_references))
    assert saved == references


@pytest.mark.usefixtures("_no_pauses")
def test_search_provider_that_is_down_is_never_no_source(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SOURCES_STORY)
    _use_missing_source(preview_case)
    provider = FakeEmbeddingProvider([EmbeddingProviderUnavailableError()] * 8)
    _use_search_provider(monkeypatch, provider)

    model = _run_task(preview_case, monkeypatch, [])

    # Four runs with two calls each. The model never starts without its sources.
    assert model.requests == []
    assert preview_case.read_state() == ("failed", "internal_error", 4)
    assert len(provider.received_requests) == 8
    assert (
        preview_case.list_token_rows()
        == [("retrieval_query", None, None, 0, 0, False)] * 4
    )


@pytest.mark.usefixtures("_no_pauses")
def test_run_after_an_outage_of_the_search_writes_the_preview(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SOURCES_STORY)
    _use_missing_source(preview_case)
    provider = FakeEmbeddingProvider([EmbeddingProviderUnavailableError()] * 2)
    _use_search_provider(monkeypatch, provider)

    model = _run_task(preview_case, monkeypatch, [_write()])

    assert len(model.requests) == 1
    assert preview_case.read_state() == ("ready", None, 2)


def test_tokens_of_the_search_stay_when_the_model_fails(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(COST_STORY)
    _use_missing_source(preview_case)

    _run_task(preview_case, monkeypatch, [_write_invalid()] * 3)

    assert preview_case.read_state() == ("failed", "invalid_llm_output", 1)
    assert preview_case.list_token_rows() == [SEARCH_ROW, *[MODEL_ROW] * 3]


# --- Something goes away while the model works ---


def _delete_preview_for_another_authority() -> list[Update | Delete]:
    return [
        delete(ReplyPreview),
        update(Letter).values(processing_status=LetterProcessingStatus.PROCESSING),
    ]


@pytest.mark.parametrize(
    "statements",
    [
        pytest.param([delete(Letter)], id="letter"),
        pytest.param([delete(ReplyPreview)], id="preview"),
        pytest.param(_delete_preview_for_another_authority(), id="other-authority"),
    ],
)
def test_deleted_letter_or_preview_ends_quietly_and_keeps_its_cost(
    statements: list[Update | Delete],
    preview_case: _PreviewCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(STOP_STORY)
    delete_elsewhere = preview_case.while_working(*statements)

    with caplog.at_level(logging.INFO, logger="app"):
        _run_task(preview_case, monkeypatch, [_write(while_working=delete_elsewhere)])

    assert preview_case.list_previews() == []
    assert preview_case.list_token_rows() == [MODEL_ROW]
    assert _list_reasons(caplog) == ["row_deleted"]
    assert {record.levelname for record in caplog.records} == {"INFO"}
    # The service stops by itself. No error had to be caught for a missing row.
    assert all("error_type" not in vars(record) for record in caplog.records)


def test_new_preview_of_the_same_letter_is_never_touched(
    preview_case: _PreviewCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("PRD E-09")

    # The letter was read again with another authority and is ready again.
    async def replace_preview(session: AsyncSession) -> None:
        await session.execute(delete(ReplyPreview))
        session.add(
            build_reply_preview(
                preview_case.letter_id,
                GenerationStatus.PROCESSING,
                work_start_count=1,
            )
        )

    async def replace_elsewhere() -> None:
        await use_own_session(preview_case.database_url, replace_preview)

    with caplog.at_level(logging.INFO, logger="app"):
        _run_task(preview_case, monkeypatch, [_write(while_working=replace_elsewhere)])

    [new_preview] = preview_case.list_previews()
    assert new_preview.id != preview_case.preview_id
    assert new_preview.bengali_preview_encrypted is None
    assert new_preview.generation_status == "processing"
    assert _list_reasons(caplog) == ["row_deleted"]


def test_deleted_account_ends_the_preview_quietly_and_keeps_its_cost(
    preview_case: _PreviewCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("PRD H-05")

    # The database part of the real deletion, while the model works.
    async def delete_account(session: AsyncSession) -> None:
        user_id = (await session.scalars(select(Letter.user_id))).one()
        await users_repository.lock_account(session, user_id, is_shared=False)
        now = datetime.now(UTC)
        await users_repository.set_account_deleted(
            session, user_id, now, identity_data_retained_until=now.date()
        )
        await letters_service.delete_all_letters_of_user(session, user_id)

    async def delete_elsewhere() -> None:
        await use_own_session(preview_case.database_url, delete_account)

    with caplog.at_level(logging.INFO, logger="app"):
        _run_task(preview_case, monkeypatch, [_write(while_working=delete_elsewhere)])

    assert preview_case.list_previews() == []
    assert preview_case.list_token_rows() == [MODEL_ROW]
    assert _list_reasons(caplog) == ["row_deleted"]


@pytest.mark.parametrize(
    ("changed_values", "reason"),
    [
        pytest.param({"work_start_count": 2}, "other_run", id="started-again"),
        pytest.param(
            {"generation_status": "failed", "error_code": "internal_error"},
            "work_ended",
            id="ended-by-somebody-else",
        ),
        # The text of another start. It is not the result of this run.
        pytest.param(
            {
                "generation_status": "ready",
                "work_start_count": 2,
                "bengali_preview_encrypted": b"text of the other start",
                "open_questions_encrypted": b"questions of the other start",
                "text_changed_at": datetime(2026, 11, 3, tzinfo=UTC),
            },
            "work_ended",
            id="written-by-another-start",
        ),
    ],
)
def test_run_that_lost_its_preview_saves_nothing(
    changed_values: dict[str, object],
    reason: str,
    preview_case: _PreviewCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("MEMORY D-274")
    change_elsewhere = preview_case.while_working(
        update(ReplyPreview).values(changed_values)
    )

    with caplog.at_level(logging.INFO, logger="app"):
        _run_task(preview_case, monkeypatch, [_write(while_working=change_elsewhere)])

    [preview] = preview_case.list_previews()
    assert preview.bengali_preview_encrypted == changed_values.get(
        "bengali_preview_encrypted"
    )
    assert preview.generation_status == changed_values.get(
        "generation_status", "processing"
    )
    assert _list_reasons(caplog) == [reason]
    assert preview_case.list_token_rows() == [MODEL_ROW]


def test_preview_that_is_gone_before_the_reading_stops_the_work(
    preview_case: _PreviewCase,
) -> None:
    allure.dynamic.story(STOP_STORY)

    # The deletion came between the start of the task and its first read.
    async def create_unknown_preview() -> WorkStopReason:
        engine = create_database_engine(preview_case.database_url)
        session_factory = create_session_factory(engine)
        tools = replace(
            replies_tasks.build_reply_preview_tools(get_settings()),
            session_factory=session_factory,
        )
        try:
            async with session_factory() as session:
                with pytest.raises(BackgroundWorkStoppedError) as error:
                    await reply_preview_service.create_reply_preview(
                        session, uuid4(), tools=tools
                    )
        finally:
            await engine.dispose()
        return error.value.reason

    assert asyncio.run(create_unknown_preview()) == WorkStopReason.ROW_DELETED


# --- Nothing is locked, and the cost is saved first ---


def test_nothing_is_locked_while_the_model_writes_the_preview(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("MEMORY D-343")
    _use_missing_source(preview_case)
    seen: dict[str, object] = {}

    async def look_from_outside(session: AsyncSession) -> None:
        # `NOWAIT` raises an error for a row that somebody has locked.
        for model in (Letter, ReplyPreview, Transaction):
            await session.execute(select(model.id).with_for_update(nowait=True))
        seen["token_rows"] = len((await session.scalars(select(TokenUsage))).all())
        seen["open_transactions"] = await session.scalar(
            text(
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE datname = current_database() "
                "AND state = 'idle in transaction' AND pid <> pg_backend_pid()"
            )
        )

    async def look() -> None:
        await use_own_session(preview_case.database_url, look_from_outside)

    _run_task(preview_case, monkeypatch, [_write(while_working=look)])

    # Only the transaction with the lock of the work, and the paid search.
    assert seen == {"token_rows": 1, "open_transactions": 1}
    assert preview_case.read_state() == ("ready", None, 1)


def test_cost_is_saved_before_the_preview(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(COST_STORY)

    async def fail(*arguments: object) -> None:
        raise RuntimeError("Invented error in the save")

    monkeypatch.setattr(reply_preview_service, "_save_preview", fail)

    model = _run_task(preview_case, monkeypatch, [_write()])

    assert len(model.requests) == 1
    assert preview_case.read_state() == ("failed", "internal_error", 1)
    assert preview_case.list_token_rows() == [MODEL_ROW]


# --- An answer that cannot be used ---


def test_second_try_after_an_invalid_answer_is_saved_and_both_are_paid(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("RAG §8.1")

    model = _run_task(preview_case, monkeypatch, [_write_invalid(), _write()])

    [preview] = preview_case.list_previews()
    assert preview.generation_status == "ready"
    assert _decrypt(preview) == (PREVIEW_TEXT, [OPEN_QUESTION])
    assert model.model_names == [MAIN_MODEL, MAIN_MODEL]
    assert preview_case.list_token_rows() == [MODEL_ROW, MODEL_ROW]


def test_three_invalid_answers_end_without_a_new_run(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("RAG §8.1")

    model = _run_task(preview_case, monkeypatch, [_write_invalid()] * 3)

    assert model.model_names == [MAIN_MODEL, MAIN_MODEL, FALLBACK_MODEL]
    [preview] = preview_case.list_previews()
    assert (preview.generation_status, preview.error_code) == (
        "failed",
        "invalid_llm_output",
    )
    assert preview.bengali_preview_encrypted is None
    assert preview.work_start_count == 1
    assert preview_case.list_token_rows() == [MODEL_ROW] * 3


def test_refused_requests_of_the_preview_end_as_llm_unavailable(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("RAG §8.1")
    refused = ModelStep(ending=LlmRequestRefusedError("Invented refusal"))

    _run_task(preview_case, monkeypatch, [refused, refused])

    assert preview_case.read_state() == ("failed", "llm_unavailable", 1)
    assert len(preview_case.list_token_rows()) == 2


def test_refused_request_of_the_preview_gives_exactly_one_error_report(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(PRIVACY_STORY)
    refused = ModelStep(ending=LlmRequestRefusedError("Invented refusal"))

    # Act: the client writes an `ERROR` line, and the end of the task another.
    with run_error_reports("worker") as transport:
        _run_task(preview_case, monkeypatch, [refused], has_fallback=False)

    # Assert
    assert preview_case.read_state() == ("failed", "llm_unavailable", 1)
    messages = [event["logentry"]["message"] for event in transport.read_events()]
    assert messages == ["A call of an AI model failed"]


@pytest.mark.usefixtures("_no_pauses")
def test_preview_runs_again_after_a_temporary_error(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("MEMORY D-342")
    busy = ModelStep(ending=LlmProviderUnavailableError("Invented outage"))

    model = _run_task(preview_case, monkeypatch, [busy, busy, busy, _write()])

    assert model.unused_step_count == 0
    assert preview_case.read_state() == ("ready", None, 2)
    # The calls without an answer have a row too.
    assert len(preview_case.list_token_rows()) == 4


# --- The time limits ---


def test_model_step_ends_at_its_own_limit_and_not_at_the_setting(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(COST_STORY)
    monkeypatch.setattr(
        reply_preview_service, "REPLY_PREVIEW_MODEL_TIME_LIMIT_SECONDS", 0.05
    )
    hanging_calls = [ModelStep(ending=None)] * 4

    # Act: the setting allows 10 seconds for one call.
    model = _run_task(preview_case, monkeypatch, hanging_calls, timeout_seconds=10.0)

    # Assert: four runs, and each has stopped its call. The cost is unknown.
    assert len(model.requests) == 4
    durations = [
        later - earlier
        for earlier, later in zip(
            model.start_times, model.start_times[1:], strict=False
        )
    ]
    assert max(durations) < 10
    assert preview_case.read_state() == ("failed", "llm_unavailable", 4)
    assert (
        preview_case.list_token_rows()
        == [("reply_preview", PROMPT_VERSION, None, 0, 0, False)] * 4
    )


def test_task_has_more_time_than_all_its_parts() -> None:
    allure.dynamic.story("ARCHITECTURE §7.11")

    # The search, the model, twice every try to save, and one minute.
    assert replies_tasks.REPLY_PREVIEW_TIMEOUT_SECONDS == 60 + 360 + 2 * 48 + 60
    task = replies_tasks.create_waiting_reply_preview
    assert task.time_limit is not None
    assert task.time_limit > 576


def test_job_for_stuck_work_also_finds_previews() -> None:
    allure.dynamic.story("ARCHITECTURE §7.9")

    names_of_tables = {
        task.name: work_kind.id_column.class_.__tablename__
        for task, work_kind in get_background_tasks(celery_app)
    }

    assert names_of_tables.get(CREATE_REPLY_PREVIEW_TASK_NAME) == "reply_previews"


# --- Mistakes in our own data ---


@pytest.mark.parametrize(
    "statement",
    [
        pytest.param(delete(LetterExplanation), id="no-explanation"),
        pytest.param(
            update(Letter).values(processing_status=LetterProcessingStatus.PROCESSING),
            id="not-ready",
        ),
        pytest.param(
            # A composed letter is ready, but it never has a text.
            update(Letter).values(
                letter_kind=LetterKind.COMPOSED,
                extracted_text_encrypted=None,
                letter_date=None,
            ),
            id="no-text",
        ),
        pytest.param(update(Transaction).values(letter_id=None), id="no-transaction"),
    ],
)
def test_letter_that_is_not_complete_costs_nothing(
    statement: Update | Delete,
    preview_case: _PreviewCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("MEMORY D-333")
    preview_case.execute(statement)

    model = _run_task(preview_case, monkeypatch, [])

    assert model.requests == []
    assert preview_case.read_state() == ("failed", "internal_error", 1)
    assert preview_case.list_token_rows() == []


def test_letter_that_is_not_ready_any_more_keeps_its_preview_empty(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(STOP_STORY)
    change_elsewhere = preview_case.while_working(
        update(Letter).values(processing_status=LetterProcessingStatus.PROCESSING)
    )

    _run_task(preview_case, monkeypatch, [_write(while_working=change_elsewhere)])

    assert preview_case.read_state() == ("failed", "internal_error", 1)
    assert preview_case.list_token_rows() == [MODEL_ROW]


# --- A paid preview is not lost ---


@pytest.fixture
def _no_save_pauses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repeated_save, "SAVE_PAUSES_SECONDS", (0.0, 0.0, 0.0))


def _assert_saved_and_paid_once(case: _PreviewCase, model: ScriptedModel) -> None:
    [preview] = case.list_previews()
    assert (preview.generation_status, preview.error_code) == ("ready", None)
    assert _decrypt(preview) == (PREVIEW_TEXT, [OPEN_QUESTION])
    # A second run would count a second start.
    assert preview.work_start_count == 1
    assert len(model.requests) == 1
    assert case.list_token_rows() == [MODEL_ROW]


@pytest.mark.usefixtures("_no_save_pauses")
def test_second_try_saves_the_preview_without_a_new_model_call(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAVE_STORY)
    tries = cut_connection_in_save_tries(
        monkeypatch, reply_preview_service, "_lock_letter_and_preview", broken_tries=1
    )

    model = _run_task(preview_case, monkeypatch, [_write()])

    assert tries == [1, 2]
    _assert_saved_and_paid_once(preview_case, model)


@pytest.mark.usefixtures("_no_save_pauses")
def test_preview_that_cannot_be_saved_is_not_paid_again(
    preview_case: _PreviewCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAVE_STORY)
    tries = cut_connection_in_save_tries(
        monkeypatch, reply_preview_service, "_lock_letter_and_preview", broken_tries=99
    )

    model = _run_task(preview_case, monkeypatch, [_write(), _write()])

    # Four tries, then the end. A second run would ask the model again.
    assert tries == [1, 2, 3, 4]
    assert len(model.requests) == 1
    assert preview_case.read_state() == ("failed", "internal_error", 1)
    assert preview_case.list_token_rows() == [MODEL_ROW]


# The first commit is the cost, and the last one is the preview.
@pytest.mark.usefixtures("_no_save_pauses")
@pytest.mark.parametrize(
    ("lost_commit", "all_commits"),
    [pytest.param(1, [1, 2, 3], id="cost"), pytest.param(2, [1, 2], id="preview")],
)
def test_commit_without_a_confirmation_counts_nothing_twice(
    lost_commit: int,
    all_commits: list[int],
    preview_case: _PreviewCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(SAVE_STORY)
    commits = lose_commit_confirmations(monkeypatch, {lost_commit})

    with caplog.at_level(logging.INFO, logger="app"):
        model = _run_task(preview_case, monkeypatch, [_write()])

    assert commits == all_commits
    _assert_saved_and_paid_once(preview_case, model)
    assert _list_reasons(caplog) == [None, "result_saved"]


@pytest.mark.usefixtures("_no_save_pauses")
@pytest.mark.parametrize(
    ("steps", "error_code"),
    [
        pytest.param([_write()], "internal_error", id="good-answer"),
        # The error of the model stays the reason that the user sees.
        pytest.param([_write_invalid()] * 3, "invalid_llm_output", id="bad-answers"),
    ],
)
def test_cost_that_cannot_be_saved_stays_in_the_log(
    steps: list[ModelStep],
    error_code: str,
    preview_case: _PreviewCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(COST_STORY)

    async def fail(*arguments: object) -> None:
        raise SaveFailedError("Invented end of all tries")

    monkeypatch.setattr(
        "app.features.transactions.model_call_recorder.save_in_own_transaction", fail
    )

    with caplog.at_level(logging.INFO, logger="app"):
        model = _run_task(preview_case, monkeypatch, steps)

    assert len(model.requests) == len(steps)
    assert preview_case.read_state() == ("failed", error_code, 1)
    [record] = [
        record
        for record in caplog.records
        if record.getMessage() == "The model calls of a step could not be saved"
    ]
    values = vars(record)
    assert values.get("operation_type") == "reply_preview"
    assert values.get("model_calls") == len(steps)
    assert values.get("input_tokens") == 200 * len(steps)
    assert values.get("output_tokens") == 20 * len(steps)
    assert values.get("token_counts_complete") is True


def test_work_that_cannot_be_released_is_only_a_warning(
    preview_case: _PreviewCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(SAVE_STORY)

    async def fail(work_session: AsyncSession) -> None:
        raise TimeoutError

    monkeypatch.setattr(reply_preview_service, "roll_back_work_session", fail)

    with caplog.at_level(logging.INFO, logger="app"):
        model = _run_task(preview_case, monkeypatch, [_write()])

    _assert_saved_and_paid_once(preview_case, model)
    [warning] = [record for record in caplog.records if record.levelname == "WARNING"]
    assert vars(warning).get("error_type") == "TimeoutError"
    assert vars(warning).get("reply_preview_id") == str(preview_case.preview_id)


def test_silent_work_connection_is_left_after_a_short_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(SAVE_STORY)
    monkeypatch.setattr(background_save, "WORK_ROLLBACK_SECONDS", 0.01)

    class SilentSession(AsyncSession):
        async def rollback(self) -> None:
            await asyncio.Event().wait()

    async def roll_back() -> None:
        async with asyncio.timeout(5):
            await background_save.roll_back_work_session(SilentSession())

    start_time = datetime.now(UTC)
    with pytest.raises(TimeoutError):
        asyncio.run(roll_back())
    assert datetime.now(UTC) - start_time < timedelta(seconds=4)


# --- Privacy ---


def test_no_text_of_the_preview_reaches_a_log_line_or_an_error(
    preview_case: _PreviewCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(PRIVACY_STORY)
    _use_missing_source(preview_case)
    seen_representations: list[str] = []
    save_preview = reply_preview_service._save_preview
    lock_rows = reply_preview_service._lock_letter_and_preview

    async def lock_and_keep_representations(*arguments: object) -> ReplyPreview:
        seen_representations.extend(repr(argument) for argument in arguments)
        return await lock_rows(*arguments)  # type: ignore[arg-type]  # Passed on as they came.

    async def save_and_keep_representations(*arguments: object) -> None:
        seen_representations.extend(repr(argument) for argument in arguments)
        await save_preview(*arguments)  # type: ignore[arg-type]  # Passed on as they came.
        raise RuntimeError("Invented error after the saving")

    monkeypatch.setattr(
        reply_preview_service, "_lock_letter_and_preview", lock_and_keep_representations
    )
    monkeypatch.setattr(
        reply_preview_service, "_save_preview", save_and_keep_representations
    )

    # Act: an invalid answer first, then an error when every text is in memory.
    with caplog.at_level(logging.DEBUG, logger="app"):
        _run_task(preview_case, monkeypatch, [_write_invalid(), _write()])

    # Assert: the rollback took the text back.
    assert preview_case.read_state() == ("failed", "internal_error", 1)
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
        SUMMARY,
        UNCERTAINTY_NOTE,
        SEARCH_QUERY,
        PREVIEW_TEXT,
        PREVIEW_TEXT.splitlines()[0],
        OPEN_QUESTION,
        "kein bengalischer Text",
    ):
        assert secret_text not in output


def test_tools_of_the_preview_show_no_key_in_their_repr(
    preview_case: _PreviewCase,
) -> None:
    allure.dynamic.story(PRIVACY_STORY)

    tools = replies_tasks.build_reply_preview_tools(get_settings())

    for part in (tools, tools.source_tools):
        assert "encryption_keys" not in repr(part)
        assert "build_embedding_model" not in repr(part)


def test_the_preview_reads_as_many_chunks_as_its_own_setting_says(
    preview_case: _PreviewCase,
) -> None:
    allure.dynamic.story("RAG §6")
    settings = get_settings().model_copy(
        update={"retrieval_top_k": 9, "tool_search_results_limit": 3}
    )

    tools = replies_tasks.build_reply_preview_tools(settings)

    # Not the limit of the search tool in the chat.
    assert tools.source_tools.chunk_count == 9
