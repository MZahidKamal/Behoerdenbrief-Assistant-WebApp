"""Read, confirm and correct the header of a letter (PRD E-11, API_DESIGN §4.5).

A confirmed version changes the cases of the user in the same transaction (PRD
C-01, C-02). The lock order is the user, then the letter, then the cases (MEMORY
D-228).
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from pydantic import SecretBytes
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import Clock
from app.core.encryption import EncryptionKeys
from app.features.cases import case_rebuild_service
from app.features.letters import header_repository, repository
from app.features.letters import service as letters_service
from app.features.letters.constants import (
    MAX_HEADER_VERSIONS,
    LetterHeaderVersionSource,
    LetterProcessingStatus,
)
from app.features.letters.current_header_service import decrypt_header, encrypt_header
from app.features.letters.exceptions import (
    HeaderAlreadyConfirmedError,
    HeaderMissingError,
    HeaderVersionLimitReachedError,
    InvalidLetterStateError,
    LetterNotFoundError,
)
from app.features.letters.header_schemas import LetterHeaderRequest
from app.features.letters.models import LetterHeaderVersion
from app.features.letters.schemas import (
    LetterHeader,
    LetterHeaderReceiver,
    LetterHeaderReferenceNumber,
    LetterHeaderSender,
)
from app.features.users import service as users_service


@dataclass(frozen=True, kw_only=True)
class HeaderVersionDetails:
    """One header version as its owner sees it (API_DESIGN §4.5)."""

    id: UUID
    version_number: int
    version_source: str
    confirmed_at: datetime | None
    header: LetterHeader


async def list_header_versions(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    encryption_keys: EncryptionKeys,
) -> list[HeaderVersionDetails]:
    """Read all header versions of a letter, the newest first.

    The first one is the current one. Only version 1 can be unconfirmed, so the
    newest version is confirmed as soon as any version is.

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        letter_id: The letter.
        encryption_keys: The keys for the headers.

    Returns:
        At least one version.

    Raises:
        LetterNotFoundError: This user has no letter with this id.
        InvalidLetterStateError: The letter is not ready.
        HeaderMissingError: The letter has no version.
        DecryptionFailedError: One version cannot be read, so none is shown.
    """
    processing_status = await repository.find_processing_status_of_user(
        database_session, letter_id, user_id
    )
    if processing_status is None:
        raise LetterNotFoundError
    if processing_status != LetterProcessingStatus.READY:
        raise InvalidLetterStateError(processing_status)
    versions = await header_repository.list_header_versions_of_user(
        database_session, letter_id, user_id
    )
    if not versions:
        raise HeaderMissingError
    return [
        _build_version_details(version, decrypt_header(version, encryption_keys))
        for version in versions
    ]


async def confirm_header(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    encryption_keys: EncryptionKeys,
    case_reference_hash_key: SecretBytes,
    clock: Clock,
) -> HeaderVersionDetails:
    """Confirm the header that the AI found, once (PRD E-11).

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        letter_id: The letter.
        encryption_keys: The keys for the header and the cases.
        case_reference_hash_key: The key that finds a case by its number.
        clock: Gives the time of the confirmation.

    Returns:
        Version 1, now confirmed.

    Raises:
        InvalidTokenError: The account is gone since the check of the token.
        AccountDeletedError: The account was deleted since then.
        LetterNotFoundError: This user has no letter with this id.
        InvalidLetterStateError: The letter is not ready.
        HeaderMissingError: The letter has no version.
        HeaderAlreadyConfirmedError: A confirmed version exists.
        DecryptionFailedError: The header cannot be read.
    """
    version = await _lock_newest_version(database_session, user_id, letter_id)
    if version.confirmed_at is not None:
        raise HeaderAlreadyConfirmedError
    header = decrypt_header(version, encryption_keys)

    # The time is read after the locks, so a later confirmation is never older.
    version.confirmed_at = clock.now()
    await database_session.flush()
    await _follow_confirmed_header(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        header=header,
        encryption_keys=encryption_keys,
        case_reference_hash_key=case_reference_hash_key,
    )
    return _build_version_details(version, header)


async def create_header_version(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    header_request: LetterHeaderRequest,
    encryption_keys: EncryptionKeys,
    case_reference_hash_key: SecretBytes,
    clock: Clock,
) -> HeaderVersionDetails:
    """Save a corrected header as the next version, confirmed at once (PRD E-12).

    The deadlines are copied from the version before, because a deadline is
    corrected only in the letter itself (PRD E-07).

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        letter_id: The letter.
        header_request: The checked header of the user.
        encryption_keys: The keys for the header and the cases.
        case_reference_hash_key: The key that finds a case by its number.
        clock: Gives the time of the confirmation.

    Returns:
        The new version.

    Raises:
        InvalidTokenError: The account is gone since the check of the token.
        AccountDeletedError: The account was deleted since then.
        LetterNotFoundError: This user has no letter with this id.
        InvalidLetterStateError: The letter is not ready.
        HeaderMissingError: The letter has no version to start from.
        HeaderVersionLimitReachedError: The letter has 100 versions.
        DecryptionFailedError: The version before cannot be read.
    """
    newest_version = await _lock_newest_version(database_session, user_id, letter_id)
    # The numbers have no gaps, because no version is ever deleted alone.
    if newest_version.version_number >= MAX_HEADER_VERSIONS:
        raise HeaderVersionLimitReachedError
    header = _build_corrected_header(
        header_request, decrypt_header(newest_version, encryption_keys)
    )

    version_id = uuid4()
    version = LetterHeaderVersion(
        id=version_id,
        letter_id=letter_id,
        user_id=user_id,
        version_number=newest_version.version_number + 1,
        version_source=LetterHeaderVersionSource.USER,
        header_encrypted=encrypt_header(header, version_id, encryption_keys),
        confirmed_at=clock.now(),
    )
    database_session.add(version)
    await database_session.flush()
    await _follow_confirmed_header(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        header=header,
        encryption_keys=encryption_keys,
        case_reference_hash_key=case_reference_hash_key,
    )
    return _build_version_details(version, header)


async def _lock_newest_version(
    database_session: AsyncSession, user_id: UUID, letter_id: UUID
) -> LetterHeaderVersion:
    # The version is read after the lock of the letter. So two requests never
    # build the same number, and never confirm twice.
    await users_service.keep_account_open(database_session, user_id)
    await letters_service.lock_ready_letter(
        database_session, user_id=user_id, letter_id=letter_id
    )
    newest = await header_repository.find_newest_header_version(
        database_session, letter_id, user_id
    )
    if newest is None:
        raise HeaderMissingError
    return newest.version


async def _follow_confirmed_header(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    header: LetterHeader,
    encryption_keys: EncryptionKeys,
    case_reference_hash_key: SecretBytes,
) -> None:
    # Everything that depends on the current header, in the same transaction.
    await header_repository.set_letter_date_of_upload(
        database_session,
        letter_id=letter_id,
        user_id=user_id,
        letter_date=header.letter_date,
    )
    await case_rebuild_service.rebuild_cases_of_letter(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        encryption_keys=encryption_keys,
        case_reference_hash_key=case_reference_hash_key,
    )


def _build_corrected_header(
    header_request: LetterHeaderRequest, previous_header: LetterHeader
) -> LetterHeader:
    return LetterHeader(
        sender=LetterHeaderSender(**header_request.sender.model_dump()),
        receiver=LetterHeaderReceiver(**header_request.receiver.model_dump()),
        letter_date=header_request.letter_date,
        deadlines=previous_header.deadlines,
        reference_numbers=tuple(
            LetterHeaderReferenceNumber(**reference_number.model_dump())
            for reference_number in header_request.reference_numbers
        ),
    )


def _build_version_details(
    version: LetterHeaderVersion, header: LetterHeader
) -> HeaderVersionDetails:
    return HeaderVersionDetails(
        id=version.id,
        version_number=version.version_number,
        version_source=version.version_source,
        confirmed_at=version.confirmed_at,
        header=header,
    )
