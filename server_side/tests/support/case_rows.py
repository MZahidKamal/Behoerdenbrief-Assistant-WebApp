"""Save a case with its link and its history, with really encrypted values.

All texts are invented (SECURITY §16a).
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Final
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import encrypt_text_column_value
from app.features.cases.models import (
    CaseContactVersion,
    CaseReferenceNumber,
    LetterCase,
    UserAuthorityCase,
)
from tests.factories.cases import (
    INVENTED_LETTER_DATE,
    build_case_contact_version,
    build_case_reference_number,
    build_letter_case,
    build_user_authority_case,
)
from tests.factories.letters import build_letter_header_version
from tests.support.database_rows import (
    add_and_flush,
    add_new_authority,
    add_new_letter,
)
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS

INVENTED_REFERENCE_VALUE: Final = "AZ-ÄÖ-77"
INVENTED_CONTACT: Final = {
    "department_encrypted": "Leistungsabteilung",
    "officer_name_encrypted": "Frau Möller",
    "phone_encrypted": "0221 000000",
    "email_encrypted": "amt@example.test",
    "address_encrypted": "Amtsweg 1\n50667 Köln",
}


@dataclass(frozen=True, kw_only=True)
class SavedCase:
    """The rows of one case that has one letter.

    Attributes:
        case: The case.
        link: The link to the letter.
        reference_number: The number in the history.
        contact_version: The contact in the history.
    """

    case: UserAuthorityCase
    link: LetterCase
    reference_number: CaseReferenceNumber
    contact_version: CaseContactVersion


def _encrypt(table_name: str, column_name: str, row_id: UUID, text: str) -> bytes:
    encrypted_text = encrypt_text_column_value(
        text, table_name, column_name, row_id, TEST_ENCRYPTION_KEYS
    )
    assert encrypted_text is not None
    return encrypted_text


async def add_case_of_letter(
    session: AsyncSession,
    *,
    user_id: UUID,
    authority_id: UUID,
    letter_id: UUID,
    header_version_id: UUID,
    source_letter_date: date | None = INVENTED_LETTER_DATE,
) -> SavedCase:
    """Save a case with a link to a letter, one number and one contact.

    Args:
        session: The session of the test.
        user_id: The owner of the letter.
        authority_id: The id of a saved authority.
        letter_id: The id of a saved letter.
        header_version_id: The id of a header version of this letter.
        source_letter_date: The letter date of this version.

    Returns:
        The saved rows.
    """
    case_id, number_id, contact_id = uuid4(), uuid4(), uuid4()
    case = build_user_authority_case(
        user_id,
        authority_id,
        id=case_id,
        case_reference_value_encrypted=_encrypt(
            UserAuthorityCase.__tablename__,
            "case_reference_value_encrypted",
            case_id,
            INVENTED_REFERENCE_VALUE,
        ),
    )
    link = build_letter_case(letter_id, case_id, user_id)
    reference_number = build_case_reference_number(
        case_id,
        letter_id,
        header_version_id,
        id=number_id,
        source_letter_date=source_letter_date,
        reference_value_encrypted=_encrypt(
            CaseReferenceNumber.__tablename__,
            "reference_value_encrypted",
            number_id,
            INVENTED_REFERENCE_VALUE,
        ),
    )
    contact_version = build_case_contact_version(
        case_id,
        letter_id,
        header_version_id,
        id=contact_id,
        source_letter_date=source_letter_date,
        **{
            column_name: _encrypt(
                CaseContactVersion.__tablename__, column_name, contact_id, text
            )
            for column_name, text in INVENTED_CONTACT.items()
        },
    )
    # One after the other: without a relationship between the models, a session
    # does not know which row must come first.
    for row in (case, link, reference_number, contact_version):
        await add_and_flush(session, row)
    return SavedCase(
        case=case,
        link=link,
        reference_number=reference_number,
        contact_version=contact_version,
    )


async def add_new_case(session: AsyncSession) -> SavedCase:
    """Save a case of a new user at a new authority, with a new letter.

    Args:
        session: The session of the test.

    Returns:
        The saved rows.
    """
    letter = await add_new_letter(session)
    authority = await add_new_authority(session)
    version = build_letter_header_version(
        letter.id, letter.user_id, confirmed_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    )
    await add_and_flush(session, version)
    return await add_case_of_letter(
        session,
        user_id=letter.user_id,
        authority_id=authority.id,
        letter_id=letter.id,
        header_version_id=version.id,
    )
