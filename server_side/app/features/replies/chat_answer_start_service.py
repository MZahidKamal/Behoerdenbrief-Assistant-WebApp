"""The rules with which both chats of a letter start an answer (API_DESIGN §4.6).

Each chat has its own service. It locks the letter first, checks its own rules,
and then calls this module. So everything here is read after a possible wait:
two requests for one letter never start two answers in one chat, and both chats
never go over the limit of the plan together.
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


async def save_question_with_open_answer(
    database_session: AsyncSession,
    *,
    chat_kind: ChatKind,
    user_id: UUID,
    letter_id: UUID,
    question_text: str,
    now: datetime,
    letter_usage_limit: LetterUsageLimit,
    encryption_keys: EncryptionKeys,
    task_sender: BackgroundTaskSender,
) -> None:
    """Check the shared rules, save a question and start the work on its answer.

    A refused question is neither saved nor counted.

    Args:
        database_session: The session that has locked the letter. The caller
            commits.
        chat_kind: The chat of the question.
        user_id: The user who asks.
        letter_id: The letter of this user.
        question_text: The cleaned and checked question.
        now: The current time, for the plan.
        letter_usage_limit: How much AI work the letter may use.
        encryption_keys: The keys for the text.
        task_sender: Sends the task after the commit.

    Raises:
        InvalidReplyStateError: An answer of the same chat is open.
        AccountReadOnlyError: The user has no plan any more.
        ChatMessageLimitReachedError: Both chats together have all questions
            that the plan allows.
        LetterUsageLimitReachedError: The AI work of the letter has reached its
            limit.
        RuntimeError: The letter has no transaction.
    """
    own_letter_id = select_own_letter_id(letter_id, user_id)
    newest_message = await repository.find_newest_chat_message(
        database_session, own_letter_id, chat_kind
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
        database_session, own_letter_id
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
        chat_kind=chat_kind,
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
        chat_kind=chat_kind,
        processing_status=ChatMessageStatus.QUEUED,
        preview_was_updated=False,
        source_references=[],
    )
    if not await repository.save_messages_with_open_answer(
        database_session, [question, answer]
    ):
        raise InvalidReplyStateError(_OPEN_ANSWER_REASON)
    _send_task_after_commit(database_session, task_sender, answer.id)


async def check_message_is_in_chat(
    database_session: AsyncSession,
    *,
    chat_kind: ChatKind,
    user_id: UUID,
    letter_id: UUID,
    chat_message_id: UUID,
) -> None:
    """Refuse the id of a message that this chat of the letter does not have.

    Args:
        database_session: The session that has locked the letter.
        chat_kind: The chat that the route is for.
        user_id: The user who asks.
        letter_id: The letter of this user.
        chat_message_id: The id from the path.

    Raises:
        ChatMessageNotFoundError: There is no such message in this chat.
    """
    if not await repository.has_chat_message(
        database_session,
        select_own_letter_id(letter_id, user_id),
        chat_kind,
        chat_message_id,
    ):
        raise ChatMessageNotFoundError


async def queue_failed_answer_again(
    database_session: AsyncSession,
    *,
    chat_kind: ChatKind,
    user_id: UUID,
    letter_id: UUID,
    chat_message_id: UUID,
    letter_usage_limit: LetterUsageLimit,
    task_sender: BackgroundTaskSender,
) -> None:
    """Let the last failed answer of a chat wait for the work again.

    Args:
        database_session: The session that has locked the letter. The caller
            commits.
        chat_kind: The chat of the answer.
        user_id: The user who asks.
        letter_id: The letter of this user.
        chat_message_id: A message of this chat.
        letter_usage_limit: How much AI work the letter may use.
        task_sender: Sends the task after the commit.

    Raises:
        InvalidReplyStateError: This is not a failed answer at the end of the
            chat.
        LetterUsageLimitReachedError: The AI work of the letter has reached its
            limit.
        RuntimeError: The letter has no transaction.
    """
    answer = await repository.find_newest_chat_message(
        database_session, select_own_letter_id(letter_id, user_id), chat_kind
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
