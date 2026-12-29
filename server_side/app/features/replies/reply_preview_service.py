"""The work that writes the Bengali preview of a reply (ARCHITECTURE §7.2, RAG §6.2).

Only the worker uses this module. One run has four parts:

1. Read everything in one short snapshot.
2. Get the sources, with a new search only when one of them is gone, and let the
   model write. Nobody holds a row lock. A search and the model can cost money.
3. Save the cost of every model call, before the result. So no later error loses it.
4. Lock the letter and the preview, check that this run still owns the row, and
   save the text. Only this part and the cost are tried again (MEMORY D-346).

The usage limit of the letter never stops this work: the user always gets a first
result (MEMORY D-349). No log line and no error holds a text (SECURITY §15).
"""

import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.background_work import BackgroundWorkStoppedError, WorkStopReason
from app.core.database import open_read_only_snapshot
from app.core.date_and_time import Clock
from app.core.encryption import EncryptionKeys
from app.core.repeated_save import save_in_own_transaction
from app.features.knowledge.knowledge_block_service import load_knowledge_blocks
from app.features.letters import service as letters_service
from app.features.letters.chat_letter_service import (
    LetterForReply,
    find_letter_for_reply,
)
from app.features.letters.exceptions import (
    InvalidLetterStateError,
    LetterNotFoundError,
)
from app.features.letters.explanation_block import build_explanation_block
from app.features.letters.explanation_facts_service import find_explanation_facts
from app.features.replies import repository
from app.features.replies.background_save import (
    check_run_may_save,
    roll_back_work_session,
)
from app.features.replies.constants import GenerationStatus
from app.features.replies.exceptions import LetterNotUsableForPreviewError
from app.features.replies.models import ReplyPreview
from app.features.replies.preview_columns import set_open_questions, set_preview_text
from app.features.replies.reply_preview import (
    build_reply_preview_request,
    read_reply_preview_answer,
)
from app.features.replies.reply_sources_service import (
    ReplySourceTools,
    get_reply_sources,
)
from app.features.replies.schemas import ReplyPreviewResult
from app.features.transactions import service as transactions_service
from app.features.transactions.constants import TokenUsageOperationType
from app.features.transactions.model_call_recorder import record_model_calls_of_step
from app.integrations.llm.call_results import LlmCallUsage, LlmStepFailedError
from app.integrations.llm.client import LlmClient, LlmStepLimits
from app.integrations.llm.prompt_building import KnowledgeBlock, TextBlock
from app.integrations.llm.prompt_files import PromptFile, PromptStep

# All calls of the model together. The limit of one call is a setting without a
# maximum, and the time of the task must be known before. With the default of 180
# seconds for one call, this is exactly what the client allows for a step.
REPLY_PREVIEW_MODEL_TIME_LIMIT_SECONDS: Final = 360.0

logger = logging.getLogger(__name__)


# `repr=False`: the parts hold keys (SECURITY §15).
@dataclass(frozen=True, kw_only=True, repr=False)
class ReplyPreviewTools:
    """With what a preview is written. The task module builds it.

    Attributes:
        session_factory: Opens the sessions beside the one of the work.
        build_llm_client: Builds the client of the model.
        prompt_file: The prompt of the step `reply_preview`.
        source_tools: With what a new search works.
        encryption_keys: The keys for the texts.
        clock: Tells the current time.
    """

    session_factory: async_sessionmaker[AsyncSession]
    build_llm_client: Callable[[], LlmClient]
    prompt_file: PromptFile
    source_tools: ReplySourceTools
    encryption_keys: EncryptionKeys
    clock: Clock


# `repr=False`: the data are the texts of the user.
@dataclass(frozen=True, kw_only=True, repr=False)
class _PreviewSnapshot:
    letter_id: UUID
    letter: LetterForReply
    letter_text: str
    explanation_block: TextBlock
    stored_blocks: tuple[KnowledgeBlock, ...]
    transaction_id: UUID
    # The start of the work that this run belongs to.
    work_start_count: int


async def create_reply_preview(
    database_session: AsyncSession, reply_preview_id: UUID, *, tools: ReplyPreviewTools
) -> None:
    """Write the first text of a waiting preview.

    Args:
        database_session: The session of the background work. It only holds the
            lock of the work. The text is saved and committed in a session of
            its own.
        reply_preview_id: The waiting preview.
        tools: With what the preview is written.

    Raises:
        BackgroundWorkStoppedError: Always when the preview was saved, because
            nothing is left to do for the session of the work. Also when the
            preview is gone or belongs to another run.
        LetterNotUsableForPreviewError: The letter is not ready, or it has no
            text or no explanation.
        EmbeddingProviderError: A new search was needed and failed.
        LlmStepFailedError: The model gave no usable answer.
        SaveFailedError: The answer is paid, but no try to save it worked.
    """
    async with open_read_only_snapshot(tools.session_factory) as session:
        snapshot = await _read_snapshot(session, reply_preview_id, tools)

    knowledge_blocks = await get_reply_sources(
        snapshot.letter,
        snapshot.stored_blocks,
        transaction_id=snapshot.transaction_id,
        tools=tools.source_tools,
    )
    result = await _ask_model(snapshot, knowledge_blocks, tools)

    async def save(save_session: AsyncSession) -> None:
        preview = await _lock_letter_and_preview(
            save_session, reply_preview_id, snapshot
        )
        await _save_preview(save_session, preview, result, tools)

    try:
        await save_in_own_transaction(tools.session_factory, save)
    finally:
        # Only after the last try to save. From here on, nothing needs this session,
        # and a query on its dead connection would wait until the time limit.
        await _release_work_session(database_session, reply_preview_id)
    raise BackgroundWorkStoppedError(WorkStopReason.RESULT_SAVED)


async def _read_snapshot(
    session: AsyncSession, reply_preview_id: UUID, tools: ReplyPreviewTools
) -> _PreviewSnapshot:
    preview = await repository.find_preview(session, reply_preview_id)
    if preview is None:
        raise BackgroundWorkStoppedError(WorkStopReason.ROW_DELETED)

    letter = await find_letter_for_reply(
        session, letter_id=preview.letter_id, encryption_keys=tools.encryption_keys
    )
    # The foreign key deletes the preview together with its letter.
    letter = cast(LetterForReply, letter)
    facts = await find_explanation_facts(
        session,
        user_id=letter.user_id,
        letter_id=preview.letter_id,
        encryption_keys=tools.encryption_keys,
    )
    # Checked before every call that costs money.
    if not letter.is_ready or letter.letter_text is None or facts is None:
        raise LetterNotUsableForPreviewError

    return _PreviewSnapshot(
        letter_id=preview.letter_id,
        letter=letter,
        letter_text=letter.letter_text,
        explanation_block=build_explanation_block(
            summary=facts.summary,
            required_actions=facts.required_actions,
            effective_deadline=facts.deadline,
            reply_needed_reason=facts.reply_needed_reason,
            uncertainty_note=facts.uncertainty_note,
        ),
        stored_blocks=await load_knowledge_blocks(session, letter.source_chunk_ids),
        transaction_id=await transactions_service.get_transaction_id_of_letter(
            session, preview.letter_id
        ),
        work_start_count=preview.work_start_count,
    )


async def _ask_model(
    snapshot: _PreviewSnapshot,
    knowledge_blocks: tuple[KnowledgeBlock, ...],
    tools: ReplyPreviewTools,
) -> ReplyPreviewResult:
    request = build_reply_preview_request(
        snapshot.letter_text,
        snapshot.explanation_block,
        knowledge_blocks,
        tools.prompt_file,
    )

    async def record_calls(calls: tuple[LlmCallUsage, ...]) -> None:
        await record_model_calls_of_step(
            tools.session_factory,
            transaction_id=snapshot.transaction_id,
            operation_type=TokenUsageOperationType.REPLY_PREVIEW,
            prompt_version=tools.prompt_file.prompt_version,
            calls=calls,
        )

    try:
        client_result = await tools.build_llm_client().generate_answer(
            PromptStep.REPLY_PREVIEW,
            request,
            read_reply_preview_answer,
            LlmStepLimits(max_seconds=REPLY_PREVIEW_MODEL_TIME_LIMIT_SECONDS),
        )
    except LlmStepFailedError as error:
        # Failed calls cost money too. A second error here must not hide the first
        # one, which decides the error code. It has its own log line.
        with contextlib.suppress(Exception):
            await record_calls(error.calls)
        raise
    await record_calls(client_result.calls)
    # Only a request with tools can end without a checked answer.
    return cast(ReplyPreviewResult, client_result.answer)


async def _lock_letter_and_preview(
    save_session: AsyncSession, reply_preview_id: UUID, snapshot: _PreviewSnapshot
) -> ReplyPreview:
    # The letter comes first, as in every request that changes the reply. So
    # nobody waits for us while we wait for them.
    letter_state_error: InvalidLetterStateError | None = None
    try:
        await letters_service.lock_ready_letter(
            save_session,
            user_id=snapshot.letter.user_id,
            letter_id=snapshot.letter_id,
        )
    except LetterNotFoundError as error:
        raise BackgroundWorkStoppedError(WorkStopReason.ROW_DELETED) from error
    except InvalidLetterStateError as error:
        letter_state_error = error

    # Another authority deletes the preview and starts the work on the letter
    # again (PRD E-09). So a letter that is not ready is only then a problem when
    # the preview is still there.
    preview = await repository.lock_preview(save_session, reply_preview_id)
    if preview is None:
        raise BackgroundWorkStoppedError(WorkStopReason.ROW_DELETED)
    if letter_state_error is not None:
        raise letter_state_error
    check_run_may_save(
        current_status=preview.generation_status,
        current_start_count=preview.work_start_count,
        own_start_count=snapshot.work_start_count,
    )
    return preview


async def _save_preview(
    save_session: AsyncSession,
    preview: ReplyPreview,
    result: ReplyPreviewResult,
    tools: ReplyPreviewTools,
) -> None:
    # One UPDATE for all of it: the database accepts no part alone.
    set_preview_text(
        preview,
        result.preview_text,
        changed_at=tools.clock.now(),
        encryption_keys=tools.encryption_keys,
    )
    set_open_questions(
        preview, result.open_questions, encryption_keys=tools.encryption_keys
    )
    preview.generation_status = GenerationStatus.READY
    await save_session.flush()


async def _release_work_session(
    work_session: AsyncSession, reply_preview_id: UUID
) -> None:
    # A problem here never changes what is saved, so it is only a warning.
    try:
        await roll_back_work_session(work_session)
    except Exception as error:
        logger.warning(
            "The session of a reply preview could not be released",
            extra={
                "reply_preview_id": str(reply_preview_id),
                "error_type": type(error).__name__,
            },
        )
