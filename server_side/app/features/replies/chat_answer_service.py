"""The answers of the AI in the chats of a letter (ARCHITECTURE §7.2, §7.11).

Only the worker uses this module. One answer has three parts:

1. Read everything in one short snapshot, also whether the letter may still cost
   something.
2. Let the model work, for up to ten minutes. The loop has a session of its own,
   and nobody holds a row lock. Its cost is saved at once.
3. Lock the letter, the answer and the preview, check that nothing has changed,
   and save everything together. This is a short transaction of its own, and only
   this part is tried again (MEMORY D-346).

The transaction of the work holds only its advisory lock and never a lock on a
row. So the save never waits for it, and a dead connection of the work loses no
paid answer.

A failed loop changes nothing except the cost, and a preview that somebody else
has changed is never overwritten. No log line and no error holds a text
(SECURITY §15).
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final, cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.background_work import BackgroundWorkStoppedError, WorkStopReason
from app.core.database import open_read_only_snapshot
from app.core.date_and_time import Clock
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
from app.core.search_rules import SearchRules
from app.features.knowledge.knowledge_block_service import (
    build_searched_blocks,
    build_source_references,
    load_knowledge_blocks,
)
from app.features.knowledge.tools import SearchOfficialSourcesToolOutput
from app.features.letters import service as letters_service
from app.features.letters.chat_letter_service import LetterForChat, find_letter_for_chat
from app.features.letters.exceptions import LetterNotFoundError
from app.features.replies import repository
from app.features.replies.chat_answer_text import build_complete_answer_text
from app.features.replies.constants import (
    ChatKind,
    ChatMessageErrorCode,
    ChatMessageStatus,
    GenerationStatus,
)
from app.features.replies.exceptions import ChatKindNotSupportedError
from app.features.replies.models import LetterChatMessage, ReplyPreview
from app.features.replies.preview_changes import ChangedPreview
from app.features.replies.reply_chat_answer import (
    build_reply_chat_request,
    list_source_texts,
    read_chat_answer,
)
from app.features.replies.schemas import ReplyChatAnswerResult
from app.features.replies.tools import UpdateReplyPreviewToolOutput
from app.features.transactions import service as transactions_service
from app.features.transactions.constants import ToolCallOperationType
from app.features.transactions.tool_loop_recorder import TransactionToolLoopRecorder
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm.base import LlmRequest, LlmResult
from app.integrations.llm.client import LlmClient
from app.integrations.llm.prompt_building import (
    ChatMessage,
    ChatMessageRole,
    KnowledgeBlock,
)
from app.integrations.llm.prompt_files import PromptFile, PromptStep
from app.integrations.llm.tool_calling import (
    SuccessfulToolRun,
    ToolLoopResult,
    run_tool_calling_loop,
)
from app.integrations.llm.tools import (
    StepTools,
    ToolResources,
    ToolScope,
    TransactionTokenPayer,
)

# A dead connection can hang, and the save has only a few seconds.
WORK_ROLLBACK_SECONDS: Final = 2.0

logger = logging.getLogger(__name__)


# `repr=False`: the parts hold keys (SECURITY §15).
@dataclass(frozen=True, kw_only=True, repr=False)
class ChatAnswerTools:
    """With what an answer is written. The task module builds it.

    Attributes:
        session_factory: Opens the sessions beside the one of the work. Up to
            three are open at the same time: loop, tool and saved cost.
        build_llm_client: Builds the client of the model.
        step_tools: The tools of the step `reply_chat_answer`.
        prompt_file: The prompt of the same step.
        build_embedding_model: Builds the model for the search tool.
        search_rules: The numbers of the search.
        search_results_limit: How many chunks one search gives.
        history_message_limit: How many earlier messages the model reads.
        max_tool_rounds: How many rounds with tools the loop has.
        letter_usage_limit: How much AI work the letter may use.
        encryption_keys: The keys for the texts.
        clock: Tells the current time.
    """

    session_factory: async_sessionmaker[AsyncSession]
    build_llm_client: Callable[[], LlmClient]
    step_tools: StepTools
    prompt_file: PromptFile
    build_embedding_model: Callable[[], EmbeddingModel]
    search_rules: SearchRules
    search_results_limit: int
    history_message_limit: int
    max_tool_rounds: int
    letter_usage_limit: LetterUsageLimit
    encryption_keys: EncryptionKeys
    clock: Clock


# `repr=False`: the data are the texts of the user.
@dataclass(frozen=True, kw_only=True, repr=False)
class _PreviewContent:
    preview_id: UUID
    preview_text: str
    open_questions: tuple[str, ...]


@dataclass(frozen=True, kw_only=True, repr=False)
class _ChatSnapshot:
    letter_id: UUID
    letter: LetterForChat
    transaction_id: UUID
    is_usage_limit_reached: bool
    # The start of the work that this run belongs to.
    work_start_count: int
    question_text: str
    earlier_messages: tuple[ChatMessage, ...]
    knowledge_blocks: tuple[KnowledgeBlock, ...]
    # `None` when the letter has no finished preview any more.
    preview: _PreviewContent | None


@dataclass(frozen=True, kw_only=True, repr=False)
class _WrittenAnswer:
    # The text of the model together with the parts that our code writes.
    message_text: str
    loop_result: ToolLoopResult[ReplyChatAnswerResult]


async def answer_chat_message(
    database_session: AsyncSession, chat_message_id: UUID, *, tools: ChatAnswerTools
) -> None:
    """Write the answer of the chat to which the message belongs.

    Both chats share one status column, so they share one task, and this
    function chooses the work (MEMORY D-274).

    Args:
        database_session: The session of the background work. It only holds the
            lock of the work. The answer is saved and committed in a session of
            its own.
        chat_message_id: The waiting answer.
        tools: With what the answer is written.

    Raises:
        BackgroundWorkStoppedError: Always when an answer was saved or ended as
            failed here, because nothing is left to do for the session of the
            work. Also when the answer is gone or belongs to another run.
        ChatKindNotSupportedError: Nothing answers this chat yet.
        LlmStepFailedError: The model gave no usable answer.
        SaveFailedError: The answer is paid, but no try to save it worked.
    """
    async with open_read_only_snapshot(tools.session_factory) as session:
        answer = await repository.find_chat_message(session, chat_message_id)
        if answer is None:
            raise BackgroundWorkStoppedError(WorkStopReason.ROW_DELETED)
        if answer.chat_kind != ChatKind.REPLY:
            raise ChatKindNotSupportedError
        snapshot = await _read_snapshot(session, answer, tools)

    old_preview = snapshot.preview
    written_answer: _WrittenAnswer | None = None
    # Without the preview, the model cannot answer. At the limit, it must not.
    # Both cost nothing.
    if old_preview is not None and not snapshot.is_usage_limit_reached:
        loop_result = await _ask_model(snapshot, old_preview, tools)
        # Before the locks, because a long preview with many equal sentences needs up
        # to a second. In a thread, so the event loop goes on.
        written_answer = await asyncio.to_thread(
            _write_answer, old_preview, loop_result
        )

    async def save(save_session: AsyncSession) -> ChatMessageErrorCode | None:
        answer = await _lock_letter_and_answer(save_session, chat_message_id, snapshot)
        if old_preview is None:
            error_code: ChatMessageErrorCode | None = (
                ChatMessageErrorCode.PREVIEW_CHANGED
            )
        elif written_answer is None:
            error_code = ChatMessageErrorCode.LETTER_USAGE_LIMIT_REACHED
        else:
            error_code = await _save_answer(
                save_session, answer, snapshot, old_preview, written_answer, tools
            )
        if error_code is not None:
            await _save_failure(save_session, answer, error_code, database_session)
        return error_code

    try:
        error_code = await save_in_own_transaction(tools.session_factory, save)
    finally:
        # Only after the last try to save. From here on, nothing needs this session,
        # and a query on its dead connection would wait until the time limit.
        await _release_work_session(database_session, chat_message_id)

    if error_code is None:
        raise BackgroundWorkStoppedError(WorkStopReason.RESULT_SAVED)
    logger.info(
        "A chat answer ended without a text",
        extra={"chat_message_id": str(chat_message_id), "error_code": error_code},
    )
    # No second run by itself: it would only cost money again. The user sees the
    # code and decides.
    raise BackgroundWorkStoppedError(WorkStopReason.WORK_ENDED)


async def _read_snapshot(
    session: AsyncSession, answer: LetterChatMessage, tools: ChatAnswerTools
) -> _ChatSnapshot:
    encryption_keys = tools.encryption_keys
    letter = await find_letter_for_chat(
        session, letter_id=answer.letter_id, encryption_keys=encryption_keys
    )
    # The foreign key deletes the chat together with its letter.
    letter = cast(LetterForChat, letter)

    # The last one is the question. It does not count as history.
    *earlier_messages, question = await repository.list_ready_messages_before(
        session, answer, tools.history_message_limit + 1
    )
    preview = await repository.find_preview_of_letter(session, answer.letter_id)
    transaction_id = await transactions_service.get_transaction_id_of_letter(
        session, answer.letter_id
    )
    return _ChatSnapshot(
        letter_id=answer.letter_id,
        letter=letter,
        transaction_id=transaction_id,
        is_usage_limit_reached=await transactions_service.is_usage_limit_reached(
            session, transaction_id, tools.letter_usage_limit
        ),
        work_start_count=answer.work_start_count,
        question_text=_decrypt_message(question, encryption_keys),
        earlier_messages=tuple(
            ChatMessage(
                role=ChatMessageRole(message.sender_role),
                text=_decrypt_message(message, encryption_keys),
            )
            for message in earlier_messages
        ),
        knowledge_blocks=await load_knowledge_blocks(session, letter.source_chunk_ids),
        preview=_read_ready_preview(preview, encryption_keys),
    )


def _decrypt_message(
    message: LetterChatMessage, encryption_keys: EncryptionKeys
) -> str:
    return decrypt_text_column_value(
        # A finished message always has a text (`text_set_exactly_when_ready`).
        cast(bytes, message.message_text_encrypted),
        LetterChatMessage.__tablename__,
        "message_text_encrypted",
        message.id,
        encryption_keys,
    )


def _read_ready_preview(
    preview: ReplyPreview | None, encryption_keys: EncryptionKeys
) -> _PreviewContent | None:
    if preview is None or preview.generation_status != GenerationStatus.READY:
        return None
    # A finished preview always has both values.
    preview_text = decrypt_text_column_value(
        cast(bytes, preview.bengali_preview_encrypted),
        ReplyPreview.__tablename__,
        "bengali_preview_encrypted",
        preview.id,
        encryption_keys,
    )
    open_questions = decrypt_json_column_value(
        preview.open_questions_encrypted,
        ReplyPreview.__tablename__,
        "open_questions_encrypted",
        preview.id,
        encryption_keys,
    )
    return _PreviewContent(
        preview_id=preview.id,
        preview_text=preview_text,
        open_questions=tuple(cast(list[str], open_questions)),
    )


async def _ask_model(
    snapshot: _ChatSnapshot, preview: _PreviewContent, tools: ChatAnswerTools
) -> ToolLoopResult[ReplyChatAnswerResult]:
    first_request: LlmRequest = build_reply_chat_request(
        letter_text=snapshot.letter.letter_text,
        knowledge_blocks=snapshot.knowledge_blocks,
        reply_preview=preview.preview_text,
        open_questions=preview.open_questions,
        earlier_messages=snapshot.earlier_messages,
        user_message=snapshot.question_text,
        history_message_limit=tools.history_message_limit,
        tools=tools.step_tools.build_llm_tool_definitions(),
        prompt_file=tools.prompt_file,
    )

    def read_answer(
        llm_result: LlmResult, successful_runs: tuple[SuccessfulToolRun, ...]
    ) -> ReplyChatAnswerResult:
        known_blocks = _list_known_blocks(snapshot, successful_runs)
        return read_chat_answer(
            llm_result,
            [block.chunk_id for block in known_blocks],
            has_new_preview=any(
                isinstance(run.output, UpdateReplyPreviewToolOutput)
                for run in successful_runs
            ),
        )

    async def is_cost_limit_reached() -> bool:
        # A new session each time: it must see the cost of the round before.
        async with tools.session_factory() as session:
            return await transactions_service.is_usage_limit_reached(
                session, snapshot.transaction_id, tools.letter_usage_limit
            )

    # The session of the work is already in a transaction, so the loop needs
    # its own one. The tools only read with it.
    async with tools.session_factory() as loop_session:
        return await run_tool_calling_loop(
            tools.build_llm_client(),
            PromptStep.REPLY_CHAT_ANSWER,
            first_request,
            read_answer,
            step_tools=tools.step_tools,
            scope=ToolScope(
                user_id=snapshot.letter.user_id,
                letter_id=snapshot.letter_id,
                authority_id=snapshot.letter.authority_id,
                token_payer=TransactionTokenPayer(
                    transaction_id=snapshot.transaction_id
                ),
            ),
            resources=ToolResources(
                database_session=loop_session,
                session_factory=tools.session_factory,
                clock=tools.clock,
                build_embedding_model=tools.build_embedding_model,
                search_rules=tools.search_rules,
                search_results_limit=tools.search_results_limit,
                encryption_keys=tools.encryption_keys,
                # New for each answer, and exactly what the model has got. So the
                # tool never starts from a text that somebody else has changed.
                reply_preview_holder=ReplyPreviewHolder(
                    letter_id=snapshot.letter_id,
                    preview_text=preview.preview_text,
                    open_questions=preview.open_questions,
                    source_texts=list_source_texts(
                        letter_text=snapshot.letter.letter_text,
                        knowledge_blocks=snapshot.knowledge_blocks,
                        earlier_messages=snapshot.earlier_messages,
                        user_message=snapshot.question_text,
                        history_message_limit=tools.history_message_limit,
                    ),
                ),
            ),
            recorder=TransactionToolLoopRecorder(
                session_factory=tools.session_factory,
                transaction_id=snapshot.transaction_id,
                operation_type=ToolCallOperationType.CHAT_ANSWER,
                prompt_version=tools.prompt_file.prompt_version,
            ),
            max_tool_rounds=tools.max_tool_rounds,
            is_cost_limit_reached=is_cost_limit_reached,
        )


def _list_known_blocks(
    snapshot: _ChatSnapshot, tool_runs: Sequence[SuccessfulToolRun]
) -> tuple[KnowledgeBlock, ...]:
    # What the model has really seen: the given sources, then the found ones.
    search_outputs = [
        run.output
        for run in tool_runs
        if isinstance(run.output, SearchOfficialSourcesToolOutput)
    ]
    return (*snapshot.knowledge_blocks, *build_searched_blocks(search_outputs))


def _write_answer(
    old_preview: _PreviewContent, loop_result: ToolLoopResult[ReplyChatAnswerResult]
) -> _WrittenAnswer:
    message_text = build_complete_answer_text(
        loop_result.answer,
        old_preview=ChangedPreview(
            preview_text=old_preview.preview_text,
            open_questions=old_preview.open_questions,
        ),
        tool_outputs=[run.output for run in loop_result.tool_runs],
        failed_tool_names=loop_result.failed_tool_names,
    )
    return _WrittenAnswer(message_text=message_text, loop_result=loop_result)


async def _save_answer(
    save_session: AsyncSession,
    answer: LetterChatMessage,
    snapshot: _ChatSnapshot,
    old_preview: _PreviewContent,
    written_answer: _WrittenAnswer,
    tools: ChatAnswerTools,
) -> ChatMessageErrorCode | None:
    # The letter and the answer are locked. A code means that nothing is saved.
    encryption_keys = tools.encryption_keys
    loop_result = written_answer.loop_result

    # The last one has the changes of every accepted call before it. A refused call
    # has another class.
    new_previews = [
        run.output
        for run in loop_result.tool_runs
        if isinstance(run.output, UpdateReplyPreviewToolOutput)
    ]
    if new_previews:
        # The model has worked with the old preview. When it is not the same any
        # more, the new one would delete the change of somebody else.
        preview = await repository.lock_preview_of_letter(
            save_session, snapshot.letter_id
        )
        # Compared after the decryption: a new key changes only the bytes.
        if (
            preview is None
            or _read_ready_preview(preview, encryption_keys) != old_preview
        ):
            return ChatMessageErrorCode.PREVIEW_CHANGED
        _set_new_preview(preview, old_preview, new_previews[-1], tools)

    # One UPDATE for all of it: the database accepts no part alone.
    checked_answer = loop_result.answer
    answer.message_text_encrypted = encrypt_text_column_value(
        # Also the next question gets this text as history.
        written_answer.message_text,
        LetterChatMessage.__tablename__,
        "message_text_encrypted",
        answer.id,
        encryption_keys,
    )
    answer.answer_basis = checked_answer.answer_basis
    answer.source_references = build_source_references(
        checked_answer.used_knowledge_ids,
        _list_known_blocks(snapshot, loop_result.tool_runs),
    )
    answer.preview_was_updated = bool(new_previews)
    answer.processing_status = ChatMessageStatus.READY
    await save_session.flush()
    return None


async def _lock_letter_and_answer(
    save_session: AsyncSession, chat_message_id: UUID, snapshot: _ChatSnapshot
) -> LetterChatMessage:
    # The letter comes first, as in every request that changes the reply. So
    # nobody waits for us while we wait for them.
    try:
        await letters_service.lock_ready_letter(
            save_session,
            user_id=snapshot.letter.user_id,
            letter_id=snapshot.letter_id,
        )
    except LetterNotFoundError as error:
        raise BackgroundWorkStoppedError(WorkStopReason.ROW_DELETED) from error

    # Another authority deletes the chat, but not the letter (PRD E-09).
    answer = await repository.lock_chat_message(save_session, chat_message_id)
    if answer is None:
        raise BackgroundWorkStoppedError(WorkStopReason.ROW_DELETED)
    # The job for stuck work can have ended this run and started another one. Or
    # an earlier try has saved the answer, and only its confirmation was lost.
    is_same_start = answer.work_start_count == snapshot.work_start_count
    if answer.processing_status == ChatMessageStatus.READY and is_same_start:
        raise BackgroundWorkStoppedError(WorkStopReason.RESULT_SAVED)
    if answer.processing_status != ChatMessageStatus.PROCESSING:
        raise BackgroundWorkStoppedError(WorkStopReason.WORK_ENDED)
    if not is_same_start:
        raise BackgroundWorkStoppedError(WorkStopReason.OTHER_RUN)
    return answer


def _set_new_preview(
    preview: ReplyPreview,
    old_preview: _PreviewContent,
    new_preview: UpdateReplyPreviewToolOutput,
    tools: ChatAnswerTools,
) -> None:
    preview.open_questions_encrypted = encrypt_json_column_value(
        list(new_preview.open_questions),
        ReplyPreview.__tablename__,
        "open_questions_encrypted",
        preview.id,
        tools.encryption_keys,
    )
    # A new time makes the German letter look outdated, so the same text keeps
    # its time (MEMORY D-336).
    if new_preview.preview_text != old_preview.preview_text:
        preview.bengali_preview_encrypted = encrypt_text_column_value(
            new_preview.preview_text,
            ReplyPreview.__tablename__,
            "bengali_preview_encrypted",
            preview.id,
            tools.encryption_keys,
        )
        preview.text_changed_at = tools.clock.now()


async def _save_failure(
    save_session: AsyncSession,
    answer: LetterChatMessage,
    error_code: ChatMessageErrorCode,
    work_session: AsyncSession,
) -> None:
    answer.processing_status = ChatMessageStatus.FAILED
    answer.error_code = error_code
    await save_session.flush()

    # From the commit on, the user can ask for a new try. Its task would find the
    # lock of this run and stop, so the lock goes first. Until the commit, our
    # lock on the row keeps every other run away.
    await _release_work_session(work_session, answer.id)


async def _release_work_session(
    work_session: AsyncSession, chat_message_id: UUID
) -> None:
    # It frees the advisory lock. A second call changes nothing. A problem here
    # never changes what is saved, so it is only a warning.
    try:
        async with asyncio.timeout(WORK_ROLLBACK_SECONDS):
            await work_session.rollback()
    except Exception as error:
        logger.warning(
            "The session of a chat answer could not be released",
            extra={
                "chat_message_id": str(chat_message_id),
                "error_type": type(error).__name__,
            },
        )
