"""Factories for rows of the `cases` feature with invented data."""

from datetime import date
from uuid import UUID, uuid4

from app.features.cases.constants import CaseReferenceKind
from app.features.cases.models import (
    CaseContactVersion,
    CaseReferenceNumber,
    LetterCase,
    UserAuthorityCase,
)
from tests.factories.letters import INVENTED_ENCRYPTED_VALUE

INVENTED_LETTER_DATE = date(2026, 11, 28)


def build_user_authority_case(
    user_id: UUID, authority_id: UUID, **column_values: object
) -> UserAuthorityCase:
    """Build a new, unsaved `UserAuthorityCase` with invented data.

    Args:
        user_id: The id of a saved user, who owns the case.
        authority_id: The id of a saved authority.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The case. Each call has its own hash. Add it to a session to save it.
    """
    invented_column_values: dict[str, object] = {
        "user_id": user_id,
        "authority_id": authority_id,
        "case_reference_kind": CaseReferenceKind.AKTENZEICHEN,
        "case_reference_label": "Aktenzeichen",
        "case_reference_value_encrypted": INVENTED_ENCRYPTED_VALUE,
        "case_reference_lookup_hash": uuid4().hex + uuid4().hex,
    }
    return UserAuthorityCase(**(invented_column_values | column_values))


def build_letter_case(letter_id: UUID, case_id: UUID, user_id: UUID) -> LetterCase:
    """Build a new, unsaved link between a letter and a case.

    Args:
        letter_id: The id of a saved letter.
        case_id: The id of a saved case.
        user_id: The owner of both.

    Returns:
        The link. Add it to a session to save it.
    """
    return LetterCase(letter_id=letter_id, case_id=case_id, user_id=user_id)


def build_case_reference_number(
    case_id: UUID,
    source_letter_id: UUID,
    source_header_version_id: UUID,
    **column_values: object,
) -> CaseReferenceNumber:
    """Build a new, unsaved `CaseReferenceNumber` with invented data.

    Args:
        case_id: The id of a saved case.
        source_letter_id: The id of a letter that is linked to the case.
        source_header_version_id: The id of a header version of this letter.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The number. Add it to a session to save it.
    """
    invented_column_values: dict[str, object] = {
        "case_id": case_id,
        "source_letter_id": source_letter_id,
        "source_header_version_id": source_header_version_id,
        "source_letter_date": INVENTED_LETTER_DATE,
        "reference_kind": CaseReferenceKind.AKTENZEICHEN,
        "reference_label": "Aktenzeichen",
        "reference_value_encrypted": INVENTED_ENCRYPTED_VALUE,
    }
    return CaseReferenceNumber(**(invented_column_values | column_values))


def build_case_contact_version(
    case_id: UUID,
    source_letter_id: UUID,
    source_header_version_id: UUID,
    **column_values: object,
) -> CaseContactVersion:
    """Build a new, unsaved `CaseContactVersion` with all five invented values.

    Args:
        case_id: The id of a saved case.
        source_letter_id: The id of a letter that is linked to the case.
        source_header_version_id: The id of a header version of this letter.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The contact. Add it to a session to save it.
    """
    invented_column_values: dict[str, object] = {
        "case_id": case_id,
        "source_letter_id": source_letter_id,
        "source_header_version_id": source_header_version_id,
        "source_letter_date": INVENTED_LETTER_DATE,
        "department_encrypted": INVENTED_ENCRYPTED_VALUE,
        "officer_name_encrypted": INVENTED_ENCRYPTED_VALUE,
        "phone_encrypted": INVENTED_ENCRYPTED_VALUE,
        "email_encrypted": INVENTED_ENCRYPTED_VALUE,
        "address_encrypted": INVENTED_ENCRYPTED_VALUE,
    }
    return CaseContactVersion(**(invented_column_values | column_values))
