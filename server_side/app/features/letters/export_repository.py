"""Database queries for the data export of the letters (T-340).

Every query names the user. So a letter of another user is never even loaded
(API_DESIGN §2.3).
"""

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.letters.models import (
    Letter,
    LetterExplanation,
    LetterHeaderVersion,
    LetterTranslation,
)


async def list_letter_ids_with_time(
    database_session: AsyncSession, user_id: UUID
) -> list[tuple[UUID, datetime]]:
    """List all letters of a user in every status, the oldest first.

    Args:
        database_session: The session to read with.
        user_id: The account.

    Returns:
        The id and the upload time of each letter.
    """
    rows = await database_session.execute(
        select(Letter.id, Letter.created_at)
        .where(Letter.user_id == user_id)
        # The id decides between equal times, so a second run has this order too.
        .order_by(Letter.created_at, Letter.id)
    )
    return [(letter_id, created_at) for letter_id, created_at in rows]


async def find_explanation(
    database_session: AsyncSession, letter_id: UUID, user_id: UUID
) -> LetterExplanation | None:
    """Load the explanation of one letter of this user.

    Args:
        database_session: The session to read with.
        letter_id: The letter.
        user_id: The user who must own it.

    Returns:
        The explanation, or `None` when there is none.
    """
    return await database_session.scalar(
        select(LetterExplanation)
        .join(Letter, Letter.id == LetterExplanation.letter_id)
        .where(Letter.id == letter_id, Letter.user_id == user_id)
    )


async def list_header_versions(
    database_session: AsyncSession, letter_id: UUID, user_id: UUID
) -> list[LetterHeaderVersion]:
    """Load all header versions of one letter of this user, the first one first.

    Args:
        database_session: The session to read with.
        letter_id: The letter.
        user_id: The user who must own it.

    Returns:
        The versions. Empty when there is none.
    """
    versions = await database_session.scalars(
        select(LetterHeaderVersion)
        .where(
            LetterHeaderVersion.letter_id == letter_id,
            LetterHeaderVersion.user_id == user_id,
        )
        .order_by(LetterHeaderVersion.version_number)
    )
    return list(versions)


async def find_translation(
    database_session: AsyncSession, letter_id: UUID, user_id: UUID
) -> LetterTranslation | None:
    """Load the translation of one letter of this user.

    Args:
        database_session: The session to read with.
        letter_id: The letter.
        user_id: The user who must own it.

    Returns:
        The translation, or `None` when there is none.
    """
    return await database_session.scalar(
        select(LetterTranslation)
        .join(Letter, Letter.id == LetterTranslation.letter_id)
        .where(Letter.id == letter_id, Letter.user_id == user_id)
    )


async def lock_letters(
    database_session: AsyncSession, user_id: UUID, letter_ids: Collection[UUID]
) -> set[UUID]:
    """Keep letters of a user until the caller's transaction ends.

    `FOR KEY SHARE` stops only a deletion. The background work and the user can
    still change the letters.

    Args:
        database_session: The session that also saves the finished export.
        user_id: The user who must own the letters.
        letter_ids: The letters.

    Returns:
        The letters that still exist.
    """
    # The order by id: two transactions never wait for each other in a circle.
    locked_ids = await database_session.scalars(
        select(Letter.id)
        .where(Letter.user_id == user_id, Letter.id.in_(letter_ids))
        .order_by(Letter.id)
        .with_for_update(read=True, key_share=True)
    )
    return set(locked_ids)
