"""Build the cases of a user from the confirmed header of a letter.

PRD C-01, C-02; DATA_MODEL §3.12, §5. The confirmation and the correction of a
header call it. The change of the authority of a letter will call it too
(TASKS T-281).
"""

from uuid import UUID, uuid4

from pydantic import SecretBytes
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import (
    EncryptionKeys,
    build_case_reference_lookup_hash,
    encrypt_text_column_value,
)
from app.features.cases import repository
from app.features.cases.constants import CaseReferenceKind
from app.features.cases.models import (
    CaseContactVersion,
    CaseReferenceNumber,
    LetterCase,
    UserAuthorityCase,
)
from app.features.letters.current_header_service import (
    ConfirmedLetterHeader,
    find_confirmed_header,
)
from app.features.letters.schemas import LetterHeaderReferenceNumber


async def rebuild_cases_of_letter(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    encryption_keys: EncryptionKeys,
    case_reference_hash_key: SecretBytes,
) -> None:
    """Replace everything that one letter gives to the cases of its user.

    Each number of the four kinds identifies one case at the authority of the
    letter. Every one of these cases gets all these numbers and the one contact
    of the letter. A case that stays keeps its id. A case that no uploaded
    letter supports any more is deleted.

    A composed letter never changes a case. A letter without a confirmed header
    gives nothing.

    Args:
        database_session: The session of the caller. It holds the lock of the
            letter, and its transaction also saves the change of the letter.
        user_id: The user who must own the letter.
        letter_id: The letter.
        encryption_keys: The keys for the header and the cases.
        case_reference_hash_key: The key that finds a case by its number.

    Raises:
        DecryptionFailedError: The header cannot be read.
    """
    confirmed_header = await find_confirmed_header(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        encryption_keys=encryption_keys,
    )
    if confirmed_header is None or not confirmed_header.is_uploaded:
        return

    await repository.lock_cases_of_user(database_session, user_id)
    case_ids = await _find_or_add_cases(
        database_session,
        user_id,
        confirmed_header,
        encryption_keys=encryption_keys,
        case_reference_hash_key=case_reference_hash_key,
    )
    await repository.delete_history_of_letter(
        database_session, letter_id, kept_case_ids=case_ids
    )
    await _add_links(database_session, user_id, letter_id, case_ids)
    for case_id in case_ids:
        _add_history(
            database_session, case_id, letter_id, confirmed_header, encryption_keys
        )
    await database_session.flush()
    await repository.delete_cases_without_uploaded_letter(database_session, user_id)


async def _find_or_add_cases(
    database_session: AsyncSession,
    user_id: UUID,
    confirmed_header: ConfirmedLetterHeader,
    *,
    encryption_keys: EncryptionKeys,
    case_reference_hash_key: SecretBytes,
) -> list[UUID]:
    authority_id = confirmed_header.authority_id
    # A ready uploaded letter always has an authority (DATA_MODEL §3.5).
    if authority_id is None:
        return []
    # The same number twice is one case. The first one gives the label.
    numbers_by_hash: dict[str, LetterHeaderReferenceNumber] = {}
    for reference_number in _list_case_numbers(confirmed_header):
        lookup_hash = build_case_reference_lookup_hash(
            reference_number.value,
            user_id=user_id,
            authority_id=authority_id,
            case_reference_hash_key=case_reference_hash_key.get_secret_value(),
        )
        numbers_by_hash.setdefault(lookup_hash, reference_number)

    case_ids = await repository.find_case_ids_by_hash(
        database_session,
        user_id=user_id,
        authority_id=authority_id,
        lookup_hashes=numbers_by_hash.keys(),
    )
    for lookup_hash, reference_number in numbers_by_hash.items():
        if lookup_hash in case_ids:
            continue
        case_id = uuid4()
        database_session.add(
            UserAuthorityCase(
                id=case_id,
                user_id=user_id,
                authority_id=authority_id,
                case_reference_kind=reference_number.kind,
                case_reference_label=reference_number.label,
                case_reference_value_encrypted=encrypt_text_column_value(
                    reference_number.value,
                    UserAuthorityCase.__tablename__,
                    "case_reference_value_encrypted",
                    case_id,
                    encryption_keys,
                ),
                case_reference_lookup_hash=lookup_hash,
            )
        )
        case_ids[lookup_hash] = case_id
    # The models have no relationship, so the cases must be saved before the
    # links that name them.
    await database_session.flush()
    return list(case_ids.values())


async def _add_links(
    database_session: AsyncSession, user_id: UUID, letter_id: UUID, case_ids: list[UUID]
) -> None:
    linked_case_ids = await repository.list_linked_case_ids(database_session, letter_id)
    database_session.add_all(
        LetterCase(letter_id=letter_id, case_id=case_id, user_id=user_id)
        for case_id in case_ids
        if case_id not in linked_case_ids
    )
    await database_session.flush()


def _add_history(
    database_session: AsyncSession,
    case_id: UUID,
    letter_id: UUID,
    confirmed_header: ConfirmedLetterHeader,
    encryption_keys: EncryptionKeys,
) -> None:
    letter_date = confirmed_header.header.letter_date
    for reference_number in _list_case_numbers(confirmed_header):
        number_id = uuid4()
        database_session.add(
            CaseReferenceNumber(
                id=number_id,
                case_id=case_id,
                source_letter_id=letter_id,
                source_header_version_id=confirmed_header.header_version_id,
                source_letter_date=letter_date,
                reference_kind=reference_number.kind,
                reference_label=reference_number.label,
                reference_value_encrypted=encrypt_text_column_value(
                    reference_number.value,
                    CaseReferenceNumber.__tablename__,
                    "reference_value_encrypted",
                    number_id,
                    encryption_keys,
                ),
            )
        )

    # Only the sender. The receiver is never copied (PRD C-01).
    sender = confirmed_header.header.sender
    contact_texts = {
        "department_encrypted": sender.department,
        "officer_name_encrypted": sender.officer_name,
        "phone_encrypted": sender.phone,
        "email_encrypted": sender.email,
        "address_encrypted": sender.address,
    }
    if not any(contact_texts.values()):
        return
    contact_id = uuid4()
    database_session.add(
        CaseContactVersion(
            id=contact_id,
            case_id=case_id,
            source_letter_id=letter_id,
            source_header_version_id=confirmed_header.header_version_id,
            source_letter_date=letter_date,
            **{
                column_name: encrypt_text_column_value(
                    text,
                    CaseContactVersion.__tablename__,
                    column_name,
                    contact_id,
                    encryption_keys,
                )
                for column_name, text in contact_texts.items()
            },
        )
    )


def _list_case_numbers(
    confirmed_header: ConfirmedLetterHeader,
) -> list[LetterHeaderReferenceNumber]:
    # A number of the kind `other` never makes a case.
    return [
        reference_number
        for reference_number in confirmed_header.header.reference_numbers
        if reference_number.kind in CaseReferenceKind
    ]
