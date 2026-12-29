"""Routes of the `replies` feature (API_DESIGN §4.6).

The app includes this router with the prefix `/api/v1`.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.background_task_sender import BackgroundTaskSender
from app.core.database import commit_and_run_after_commit_callbacks
from app.core.date_and_time import Clock
from app.core.dependencies import (
    ChatRateLimit,
    CurrentUser,
    DatabaseSession,
    PlanUser,
    get_background_task_sender,
    get_clock,
    get_database_session_factory,
    get_encryption_keys,
    get_letter_usage_limit,
)
from app.core.encryption import EncryptionKeys
from app.core.exceptions import describe_problem_answer
from app.core.letter_usage_limit import LetterUsageLimit
from app.features.replies import (
    chat_question_service,
    reply_preview_start_service,
    reply_state_service,
)
from app.features.replies.schemas import (
    ReplyChatMessageCreateRequest,
    ReplyStateResponse,
)

router = APIRouter(tags=["replies"])


@router.get(
    "/letters/{letter_id}/reply",
    operation_id="get_reply_state",
    responses={404: describe_problem_answer("The user has no letter with this id.")},
)
async def get_reply_state(
    letter_id: UUID,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    session_factory: Annotated[
        async_sessionmaker[AsyncSession], Depends(get_database_session_factory)
    ],
    clock: Annotated[Clock, Depends(get_clock)],
    letter_usage_limit: Annotated[LetterUsageLimit, Depends(get_letter_usage_limit)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
) -> ReplyStateResponse:
    """Show the preview, the chat, the draft and the versions (API_DESIGN §4.6).

    Access: User, also with a read-only account. The frontend asks again while
    anything is `queued` or `processing`. All parts of one answer are from the
    same moment. For a letter that is not ready, the answer is empty. A letter
    of another user, a deleted letter and an unknown id give the same
    `404 not_found`.

    `user_messages_used` counts the questions of both chats of the letter.
    `user_message_limit` is `null` for a read-only account.
    `is_usage_limit_reached` is `true` when the letter has used all the AI work
    that it may use. Then a question and a retry are refused.

    Args:
        letter_id: The letter.
        current_user: The user who asks.
        database_session: The session of the request.
        session_factory: Opens the transaction that reads.
        clock: Gives the time for the limit of the plan.
        letter_usage_limit: How much AI work one letter may use.
        encryption_keys: The keys for the texts.

    Returns:
        The state of the reply.
    """
    # The login check has used this session. After the commit its connection is
    # free, so a page that asks often never needs two at the same time.
    await commit_and_run_after_commit_callbacks(database_session)
    return await reply_state_service.get_reply_state(
        session_factory,
        user_id=current_user.user.id,
        letter_id=letter_id,
        now=clock.now(),
        letter_usage_limit=letter_usage_limit,
        encryption_keys=encryption_keys,
    )


@router.post(
    "/letters/{letter_id}/reply/preview",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="create_reply_preview",
    dependencies=[ChatRateLimit],
    responses={
        403: describe_problem_answer(
            "The new tries of this preview have used all the AI work that they may "
            "use (`letter_usage_limit_reached`), or the account is read-only."
        ),
        404: describe_problem_answer("The user has no letter with this id."),
        409: describe_problem_answer(
            "The letter is not ready or has no text, or its preview is already "
            "there or being written."
        ),
    },
)
async def create_reply_preview(
    letter_id: UUID,
    plan_user: PlanUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    letter_usage_limit: Annotated[LetterUsageLimit, Depends(get_letter_usage_limit)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
    task_sender: Annotated[BackgroundTaskSender, Depends(get_background_task_sender)],
) -> ReplyStateResponse:
    """Start the Bengali preview, or try a failed one again (API_DESIGN §4.6).

    Access: Plan user, with the chat rate limit. The preview is `queued`; the
    background work writes it. Ask for the reply state until it is `ready` or
    `failed`. A letter that the user has composed has no preview.

    The first preview is always possible, also when the letter has used all its
    AI work. Only a new try of a `failed` preview is refused, when the calls for
    this preview alone have reached the limit of a letter.

    Args:
        letter_id: The letter.
        plan_user: The user who asks, with a current plan.
        database_session: The session of the request.
        clock: Gives the time for the limit of the plan.
        letter_usage_limit: How much AI work one letter may use.
        encryption_keys: The keys for the texts.
        task_sender: Starts the background work after the commit.

    Returns:
        The state of the reply with the waiting preview.
    """
    user_id = plan_user.user.id
    await reply_preview_start_service.request_reply_preview(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        letter_usage_limit=letter_usage_limit,
        task_sender=task_sender,
    )
    return await reply_state_service.get_reply_state_after_change(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        now=clock.now(),
        letter_usage_limit=letter_usage_limit,
        encryption_keys=encryption_keys,
    )


@router.post(
    "/letters/{letter_id}/reply/chat-messages",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="send_reply_chat_message",
    dependencies=[ChatRateLimit],
    responses={
        403: describe_problem_answer(
            "The letter has all questions of the plan "
            "(`chat_message_limit_reached`), it has used all its AI work "
            "(`letter_usage_limit_reached`), or the account is read-only."
        ),
        404: describe_problem_answer("The user has no letter with this id."),
        409: describe_problem_answer(
            "The letter or its preview is not ready, the previous answer is not "
            "finished, or the German letter is being written."
        ),
    },
)
async def send_reply_chat_message(
    letter_id: UUID,
    request_body: ReplyChatMessageCreateRequest,
    plan_user: PlanUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    letter_usage_limit: Annotated[LetterUsageLimit, Depends(get_letter_usage_limit)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
    task_sender: Annotated[BackgroundTaskSender, Depends(get_background_task_sender)],
) -> ReplyStateResponse:
    """Send a question to the reply chat (API_DESIGN §4.6).

    Access: Plan user, with the chat rate limit. The question is saved with an
    empty answer that is `queued`; the background work writes it. Ask for the
    reply state until the answer is `ready` or `failed`.

    Hidden characters and the spaces around the text are removed first. Then the
    text must have 1 to 1,000 characters. The questions of both chats of a
    letter count together. A refused question is not saved and not counted.

    Args:
        letter_id: The letter.
        request_body: The question.
        plan_user: The user who asks, with a current plan.
        database_session: The session of the request.
        clock: Gives the time for the limit of the plan.
        letter_usage_limit: How much AI work one letter may use.
        encryption_keys: The keys for the texts.
        task_sender: Starts the background work after the commit.

    Returns:
        The state of the reply with the new question and its waiting answer.
    """
    user_id = plan_user.user.id
    now = clock.now()
    await chat_question_service.send_reply_chat_question(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        question_text=request_body.message_text,
        now=now,
        letter_usage_limit=letter_usage_limit,
        encryption_keys=encryption_keys,
        task_sender=task_sender,
    )
    return await reply_state_service.get_reply_state_after_change(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        now=now,
        letter_usage_limit=letter_usage_limit,
        encryption_keys=encryption_keys,
    )


@router.post(
    "/letters/{letter_id}/reply/chat-messages/{chat_message_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="retry_reply_chat_message",
    dependencies=[ChatRateLimit],
    responses={
        403: describe_problem_answer(
            "The letter has used all its AI work (`letter_usage_limit_reached`), or "
            "the account is read-only."
        ),
        404: describe_problem_answer(
            "The user has no such message in the reply chat of this letter."
        ),
        409: describe_problem_answer(
            "This is not a failed answer at the end of the chat, the letter or its "
            "preview is not ready, or the German letter is being written."
        ),
    },
)
async def retry_reply_chat_message(
    letter_id: UUID,
    chat_message_id: UUID,
    plan_user: PlanUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    letter_usage_limit: Annotated[LetterUsageLimit, Depends(get_letter_usage_limit)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
    task_sender: Annotated[BackgroundTaskSender, Depends(get_background_task_sender)],
) -> ReplyStateResponse:
    """Try a failed answer of the reply chat again (API_DESIGN §4.6).

    Access: Plan user, with the chat rate limit. Only the last message of the
    chat can be tried again, and only when it is a `failed` answer. A retry is
    no new question: it is not counted, and it is possible at the limit of the
    plan. It is refused when the letter has used all its AI work.

    Args:
        letter_id: The letter.
        chat_message_id: The failed answer.
        plan_user: The user who asks, with a current plan.
        database_session: The session of the request.
        clock: Gives the time for the limit of the plan.
        letter_usage_limit: How much AI work one letter may use.
        encryption_keys: The keys for the texts.
        task_sender: Starts the background work after the commit.

    Returns:
        The state of the reply; the answer is `queued` again.
    """
    user_id = plan_user.user.id
    await chat_question_service.retry_reply_chat_answer(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        chat_message_id=chat_message_id,
        letter_usage_limit=letter_usage_limit,
        task_sender=task_sender,
    )
    return await reply_state_service.get_reply_state_after_change(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        now=clock.now(),
        letter_usage_limit=letter_usage_limit,
        encryption_keys=encryption_keys,
    )
