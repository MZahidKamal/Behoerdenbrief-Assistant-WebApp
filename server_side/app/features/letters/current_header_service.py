"""Read and write the encrypted header of a version (DATA_MODEL §3.5).

This module must never import another feature: the `cases` feature reads the
current header with it, and `letters/service.py` calls `cases`. An import from
there would be a circle.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import (
    EncryptionKeys,
    decrypt_json_column_value,
    encrypt_text_column_value,
)
from app.features.letters import header_repository
from app.features.letters.constants import LetterKind
from app.features.letters.models import LetterHeaderVersion
from app.features.letters.schemas import LetterHeader

_HEADER_COLUMN_NAME = "header_encrypted"


@dataclass(frozen=True, kw_only=True)
class ConfirmedLetterHeader:
    """The current confirmed header of a letter, for the cases.

    Attributes:
        header_version_id: The version of the header.
        is_uploaded: Whether the letter came with an upload. A composed letter
            never changes a case.
        authority_id: The authority in use, or `None`.
        header: The decrypted header. It never shows its values.
    """

    header_version_id: UUID
    is_uploaded: bool
    authority_id: UUID | None
    header: LetterHeader


async def find_confirmed_header(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    encryption_keys: EncryptionKeys,
) -> ConfirmedLetterHeader | None:
    """Read the current header of a letter, but only when it is confirmed.

    Args:
        database_session: The session of the caller.
        user_id: The user who must own the letter.
        letter_id: The letter.
        encryption_keys: The keys for the header.

    Returns:
        The header, or `None` when the letter has no confirmed version or
        belongs to another user.

    Raises:
        DecryptionFailedError: The header cannot be read.
    """
    newest = await header_repository.find_newest_header_version(
        database_session, letter_id, user_id
    )
    if newest is None or newest.version.confirmed_at is None:
        return None
    return ConfirmedLetterHeader(
        header_version_id=newest.version.id,
        is_uploaded=newest.letter_kind == LetterKind.UPLOADED,
        authority_id=newest.authority_id,
        header=decrypt_header(newest.version, encryption_keys),
    )


def decrypt_header(
    version: LetterHeaderVersion, encryption_keys: EncryptionKeys
) -> LetterHeader:
    """Decrypt the header of one version.

    Args:
        version: The stored version.
        encryption_keys: The keys for the header.

    Returns:
        The header.

    Raises:
        DecryptionFailedError: The header cannot be read.
    """
    return LetterHeader.model_validate(
        decrypt_json_column_value(
            version.header_encrypted,
            LetterHeaderVersion.__tablename__,
            _HEADER_COLUMN_NAME,
            version.id,
            encryption_keys,
        )
    )


def encrypt_header(
    header: LetterHeader, version_id: UUID, encryption_keys: EncryptionKeys
) -> bytes:
    """Encrypt a header for a new version.

    Args:
        header: The header.
        version_id: The id of the new version. The encryption is bound to it.
        encryption_keys: The keys for the header.

    Returns:
        The value of the column.
    """
    # The same form as `encrypt_json_column_value` writes: JSON without spaces.
    return encrypt_text_column_value(
        header.model_dump_json(),
        LetterHeaderVersion.__tablename__,
        _HEADER_COLUMN_NAME,
        version_id,
        encryption_keys,
    )
