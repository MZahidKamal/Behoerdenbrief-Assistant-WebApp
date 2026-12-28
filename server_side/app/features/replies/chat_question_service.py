"""Questions of the user in the reply chat (API_DESIGN §4.6).

A module of its own, like `reply_state_service.py`: it asks the `letters`
feature, and `letters/service.py` calls `replies/service.py`.

Both functions lock the letter first and then read everything else. So two
requests for one letter always run one after the other: they never start two
answers and never go over the limit of the plan together.
"""

from datetime import datetime
from functools import partial
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_task_sender import BackgroundTaskSender
from app.core.database import run_after_commit
from app.core.encryption import EncryptionKeys, encrypt_text_column_value
from app.core.letter_usage_limit import LetterUsageLimit
from app.core.security import AccountReadOnlyError
from app.features.billing import service as billing_service
from app.features.letters import service as letters_service
from app.features.letters.ownership_service import select_own_letter_id
from app.features.replies import repository
from app.features.replies.constants import (
    ANSWER_CHAT_MESSAGE_TASK_NAME,
    ChatKind,
    ChatMessageStatus,
    ChatSenderRole,
)
from app.features.replies.exceptions import (
    ChatMessageLimitReachedError,
    ChatMessageNotFoundError,
    InvalidReplyStateError,
    LetterUsageLimitReachedError,
)
from app.features.replies.models import LetterChatMessage
from app.features.transactions import service as transactions_service

_OPEN_ANSWER_STATUSES = (ChatMessageStatus.QUEUED, ChatMessageStatus.PROCESSING)
_OPEN_ANSWER_REASON = "The previous answer is not finished yet."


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
    newest_message = await _check_reply_can_change(
        database_session, user_id=user_id, letter_id=letter_id
    )
    if (
        newest_message is not None
        and newest_message.processing_status in _OPEN_ANSWER_STATUSES
    ):
        raise InvalidReplyStateError(_OPEN_ANSWER_REASON)

    # The questions of both chats count together (PRD R-12).
    subscription = await billing_service.get_current_subscription(
        database_session, user_id, now
    )
    if subscription is None:
        raise AccountReadOnlyError
    used_messages = await repository.count_user_messages(
        database_session, select_own_letter_id(letter_id, user_id)
    )
    if used_messages >= subscription.chat_message_limit_per_letter:
        raise ChatMessageLimitReachedError
    await _check_letter_can_cost_more(database_session, letter_id, letter_usage_limit)

    # The id must exist before the encryption, because the text is bound to it.
    question_id = uuid4()
    question = LetterChatMessage(
        id=question_id,
        letter_id=letter_id,
        sender_role=ChatSenderRole.USER,
        chat_kind=ChatKind.REPLY,
        message_text_encrypted=encrypt_text_column_value(
            question_text,
            LetterChatMessage.__tablename__,
            "message_text_encrypted",
            question_id,
            encryption_keys,
        ),
        processing_status=ChatMessageStatus.READY,
        preview_was_updated=False,
        source_references=[],
    )
    answer = LetterChatMessage(
        id=uuid4(),
        letter_id=letter_id,
        sender_role=ChatSenderRole.ASSISTANT,
        chat_kind=ChatKind.REPLY,
        processing_status=ChatMessageStatus.QUEUED,
        preview_was_updated=False,
        source_references=[],
    )
    if not await repository.save_messages_with_open_answer(
        database_session, [question, answer]
    ):
        raise InvalidReplyStateError(_OPEN_ANSWER_REASON)
    _send_task_after_commit(database_session, task_sender, answer.id)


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
    if not await repository.has_chat_message(
        database_session,
        select_own_letter_id(letter_id, user_id),
        ChatKind.REPLY,
        chat_message_id,
    ):
        raise ChatMessageNotFoundError
    answer = await _check_reply_can_change(
        database_session, user_id=user_id, letter_id=letter_id
    )
    # After an older failed answer the chat went on, so its place is taken. A
    # question is never failed, so the status alone is enough.
    if (
        answer is None
        or answer.id != chat_message_id
        or answer.processing_status != ChatMessageStatus.FAILED
    ):
        raise InvalidReplyStateError(
            "Only a failed answer at the end of the chat can be tried again."
        )
    await _check_letter_can_cost_more(database_session, letter_id, letter_usage_limit)

    # A new try by hand gets all its starts again. The usage limit of the letter
    # stops endless tries.
    answer.processing_status = ChatMessageStatus.QUEUED
    answer.error_code = None
    answer.work_start_count = 0
    if not await repository.save_messages_with_open_answer(database_session, [answer]):
        raise InvalidReplyStateError(_OPEN_ANSWER_REASON)
    _send_task_after_commit(database_session, task_sender, answer.id)


async def _check_reply_can_change(
    database_session: AsyncSession, *, user_id: UUID, letter_id: UUID
) -> LetterChatMessage | None:
    # The rules that a new question and a retry share. Gives back the newest
    # message of the reply chat, because both need it next.
    own_letter_id = select_own_letter_id(letter_id, user_id)
    if not await repository.has_ready_preview(database_session, own_letter_id):
        raise InvalidReplyStateError("The preview is not ready.")
    # The German letter is written from the preview, so it must not change now.
    if await repository.is_draft_being_generated(database_session, own_letter_id):
        raise InvalidReplyStateError("The German letter is being written.")
    return await repository.find_newest_chat_message(
        database_session, own_letter_id, ChatKind.REPLY
    )


async def _check_letter_can_cost_more(
    database_session: AsyncSession,
    letter_id: UUID,
    letter_usage_limit: LetterUsageLimit,
) -> None:
    # The last check. Without a transaction, nobody could count the answer.
    transaction_id = await transactions_service.get_transaction_id_of_letter(
        database_session, letter_id
    )
    if await transactions_service.is_usage_limit_reached(
        database_session, transaction_id, letter_usage_limit
    ):
        raise LetterUsageLimitReachedError


def _send_task_after_commit(
    database_session: AsyncSession, task_sender: BackgroundTaskSender, answer_id: UUID
) -> None:
    # Before the commit the worker would not find the row.
    run_after_commit(
        database_session,
        partial(task_sender.send_task, ANSWER_CHAT_MESSAGE_TASK_NAME, answer_id),
    )
