"""Business rules of the `replies` feature that other features use.

The service of the `letters` feature imports this module. So this module must
never import `letters.service`: that would be a circle. A function that needs
both goes into a module of its own, like `billing/overview_service.py`.
"""

from collections.abc import Collection
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.letters.ownership_service import select_letters_of_users
from app.features.replies import repository
from app.features.replies.constants import DocumentStatus


@dataclass(frozen=True, kw_only=True)
class LatestReplyVersion:
    """The newest locked version of the reply to one letter.

    Attributes:
        version_number: The highest version number of the letter.
        is_sent: Whether the user has sent exactly this version. An older
            version that was sent does not count.
    """

    version_number: int
    is_sent: bool


async def get_latest_versions(
    database_session: AsyncSession, letter_ids: Collection[UUID]
) -> dict[UUID, LatestReplyVersion]:
    """Return the newest locked version of letters, with one query for all.

    The caller has checked before that the letters belong to the user.

    Args:
        database_session: The session of the current request.
        letter_ids: The letters.

    Returns:
        The newest version per letter id. A letter with no reply, or with only
        a draft, is missing.
    """
    latest_versions = await repository.list_latest_versions(
        database_session, letter_ids
    )
    return {
        letter_id: LatestReplyVersion(
            version_number=version_number,
            is_sent=document_status == DocumentStatus.SENT,
        )
        for letter_id, (version_number, document_status) in latest_versions.items()
    }


async def get_locked_version_counts(
    database_session: AsyncSession, user_ids: Collection[UUID]
) -> dict[UUID, int]:
    """Count the locked reply versions of several users, with one query for all.

    A download or an email locks a version (PRD AD-08). The versions go with
    their letter, so the number has only versions of letters that still exist.

    Args:
        database_session: The session of the current request.
        user_ids: The accounts.

    Returns:
        The number by user id. A user without a locked version is missing.
    """
    return await repository.count_locked_versions_by_user(
        database_session, select_letters_of_users(user_ids)
    )


async def list_pdf_paths_of_letters(
    database_session: AsyncSession, letter_ids: Collection[UUID]
) -> list[str]:
    """Read where all reply PDFs of letters are, before the letters are deleted.

    Args:
        database_session: The session that also deletes the letters.
        letter_ids: The letters. The caller has checked their owner.

    Returns:
        The paths in the bucket `replies`. Never log or show them.
    """
    return await repository.list_pdf_paths(database_session, letter_ids)
