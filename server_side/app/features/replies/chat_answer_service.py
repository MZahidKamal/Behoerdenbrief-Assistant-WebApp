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

Both chats use the same three parts. Only the second one differs: the reply chat
is here, because its preview is saved together with the answer. The letter chat
is in `explanation_chat_answer_service.py`.
"""

import asyncio
import logging
from dataclasses import dataclass
from typing import cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import BackgroundWorkStoppedError, WorkStopReason
from app.core.database import open_read_only_snapshot
from app.core.encryption import (
    EncryptionKeys,
    decrypt_json_column_value,
    decrypt_text_column_value,
    encrypt_text_column_value,
)
from app.core.repeated_save import save_in_own_transaction
from app.core.reply_preview_holder import ReplyPreviewHolder
from app.features.knowledge.knowledge_block_service import build_source_references
from app.features.letters import service as letters_service
from app.features.letters.exceptions import LetterNotFoundError
from app.features.replies import explanation_chat_answer_service, repository
from app.features.replies.background_save import (
    check_run_may_save,
    roll_back_work_session,
)
from app.features.replies.chat_answer_text import build_complete_answer_text
from app.features.replies.chat_loop_service import (
    ChatLoopTools,
    ChatSnapshot,
    ChatStep,
    list_known_blocks,
    read_chat_snapshot,
    run_chat_loop,
)
from app.features.replies.constants import (
    ChatKind,
    ChatMessageErrorCode,
    ChatMessageStatus,
    GenerationStatus,
)
from app.features.replies.models import LetterChatMessage, ReplyPreview
from app.features.replies.preview_changes import ChangedPreview
from app.features.replies.preview_columns import set_open_questions, set_preview_text
from app.features.replies.reply_chat_answer import (
    build_reply_chat_request,
    list_source_texts,
)
from app.features.replies.schemas import ReplyChatAnswerResult
from app.features.replies.tools import UpdateReplyPreviewToolOutput
from app.integrations.llm.base import LlmRequest
from app.integrations.llm.prompt_files import PromptFile, PromptStep
from app.integrations.llm.tool_calling import ToolLoopResult
from app.integrations.llm.tools import StepTools

logger = logging.getLogger(__name__)


# `repr=False`: the parts hold keys (SECURITY §15).
@dataclass(frozen=True, kw_only=True, repr=False)
class ChatAnswerTools(ChatLoopTools):
    """With what an answer of either chat is written. The task module builds it.

    Attributes:
        step_tools: The tools of the step `reply_chat_answer`.
        prompt_file: The prompt of the same step.
        explanation_chat_step: The step, the tools and the prompt of the letter
            chat.
    """

    step_tools: StepTools
    prompt_file: PromptFile
    explanation_chat_step: ChatStep


# `repr=False`: the data are the texts of the user.
@dataclass(frozen=True, kw_only=True, repr=False)
class _PreviewContent:
    preview_id: UUID
    preview_text: str
    open_questions: tuple[str, ...]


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
        LetterNotUsableForChatError: The letter of the letter chat has no text or
            no explanation.
        LlmStepFailedError: The model gave no usable answer.
        SaveFailedError: The answer is paid, but no try to save it worked.
    """
    old_preview: _PreviewContent | None = None
    # Only the letter chat builds its request here, because it needs the database.
    explanation_request: LlmRequest | None = None
    async with open_read_only_snapshot(tools.session_factory) as session:
        answer = await repository.find_chat_message(session, chat_message_id)
        if answer is None:
            raise BackgroundWorkStoppedError(WorkStopReason.ROW_DELETED)
        snapshot = await read_chat_snapshot(session, answer, tools)
        if answer.chat_kind == ChatKind.EXPLANATION:
            explanation_request = (
                await explanation_chat_answer_service.build_first_request(
                    session, snapshot, step=tools.explanation_chat_step, tools=tools
                )
            )
        else:
            preview = await repository.find_preview_of_letter(session, answer.letter_id)
            old_preview = _read_ready_preview(preview, tools.encryption_keys)

    # At the limit, the model must not answer. Then this costs nothing.
    written_answer: _WrittenAnswer | None = None
    if not snapshot.is_usage_limit_reached:
        written_answer = await _write_answer_with_model(
            snapshot, old_preview, explanation_request, tools
        )

    async def save(save_session: AsyncSession) -> ChatMessageErrorCode | None:
        answer = await _lock_letter_and_answer(save_session, chat_message_id, snapshot)
        if explanation_request is None and old_preview is None:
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


async def _write_answer_with_model(
    snapshot: ChatSnapshot,
    old_preview: _PreviewContent | None,
    explanation_request: LlmRequest | None,
    tools: ChatAnswerTools,
) -> _WrittenAnswer | None:
    if explanation_request is not None:
        loop_result = await explanation_chat_answer_service.ask_model(
            explanation_request,
            snapshot,
            step=tools.explanation_chat_step,
            tools=tools,
        )
        # Nothing was changed, so our code has nothing to add.
        return _WrittenAnswer(
            message_text=loop_result.answer.answer_text, loop_result=loop_result
        )
    # Without the preview, the model cannot answer in the reply chat.
    if old_preview is None:
        return None
    loop_result = await _ask_model(snapshot, old_preview, tools)
    # Before the locks, because a long preview with many equal sentences needs up
    # to a second. In a thread, so the event loop goes on.
    return await asyncio.to_thread(_write_answer, old_preview, loop_result)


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
    snapshot: ChatSnapshot, preview: _PreviewContent, tools: ChatAnswerTools
) -> ToolLoopResult[ReplyChatAnswerResult]:
    first_request = build_reply_chat_request(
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
    return await run_chat_loop(
        first_request,
        snapshot=snapshot,
        step=ChatStep(
            prompt_step=PromptStep.REPLY_CHAT_ANSWER,
            step_tools=tools.step_tools,
            prompt_file=tools.prompt_file,
        ),
        tools=tools,
        # New for each answer, and exactly what the model has got. So the tool
        # never starts from a text that somebody else has changed.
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
    )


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
    snapshot: ChatSnapshot,
    old_preview: _PreviewContent | None,
    written_answer: _WrittenAnswer,
    tools: ChatAnswerTools,
) -> ChatMessageErrorCode | None:
    # The letter and the answer are locked. A code means that nothing is saved.
    # The letter chat has no old preview, and none of its tools makes a new one.
    encryption_keys = tools.encryption_keys
    loop_result = written_answer.loop_result

    # The last one has the changes of every accepted call before it. A refused call
    # has another class.
    new_previews = [
        run.output
        for run in loop_result.tool_runs
        if isinstance(run.output, UpdateReplyPreviewToolOutput)
    ]
    if old_preview is not None and new_previews:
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
        list_known_blocks(snapshot, loop_result.tool_runs),
    )
    answer.preview_was_updated = bool(new_previews)
    answer.processing_status = ChatMessageStatus.READY
    await save_session.flush()
    return None


async def _lock_letter_and_answer(
    save_session: AsyncSession, chat_message_id: UUID, snapshot: ChatSnapshot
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
    check_run_may_save(
        current_status=answer.processing_status,
        current_start_count=answer.work_start_count,
        own_start_count=snapshot.work_start_count,
    )
    return answer


def _set_new_preview(
    preview: ReplyPreview,
    old_preview: _PreviewContent,
    new_preview: UpdateReplyPreviewToolOutput,
    tools: ChatAnswerTools,
) -> None:
    set_open_questions(
        preview, new_preview.open_questions, encryption_keys=tools.encryption_keys
    )
    # A new time makes the German letter look outdated, so the same text keeps
    # its time (MEMORY D-336).
    if new_preview.preview_text != old_preview.preview_text:
        set_preview_text(
            preview,
            new_preview.preview_text,
            changed_at=tools.clock.now(),
            encryption_keys=tools.encryption_keys,
        )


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
        await roll_back_work_session(work_session)
    except Exception as error:
        logger.warning(
            "The session of a chat answer could not be released",
            extra={
                "chat_message_id": str(chat_message_id),
                "error_type": type(error).__name__,
            },
        )
