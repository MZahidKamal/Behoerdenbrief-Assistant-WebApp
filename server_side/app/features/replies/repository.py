"""Database access of the `replies` feature (ARCHITECTURE §7.1)."""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.replies.models import ReplyDocument


async def list_latest_versions(
    database_session: AsyncSession, letter_ids: Collection[UUID]
) -> dict[UUID, tuple[int, str]]:
    """Read the newest locked version of letters with one query.

    Args:
        database_session: The session to read with.
        letter_ids: The letters.

    Returns:
        The highest version number and the status of exactly this version, per
        letter id. A letter with no reply, or with only a draft, is missing.
    """
    # `DISTINCT ON` keeps the first row of each letter, so the one with the
    # highest number. A draft has no number.
    rows = await database_session.execute(
        select(
            ReplyDocument.letter_id,
            ReplyDocument.version_number,
            ReplyDocument.document_status,
        )
        .ext(distinct_on(ReplyDocument.letter_id))
        .where(
            ReplyDocument.letter_id.in_(letter_ids),
            ReplyDocument.version_number.is_not(None),
        )
        .order_by(ReplyDocument.letter_id, ReplyDocument.version_number.desc())
    )
    return {
        letter_id: (version_number, document_status)
        for letter_id, version_number, document_status in rows
        if version_number is not None
    }
