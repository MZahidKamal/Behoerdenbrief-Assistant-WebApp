"""Start the work on the Bengali preview of a reply (API_DESIGN §4.6).

A module of its own, like `chat_question_service.py`: it asks the `letters`
feature, and `letters/service.py` calls `replies/service.py`.

There are two ways to a preview. The endpoint starts it for the user, and
`process_letter` will start it for a letter that needs a reply. Both use
`start_reply_preview`.
"""

from functools import partial
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_task_sender import BackgroundTaskSender
from app.core.database import run_after_commit
from app.core.letter_usage_limit import LetterUsageLimit
from app.features.letters import service as letters_service
from app.features.replies import repository
from app.features.replies.constants import (
    CREATE_REPLY_PREVIEW_TASK_NAME,
    GenerationStatus,
)
from app.features.replies.exceptions import (
    InvalidReplyStateError,
    LetterUsageLimitReachedError,
)
from app.features.replies.models import ReplyPreview
from app.features.transactions import service as transactions_service
from app.features.transactions.constants import TokenUsageOperationType


async def request_reply_preview(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    letter_usage_limit: LetterUsageLimit,
    task_sender: BackgroundTaskSender,
) -> None:
    """Start the first preview of a letter, or a failed one again.

    There is no check for an open chat answer or a German letter that is being
    written. Both need a finished preview, and a finished preview never becomes
    a failed one. Another authority deletes all three together (PRD E-09).

    Args:
        database_session: The session of the request. The caller commits.
        user_id: The user who asks.
        letter_id: The letter.
        letter_usage_limit: How much AI work the preview of a letter may use
            before a new try is refused.
        task_sender: Sends the task after the commit.

    Raises:
        LetterNotFoundError: This user has no letter with this id.
        InvalidLetterStateError: The letter is not ready.
        InvalidReplyStateError: The letter has no text, or its preview is not
            failed.
        LetterUsageLimitReachedError: The calls of the preview alone have
            reached the limit. The first preview is never refused.
        RuntimeError: The letter has no transaction.
    """
    # The lock comes first. Everything below is read after a possible wait.
    await letters_service.lock_ready_letter(
        database_session, user_id=user_id, letter_id=letter_id
    )
    if not await letters_service.has_letter_text(
        database_session, user_id=user_id, letter_id=letter_id
    ):
        raise InvalidReplyStateError("A letter without a text has no preview.")

    # Without a transaction, nobody could count the work.
    transaction_id = await transactions_service.get_transaction_id_of_letter(
        database_session, letter_id
    )
    preview = await repository.lock_preview_of_letter(database_session, letter_id)
    # Each new try can cost several model calls. Only the calls of the preview
    # count here, so the chats and the work on the letter never close it.
    if (
        preview is not None
        and preview.generation_status == GenerationStatus.FAILED
        and await transactions_service.is_usage_limit_reached(
            database_session,
            transaction_id,
            letter_usage_limit,
            operation_type=TokenUsageOperationType.REPLY_PREVIEW,
        )
    ):
        raise LetterUsageLimitReachedError
    await start_reply_preview(
        database_session, letter_id=letter_id, task_sender=task_sender
    )


async def start_reply_preview(
    database_session: AsyncSession,
    *,
    letter_id: UUID,
    task_sender: BackgroundTaskSender,
) -> None:
    """Save a waiting preview in the transaction of the caller and send its task.

    The caller has locked the letter, has checked the owner, and makes sure that
    the letter is ready with a text and an explanation when the transaction is
    committed.

    The task is sent after the commit, and only `commit_and_run_after_commit_callbacks`
    does that. A transaction of `open_own_transaction` or `save_in_own_transaction`
    would save the row and never send the task. Then only the job for stuck work
    would find it, many minutes later.

    Args:
        database_session: The session of the caller. The caller commits.
        letter_id: The letter.
        task_sender: Sends the task after the commit.

    Raises:
        InvalidReplyStateError: The letter has a preview that is not failed.
    """
    preview = await repository.lock_preview_of_letter(database_session, letter_id)
    if preview is None:
        preview = ReplyPreview(
            id=uuid4(), letter_id=letter_id, generation_status=GenerationStatus.QUEUED
        )
        database_session.add(preview)
    elif preview.generation_status == GenerationStatus.FAILED:
        # A new try by hand gets all its starts again.
        preview.generation_status = GenerationStatus.QUEUED
        preview.error_code = None
        preview.work_start_count = 0
    else:
        raise InvalidReplyStateError("The preview is already there or being written.")
    await database_session.flush()

    # Before the commit the worker would not find the row.
    run_after_commit(
        database_session,
        partial(task_sender.send_task, CREATE_REPLY_PREVIEW_TASK_NAME, preview.id),
    )
