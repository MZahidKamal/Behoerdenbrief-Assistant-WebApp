"""The page of one letter with its chat (API_DESIGN §4.5).

Every route that answers with a letter uses this module, so all of them show the
same. `letters/service.py` cannot do it: the chat belongs to `replies`, and some
modules there use `letters/service.py`.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import EncryptionKeys
from app.core.letter_usage_limit import LetterUsageLimit
from app.features.letters.constants import LetterKind, LetterProcessingStatus
from app.features.letters.letter_response_schemas import LetterResponse
from app.features.letters.service import LetterDetails
from app.features.replies.chat_state_service import build_chat, read_chat_rows
from app.features.replies.constants import ChatKind
from app.features.replies.schemas import ReplyChatResponse


async def build_letter_response(
    database_session: AsyncSession,
    letter: LetterDetails,
    *,
    user_id: UUID,
    now: datetime,
    letter_usage_limit: LetterUsageLimit,
    encryption_keys: EncryptionKeys,
) -> LetterResponse:
    """Add the letter chat to a letter that the service has read.

    Args:
        database_session: The session of the request. So it also sees a change
            that is not committed yet.
        letter: The letter of this user.
        user_id: The user who asks.
        now: The current time, for the limit of the plan.
        letter_usage_limit: How much AI work the letter may use.
        encryption_keys: The keys for the texts.

    Returns:
        The answer of the route.

    Raises:
        DecryptionFailedError: One stored text cannot be read.
    """
    explanation_chat: ReplyChatResponse | None = None
    # The same two rules that refuse a question. Without a chat, a waiting page
    # needs no extra query.
    if (
        letter.processing_status == LetterProcessingStatus.READY
        and letter.letter_kind == LetterKind.UPLOADED
    ):
        chat_rows = await read_chat_rows(
            database_session,
            chat_kind=ChatKind.EXPLANATION,
            user_id=user_id,
            letter_id=letter.id,
            is_letter_ready=True,
            now=now,
            letter_usage_limit=letter_usage_limit,
        )
        explanation_chat = build_chat(chat_rows, encryption_keys)
    return LetterResponse.model_validate(
        {**vars(letter), "explanation_chat": explanation_chat}, from_attributes=True
    )
