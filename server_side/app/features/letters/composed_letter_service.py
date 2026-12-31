"""Start a letter that the user writes from a case (PRD C-04, API_DESIGN §4.5).

Everything is one transaction. The lock order is the user, then the cases, then
the key, and the monthly limit last (MEMORY D-228). An upload takes the key
before the limit too, and it never takes the cases. So the two never wait for
each other in a circle.
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import Clock
from app.core.encryption import EncryptionKeys
from app.features.authorities import service as authorities_service
from app.features.authorities.exceptions import AuthorityNotFoundError
from app.features.cases import service as cases_service
from app.features.cases.service import CaseDetails
from app.features.letters import repository
from app.features.letters import service as letters_service
from app.features.letters.constants import (
    MAX_REFERENCE_NUMBERS,
    LetterHeaderVersionSource,
    LetterKind,
    ReferenceNumberKind,
)
from app.features.letters.current_header_service import encrypt_header
from app.features.letters.exceptions import (
    CaseAuthorityNotActiveError,
    LetterKeyInUseError,
)
from app.features.letters.models import LetterHeaderVersion
from app.features.letters.schemas import (
    LetterHeader,
    LetterHeaderReceiver,
    LetterHeaderReferenceNumber,
    LetterHeaderSender,
)
from app.features.letters.service import LetterDetails
from app.features.transactions import service as transactions_service
from app.features.users import service as users_service


async def create_composed_letter(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    case_id: UUID,
    request_key: UUID,
    encryption_keys: EncryptionKeys,
    clock: Clock,
) -> LetterDetails:
    """Create a letter from a case, with a confirmed header (PRD C-04).

    One key of a user makes only one letter. A repeated request gets the letter
    of the first one, also when the case is gone or the limit is used up.

    Args:
        database_session: The session of the current request.
        user_id: The user who writes the letter.
        case_id: The case that gives the authority, the contact and the numbers.
        request_key: The key of the request.
        encryption_keys: The keys for the case and the header.
        clock: Gives the time that decides the month of the limit.

    Returns:
        The new letter, or the one that this key made before.

    Raises:
        InvalidTokenError: The account is gone since the check of the token.
        AccountDeletedError: The account was deleted since then.
        LetterKeyInUseError: The key belongs to an upload.
        CaseNotFoundError: This user has no case with this id.
        CaseAuthorityNotActiveError: The authority is not supported any more.
        AccountReadOnlyError: The plan of the user has ended meanwhile.
        TransactionLimitReachedError: The monthly limit is used up.
        DecryptionFailedError: One value of the case cannot be read.
    """
    await users_service.keep_account_open(database_session, user_id)
    await cases_service.lock_cases_of_user(database_session, user_id)

    # Two requests with one key wait for each other at the lock of the cases. So
    # the second one finds the letter of the first one here.
    earlier_letter = await _find_letter_of_request(
        database_session, user_id=user_id, request_key=request_key
    )
    if earlier_letter is not None:
        return earlier_letter

    # Read only after the lock: nobody can change or delete the case now.
    case = await cases_service.get_case(
        database_session,
        user_id=user_id,
        case_id=case_id,
        encryption_keys=encryption_keys,
    )
    await _require_active_authority(database_session, case.authority.id)

    letter_id = await repository.add_composed_letter(
        database_session,
        user_id=user_id,
        upload_key=request_key,
        authority_id=case.authority.id,
    )
    if letter_id is None:
        # An upload does not lock the cases. It has just saved this key.
        raise LetterKeyInUseError
    # The time is read after the locks, because the wait can go past midnight.
    now = clock.now()
    _add_first_header_version(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        header=build_header_from_case(case),
        encryption_keys=encryption_keys,
        confirmed_at=now,
    )
    await cases_service.link_letter_to_case(
        database_session, user_id=user_id, letter_id=letter_id, case_id=case_id
    )
    await transactions_service.start_composed_letter_transaction(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        authority_id=case.authority.id,
        now=now,
    )
    return await letters_service.get_letter(
        database_session, user_id=user_id, letter_id=letter_id
    )


def build_header_from_case(case: CaseDetails) -> LetterHeader:
    """Build the header of a new letter from the current values of a case.

    A header has at most 10 numbers, but a case can have more current ones. The
    order of the case decides, so the number of the case is always there.

    Args:
        case: The case, with its numbers and contacts in the order of the API.

    Returns:
        The header, without a letter date, a deadline or a receiver.
    """
    contact = next((contact for contact in case.contacts if contact.is_current), None)
    current_numbers = [number for number in case.reference_numbers if number.is_current]
    return LetterHeader(
        sender=LetterHeaderSender(
            department=contact.department if contact else None,
            officer_name=contact.officer_name if contact else None,
            phone=contact.phone if contact else None,
            email=contact.email if contact else None,
            address=contact.address if contact else None,
        ),
        receiver=LetterHeaderReceiver(name=None, address=None),
        letter_date=None,
        deadlines=(),
        reference_numbers=tuple(
            LetterHeaderReferenceNumber(
                kind=ReferenceNumberKind(number.kind),
                label=number.label,
                value=number.value,
            )
            for number in current_numbers[:MAX_REFERENCE_NUMBERS]
        ),
    )


async def _find_letter_of_request(
    database_session: AsyncSession, *, user_id: UUID, request_key: UUID
) -> LetterDetails | None:
    letter_and_age = await repository.find_letter_with_upload_key(
        database_session, user_id, request_key
    )
    if letter_and_age is None:
        return None
    letter, _ = letter_and_age
    if letter.letter_kind != LetterKind.COMPOSED:
        raise LetterKeyInUseError
    return await letters_service.get_letter(
        database_session, user_id=user_id, letter_id=letter.id
    )


async def _require_active_authority(
    database_session: AsyncSession, authority_id: UUID
) -> None:
    try:
        await authorities_service.require_active_authority_by_id(
            database_session, authority_id
        )
    except AuthorityNotFoundError as error:
        # The user sees this case, so "not found" would be wrong.
        raise CaseAuthorityNotActiveError from error


def _add_first_header_version(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    header: LetterHeader,
    encryption_keys: EncryptionKeys,
    confirmed_at: datetime,
) -> None:
    version_id = uuid4()
    database_session.add(
        LetterHeaderVersion(
            id=version_id,
            letter_id=letter_id,
            user_id=user_id,
            version_number=1,
            version_source=LetterHeaderVersionSource.CASE,
            header_encrypted=encrypt_header(header, version_id, encryption_keys),
            confirmed_at=confirmed_at,
        )
    )
