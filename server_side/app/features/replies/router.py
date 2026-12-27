"""Routes of the `replies` feature (API_DESIGN §4.6).

The app includes this router with the prefix `/api/v1`.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import commit_and_run_after_commit_callbacks
from app.core.date_and_time import Clock
from app.core.dependencies import (
    CurrentUser,
    DatabaseSession,
    get_clock,
    get_database_session_factory,
    get_encryption_keys,
)
from app.core.encryption import EncryptionKeys
from app.core.exceptions import describe_problem_answer
from app.features.replies import reply_state_service
from app.features.replies.schemas import ReplyStateResponse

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

    Args:
        letter_id: The letter.
        current_user: The user who asks.
        database_session: The session of the request.
        session_factory: Opens the transaction that reads.
        clock: Gives the time for the limit of the plan.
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
        encryption_keys=encryption_keys,
    )
