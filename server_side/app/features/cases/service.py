"""The rules of the cases of a user (PRD C-01, C-02; DATA_MODEL §5)."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import (
    EncryptionKeys,
    decrypt_text_column_value,
    normalise_case_reference_value,
)
from app.features.authorities import service as authorities_service
from app.features.authorities.service import AuthoritySummary
from app.features.cases import repository
from app.features.cases.constants import CaseReferenceKind
from app.features.cases.exceptions import CaseNotFoundError
from app.features.cases.models import (
    CaseContactVersion,
    CaseReferenceNumber,
    UserAuthorityCase,
)

_KIND_POSITIONS = {kind: position for position, kind in enumerate(CaseReferenceKind)}


@dataclass(frozen=True, kw_only=True)
class CaseReference:
    """The number that identifies a case."""

    kind: str
    label: str
    value: str = field(repr=False)


@dataclass(frozen=True, kw_only=True)
class CaseSummary:
    """One case in the list of its owner (API_DESIGN §4.4)."""

    id: UUID
    authority: AuthoritySummary
    case_reference: CaseReference
    newest_letter_date: date | None


@dataclass(frozen=True, kw_only=True)
class CaseNumber:
    """One number in the history of a case."""

    kind: str
    label: str
    value: str = field(repr=False)
    source_letter_id: UUID
    source_letter_date: date | None
    is_current: bool


@dataclass(frozen=True, kw_only=True)
class CaseContact:
    """One contact in the history of a case."""

    department: str | None = field(repr=False)
    officer_name: str | None = field(repr=False)
    phone: str | None = field(repr=False)
    email: str | None = field(repr=False)
    address: str | None = field(repr=False)
    source_letter_id: UUID
    source_letter_date: date | None
    is_current: bool


@dataclass(frozen=True, kw_only=True)
class CaseDetails:
    """One case with its whole history (API_DESIGN §4.4)."""

    id: UUID
    authority: AuthoritySummary
    case_reference: CaseReference
    reference_numbers: tuple[CaseNumber, ...]
    contacts: tuple[CaseContact, ...]


async def list_cases(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    authority_id: UUID | None,
    encryption_keys: EncryptionKeys,
) -> list[CaseSummary]:
    """List the cases of a user (PRD C-03, API_DESIGN §4.4).

    The number of queries is the same for one case and for a thousand.

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        authority_id: Only cases at this authority. `None` lists all.
        encryption_keys: The keys for the numbers.

    Returns:
        The cases by the name of the authority without case, then the newest
        letter date first. Cases without any letter date come last.

    Raises:
        DecryptionFailedError: One number cannot be read, so nothing is shown.
    """
    found_cases = await repository.list_cases_of_user(
        database_session, user_id, authority_id
    )
    authorities = await authorities_service.get_authority_summaries(
        database_session, {found_case.case.authority_id for found_case in found_cases}
    )
    summaries = [
        CaseSummary(
            id=found_case.case.id,
            authority=authorities[found_case.case.authority_id],
            case_reference=_decrypt_case_reference(found_case.case, encryption_keys),
            newest_letter_date=found_case.newest_letter_date,
        )
        for found_case in found_cases
    ]
    # `sorted` keeps the order of the query inside each authority.
    return sorted(
        summaries,
        key=lambda summary: (
            summary.authority.display_name.casefold(),
            summary.authority.id,
        ),
    )


async def get_case(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    case_id: UUID,
    encryption_keys: EncryptionKeys,
) -> CaseDetails:
    """Read one case with its numbers and contacts (PRD C-02, API_DESIGN §4.4).

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        case_id: The case.
        encryption_keys: The keys for the numbers and contacts.

    Returns:
        The case with its history, the newest letter first.

    Raises:
        CaseNotFoundError: This user has no case with this id. The answer does
            not say whether another user has one (API_DESIGN §2.3).
        DecryptionFailedError: One value cannot be read, so nothing is shown.
    """
    case = await repository.find_case_of_user(database_session, case_id, user_id)
    if case is None:
        raise CaseNotFoundError
    [case_details] = await _build_case_details(
        database_session,
        user_id,
        [case],
        case_id=case_id,
        encryption_keys=encryption_keys,
    )
    return case_details


async def list_all_case_details(
    database_session: AsyncSession, *, user_id: UUID, encryption_keys: EncryptionKeys
) -> list[CaseDetails]:
    """Read all cases of a user with their history, for the data export.

    The number of queries is the same for one case and for a thousand.

    Args:
        database_session: The session of the export.
        user_id: The owner of the cases.
        encryption_keys: The keys for the numbers and contacts.

    Returns:
        The cases, the one with the newest letter first.

    Raises:
        DecryptionFailedError: One value cannot be read.
    """
    found_cases = await repository.list_cases_of_user(database_session, user_id, None)
    return await _build_case_details(
        database_session,
        user_id,
        [found_case.case for found_case in found_cases],
        case_id=None,
        encryption_keys=encryption_keys,
    )


async def _build_case_details(
    database_session: AsyncSession,
    user_id: UUID,
    cases: Sequence[UserAuthorityCase],
    *,
    case_id: UUID | None,
    encryption_keys: EncryptionKeys,
) -> list[CaseDetails]:
    authorities = await authorities_service.get_authority_summaries(
        database_session, {case.authority_id for case in cases}
    )
    numbers_by_case: defaultdict[UUID, list[CaseReferenceNumber]] = defaultdict(list)
    for number_row in await repository.list_reference_numbers_of_user(
        database_session, user_id, case_id
    ):
        numbers_by_case[number_row.case_id].append(number_row)
    contacts_by_case: defaultdict[UUID, list[CaseContactVersion]] = defaultdict(list)
    for contact_row in await repository.list_contact_versions_of_user(
        database_session, user_id, case_id
    ):
        contacts_by_case[contact_row.case_id].append(contact_row)
    all_details: list[CaseDetails] = []
    for case in cases:
        case_reference = _decrypt_case_reference(case, encryption_keys)
        all_details.append(
            CaseDetails(
                id=case.id,
                authority=authorities[case.authority_id],
                case_reference=case_reference,
                reference_numbers=_build_case_numbers(
                    case_reference, numbers_by_case[case.id], encryption_keys
                ),
                contacts=_build_case_contacts(
                    contacts_by_case[case.id], encryption_keys
                ),
            )
        )
    return all_details


def _build_case_numbers(
    case_reference: CaseReference,
    number_rows: Sequence[CaseReferenceNumber],
    encryption_keys: EncryptionKeys,
) -> tuple[CaseNumber, ...]:
    # The rows come sorted, the newest letter first. So the first letter with a
    # kind is the newest one, and all its numbers of this kind are current.
    newest_letter_ids: dict[str, UUID] = {}
    letter_positions: dict[UUID, int] = {}
    for number_row in number_rows:
        newest_letter_ids.setdefault(
            number_row.reference_kind, number_row.source_letter_id
        )
        letter_positions.setdefault(number_row.source_letter_id, len(letter_positions))

    numbers = [
        CaseNumber(
            kind=number_row.reference_kind,
            label=number_row.reference_label,
            value=decrypt_text_column_value(
                number_row.reference_value_encrypted,
                CaseReferenceNumber.__tablename__,
                "reference_value_encrypted",
                number_row.id,
                encryption_keys,
            ),
            source_letter_id=number_row.source_letter_id,
            source_letter_date=number_row.source_letter_date,
            is_current=(
                newest_letter_ids[number_row.reference_kind]
                == number_row.source_letter_id
            ),
        )
        for number_row in number_rows
    ]

    # Inside one letter the number of the case comes first. The rest has a fixed
    # order that does not depend on the row ids, because a new header version
    # gives new rows.
    value_of_case = normalise_case_reference_value(case_reference.value)
    return tuple(
        sorted(
            numbers,
            key=lambda number: (
                letter_positions[number.source_letter_id],
                normalise_case_reference_value(number.value) != value_of_case,
                _KIND_POSITIONS[CaseReferenceKind(number.kind)],
                number.value,
                number.label,
            ),
        )
    )


def _build_case_contacts(
    contact_rows: Sequence[CaseContactVersion], encryption_keys: EncryptionKeys
) -> tuple[CaseContact, ...]:
    def decrypt(contact_row: CaseContactVersion, column_name: str) -> str | None:
        encrypted_value: bytes | None = getattr(contact_row, column_name)
        return decrypt_text_column_value(
            encrypted_value,
            CaseContactVersion.__tablename__,
            column_name,
            contact_row.id,
            encryption_keys,
        )

    # The rows come sorted, so the first one is the current contact.
    return tuple(
        CaseContact(
            department=decrypt(contact_row, "department_encrypted"),
            officer_name=decrypt(contact_row, "officer_name_encrypted"),
            phone=decrypt(contact_row, "phone_encrypted"),
            email=decrypt(contact_row, "email_encrypted"),
            address=decrypt(contact_row, "address_encrypted"),
            source_letter_id=contact_row.source_letter_id,
            source_letter_date=contact_row.source_letter_date,
            is_current=position == 0,
        )
        for position, contact_row in enumerate(contact_rows)
    )


def _decrypt_case_reference(
    case: UserAuthorityCase, encryption_keys: EncryptionKeys
) -> CaseReference:
    return CaseReference(
        kind=case.case_reference_kind,
        label=case.case_reference_label,
        value=decrypt_text_column_value(
            case.case_reference_value_encrypted,
            UserAuthorityCase.__tablename__,
            "case_reference_value_encrypted",
            case.id,
            encryption_keys,
        ),
    )


async def lock_cases_of_user(database_session: AsyncSession, user_id: UUID) -> None:
    """Let all changes of the cases of one user run one after the other.

    The lock order is the user, then the letters, then this lock, and the monthly
    limit last (MEMORY D-228).

    Args:
        database_session: The session that also changes the cases.
        user_id: The owner of the cases.
    """
    await repository.lock_cases_of_user(database_session, user_id)


async def link_letter_to_case(
    database_session: AsyncSession, *, user_id: UUID, letter_id: UUID, case_id: UUID
) -> None:
    """Link a letter that the user writes from a case to this case (PRD C-04).

    The link gives nothing to the case: no number, no contact, and it never keeps
    the case alive (PRD H-04).

    Args:
        database_session: The session that holds the lock of the cases. It has
            read the case after this lock, so the case cannot go away.
        user_id: The owner of the letter and of the case.
        letter_id: The new letter.
        case_id: The case.
    """
    await repository.add_letter_link(
        database_session, letter_id=letter_id, case_id=case_id, user_id=user_id
    )


async def delete_cases_without_uploaded_letter(
    database_session: AsyncSession, user_id: UUID
) -> None:
    """Delete the cases that no uploaded letter supports any more (PRD H-04).

    Args:
        database_session: The session that holds the lock of the cases and has
            already deleted the letters.
        user_id: The owner of the cases.
    """
    await repository.delete_cases_without_uploaded_letter(database_session, user_id)


async def delete_all_cases_of_user(
    database_session: AsyncSession, user_id: UUID
) -> None:
    """Delete every case of a user, when the account is deleted.

    The row of the user stays after a deletion, so no cascade does this. The
    lock order is the user, then the letters, then the cases (MEMORY D-228,
    D-382). So the caller deletes the letters first.

    Args:
        database_session: The session that holds the lock of the account.
        user_id: The account id.
    """
    await repository.delete_all_cases_of_user(database_session, user_id)
