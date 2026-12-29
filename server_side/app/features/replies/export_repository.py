"""Database query for the data export of the replies (T-340)."""

from uuid import UUID

from sqlalchemy import ScalarSelect, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.replies.models import ReplyDocument


async def list_complete_reply_documents(
    database_session: AsyncSession, own_letter_id: ScalarSelect[UUID]
) -> list[ReplyDocument]:
    """Load the versions and the draft with their texts and their PDF paths.

    Only the export needs both. `repository.list_reply_documents` is for the
    page of the letter and does not load them.

    Args:
        database_session: The session to read with.
        own_letter_id: The letter with its owner, from `select_own_letter_id`.

    Returns:
        The versions by their number, then the draft.
    """
    documents = await database_session.scalars(
        select(ReplyDocument)
        .where(ReplyDocument.letter_id == own_letter_id)
        # The draft has no number, and Postgres sorts it last.
        .order_by(ReplyDocument.version_number)
    )
    return list(documents)
