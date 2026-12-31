"""Questions of the user in the reply chat (API_DESIGN §4.6).

A module of its own, like `reply_state_service.py`: it asks the `letters`
feature, and `letters/service.py` calls `replies/service.py`.

Both functions lock the letter first and then read everything else. So two
requests for one letter always run one after the other: they never start two
answers and never go over the limit of the plan together. The rules that the
letter chat has too are in `chat_answer_start_service.py`.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_task_sender import BackgroundTaskSender
from app.core.encryption import EncryptionKeys
from app.core.letter_usage_limit import LetterUsageLimit
from app.features.letters import service as letters_service
from app.features.letters.ownership_service import select_own_letter_id
from app.features.replies import repository
from app.features.replies.chat_answer_start_service import (
    check_message_is_in_chat,
    queue_failed_answer_again,
    save_question_with_open_answer,
)
from app.features.replies.constants import ChatKind
from app.features.replies.exceptions import InvalidReplyStateError


async def send_reply_chat_question(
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
    """Save a question with its waiting answer and start the work on it.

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
        InvalidReplyStateError: The preview is not ready, an answer is open, or
            the German letter is being written.
        AccountReadOnlyError: The user has no plan any more.
        ChatMessageLimitReachedError: Both chats together have all questions
            that the plan allows.
        LetterUsageLimitReachedError: The AI work of the letter has reached its
            limit.
        RuntimeError: The letter has no transaction.
    """
    # The lock comes first. Everything below is read after a possible wait.
    await letters_service.lock_ready_letter(
        database_session, user_id=user_id, letter_id=letter_id
    )
    await _check_reply_can_change(
        database_session, user_id=user_id, letter_id=letter_id
    )
    await save_question_with_open_answer(
        database_session,
        chat_kind=ChatKind.REPLY,
        user_id=user_id,
        letter_id=letter_id,
        question_text=question_text,
        now=now,
        letter_usage_limit=letter_usage_limit,
        encryption_keys=encryption_keys,
        task_sender=task_sender,
    )


async def retry_reply_chat_answer(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    chat_message_id: UUID,
    letter_usage_limit: LetterUsageLimit,
    task_sender: BackgroundTaskSender,
) -> None:
    """Let a failed answer wait for the work again.

    It is no new question, so it is not counted, and it is also possible when
    the limit of the plan is reached. But it costs money like a question, so the
    usage limit of the letter counts here too.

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
        ChatMessageNotFoundError: The reply chat of the letter has no such
            message.
        InvalidReplyStateError: The preview is not ready, the German letter is
            being written, or this is not a failed answer at the end of the chat.
        LetterUsageLimitReachedError: The AI work of the letter has reached its
            limit.
        RuntimeError: The letter has no transaction.
    """
    await letters_service.lock_ready_letter(
        database_session, user_id=user_id, letter_id=letter_id
    )
    await check_message_is_in_chat(
        database_session,
        chat_kind=ChatKind.REPLY,
        user_id=user_id,
        letter_id=letter_id,
        chat_message_id=chat_message_id,
    )
    await _check_reply_can_change(
        database_session, user_id=user_id, letter_id=letter_id
    )
    await queue_failed_answer_again(
        database_session,
        chat_kind=ChatKind.REPLY,
        user_id=user_id,
        letter_id=letter_id,
        chat_message_id=chat_message_id,
        letter_usage_limit=letter_usage_limit,
        task_sender=task_sender,
    )


async def _check_reply_can_change(
    database_session: AsyncSession, *, user_id: UUID, letter_id: UUID
) -> None:
    # The rules of the reply chat alone. An answer here can change the preview.
    own_letter_id = select_own_letter_id(letter_id, user_id)
    if not await repository.has_ready_preview(database_session, own_letter_id):
        raise InvalidReplyStateError("The preview is not ready.")
    # The German letter is written from the preview, so it must not change now.
    if await repository.is_draft_being_generated(database_session, own_letter_id):
        raise InvalidReplyStateError("The German letter is being written.")
