"""Database queries for the header versions of a letter (DATA_MODEL §3.5, §5).

This module must never import another feature: the `cases` feature reads the
header with it, and `letters/service.py` calls `cases`.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import Subquery, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.letters.constants import LetterKind
from app.features.letters.models import Letter, LetterHeaderVersion


@dataclass(frozen=True, kw_only=True)
class HeaderVersionWithLetterFacts:
    """The newest header version with the facts of its letter.

    Attributes:
        version: The version, still encrypted.
        letter_kind: How the letter came into the app.
        authority_id: The authority in use, or `None`.
    """

    version: LetterHeaderVersion
    letter_kind: str
    authority_id: UUID | None


async def list_header_versions_of_user(
    database_session: AsyncSession, letter_id: UUID, user_id: UUID
) -> Sequence[LetterHeaderVersion]:
    """Load all header versions of one letter of this user.

    Args:
        database_session: The session of the caller.
        letter_id: The letter.
        user_id: The user who must own the letter.

    Returns:
        The versions, the newest first. Empty for a letter of another user.
    """
    result = await database_session.scalars(
        select(LetterHeaderVersion)
        .where(
            LetterHeaderVersion.letter_id == letter_id,
            LetterHeaderVersion.user_id == user_id,
        )
        .order_by(LetterHeaderVersion.version_number.desc())
    )
    return result.all()


async def find_newest_header_version(
    database_session: AsyncSession, letter_id: UUID, user_id: UUID
) -> HeaderVersionWithLetterFacts | None:
    """Load the newest header version of one letter of this user.

    Only version 1 can be unconfirmed (DATA_MODEL §3.5). So the newest version
    is always the current one, and it is confirmed when any version is.

    Args:
        database_session: The session of the caller.
        letter_id: The letter.
        user_id: The user who must own the letter.

    Returns:
        The version with the facts of its letter, or `None` when the letter has
        no version or belongs to another user.
    """
    result = await database_session.execute(
        select(LetterHeaderVersion, Letter.letter_kind, Letter.authority_id)
        .join(Letter, Letter.id == LetterHeaderVersion.letter_id)
        .where(Letter.id == letter_id, Letter.user_id == user_id)
        .order_by(LetterHeaderVersion.version_number.desc())
        .limit(1)
    )
    row = result.one_or_none()
    if row is None:
        return None
    return HeaderVersionWithLetterFacts(
        version=row[0], letter_kind=row[1], authority_id=row[2]
    )


async def has_confirmed_header(database_session: AsyncSession, letter_id: UUID) -> bool:
    """Tell whether a letter has a confirmed header version.

    Args:
        database_session: The session of the caller.
        letter_id: The letter. The caller has checked its owner.

    Returns:
        False also for a letter without any version.
    """
    found_id = await database_session.scalar(
        select(LetterHeaderVersion.id)
        .where(
            LetterHeaderVersion.letter_id == letter_id,
            LetterHeaderVersion.confirmed_at.is_not(None),
        )
        .limit(1)
    )
    return found_id is not None


async def set_letter_date_of_upload(
    database_session: AsyncSession,
    *,
    letter_id: UUID,
    user_id: UUID,
    letter_date: date | None,
) -> None:
    """Write the date of the current header into an uploaded letter.

    A composed letter has no letter date, so it never changes.

    Args:
        database_session: The session that holds the lock of the letter.
        letter_id: The letter.
        user_id: The user who must own the letter.
        letter_date: The date, or `None` when the header has none.
    """
    await database_session.execute(
        update(Letter)
        .where(
            Letter.id == letter_id,
            Letter.user_id == user_id,
            Letter.letter_kind == LetterKind.UPLOADED,
        )
        .values(letter_date=letter_date)
        .execution_options(synchronize_session=False)
    )


def select_confirmation_times_of_user(user_id: UUID) -> Subquery:
    """Build the part of a query that gives the confirmation time of versions.

    Args:
        user_id: The owner of the versions.

    Returns:
        A subquery with the columns `header_version_id` and `confirmed_at`, to
        sort the history of a case.
    """
    return (
        select(
            LetterHeaderVersion.id.label("header_version_id"),
            LetterHeaderVersion.confirmed_at,
        )
        .where(LetterHeaderVersion.user_id == user_id)
        .subquery()
    )


def select_uploaded_letters_of_user(user_id: UUID) -> Subquery:
    """Build the part of a query that gives the uploaded letters of a user.

    Args:
        user_id: The owner of the letters.

    Returns:
        A subquery with the column `letter_id`.
    """
    return (
        select(Letter.id.label("letter_id"))
        .where(Letter.user_id == user_id, Letter.letter_kind == LetterKind.UPLOADED)
        .subquery()
    )
