"""Questions of the user in the letter chat (API_DESIGN §4.5).

This chat never changes the reply. So it asks neither for the preview nor for
the German letter, and an open answer of the reply chat does not stop it. It
takes the same lock as the reply chat, because both share the limit of the plan.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_task_sender import BackgroundTaskSender
from app.core.encryption import EncryptionKeys
from app.core.letter_usage_limit import LetterUsageLimit
from app.features.letters import service as letters_service
from app.features.replies.chat_answer_start_service import (
    check_message_is_in_chat,
    queue_failed_answer_again,
    save_question_with_open_answer,
)
from app.features.replies.constants import ChatKind
from app.features.replies.exceptions import InvalidReplyStateError


async def send_explanation_chat_question(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    question_text: str,
    now: datetime,
    letter_usage_limit: LetterUsageLimit,
    encryption_keys: EncryptionKeys,
    task_sender: BackgroundTaskSender,
) -> None:
    """Save a question about the letter and start the work on its answer.

    A refused question is neither saved nor counted.

    Args:
        database_session: The session of the request. The caller commits.
        user_id: The user who asks.
        letter_id: The letter.
        question_text: The cleaned and checked question.
        now: The current time, for the plan.
        letter_usage_limit: How much AI work the letter may use.
        encryption_keys: The keys for the text.
        task_sender: Sends the task after the commit.

    Raises:
        LetterNotFoundError: This user has no letter with this id.
        InvalidLetterStateError: The letter is not ready.
        InvalidReplyStateError: The user has composed the letter, or an answer of
            this chat is open.
        AccountReadOnlyError: The user has no plan any more.
        ChatMessageLimitReachedError: Both chats together have all questions
            that the plan allows.
        LetterUsageLimitReachedError: The AI work of the letter has reached its
            limit.
        RuntimeError: The letter has no transaction.
    """
    await _lock_letter_with_text(database_session, user_id=user_id, letter_id=letter_id)
    await save_question_with_open_answer(
        database_session,
        chat_kind=ChatKind.EXPLANATION,
        user_id=user_id,
        letter_id=letter_id,
        question_text=question_text,
        now=now,
        letter_usage_limit=letter_usage_limit,
        encryption_keys=encryption_keys,
        task_sender=task_sender,
    )


async def retry_explanation_chat_answer(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    chat_message_id: UUID,
    letter_usage_limit: LetterUsageLimit,
    task_sender: BackgroundTaskSender,
) -> None:
    """Let a failed answer of the letter chat wait for the work again.

    It is no new question, so it is not counted against the plan. But it costs
    money, so the usage limit of the letter counts here too.

    Args:
        database_session: The session of the request. The caller commits.
        user_id: The user who asks.
        letter_id: The letter.
        chat_message_id: The failed answer.
        letter_usage_limit: How much AI work the letter may use.
        task_sender: Sends the task after the commit.

    Raises:
        LetterNotFoundError: This user has no letter with this id.
        InvalidLetterStateError: The letter is not ready.
        ChatMessageNotFoundError: The letter chat of the letter has no such
            message.
        InvalidReplyStateError: The user has composed the letter, or this is not
            a failed answer at the end of the chat.
        LetterUsageLimitReachedError: The AI work of the letter has reached its
            limit.
        RuntimeError: The letter has no transaction.
    """
    await _lock_letter_with_text(database_session, user_id=user_id, letter_id=letter_id)
    await check_message_is_in_chat(
        database_session,
        chat_kind=ChatKind.EXPLANATION,
        user_id=user_id,
        letter_id=letter_id,
        chat_message_id=chat_message_id,
    )
    await queue_failed_answer_again(
        database_session,
        chat_kind=ChatKind.EXPLANATION,
        user_id=user_id,
        letter_id=letter_id,
        chat_message_id=chat_message_id,
        letter_usage_limit=letter_usage_limit,
        task_sender=task_sender,
    )


async def _lock_letter_with_text(
    database_session: AsyncSession, *, user_id: UUID, letter_id: UUID
) -> None:
    # The lock comes first. Everything after it is read after a possible wait.
    await letters_service.lock_ready_letter(
        database_session, user_id=user_id, letter_id=letter_id
    )
    # A ready letter without a text is always one that the user has composed.
    # There is nothing to explain.
    if not await letters_service.has_letter_text(
        database_session, user_id=user_id, letter_id=letter_id
    ):
        raise InvalidReplyStateError("A letter without a text has no letter chat.")
