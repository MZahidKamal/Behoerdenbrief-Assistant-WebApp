"""The cases in a data export (PRD H-06, API_DESIGN §4.3).

Every value is named here one by one. So a new column never gets into an export
by accident, and no internal id is in it.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import EncryptionKeys
from app.features.cases import service
from app.features.cases.service import CaseContact, CaseDetails, CaseNumber


async def read_cases_for_export(
    database_session: AsyncSession, *, user_id: UUID, encryption_keys: EncryptionKeys
) -> list[dict[str, object]]:
    """Read all cases of a user with their numbers and contacts.

    Args:
        database_session: The session of the export.
        user_id: The owner of the export.
        encryption_keys: The keys for the numbers and contacts.

    Returns:
        The cases, the one with the newest letter first.

    Raises:
        DecryptionFailedError: One value cannot be read.
    """
    cases = await service.list_all_case_details(
        database_session, user_id=user_id, encryption_keys=encryption_keys
    )
    return [_build_case_values(case) for case in cases]


def _build_case_values(case: CaseDetails) -> dict[str, object]:
    return {
        "authority": case.authority.display_name,
        "case_reference": {
            "kind": case.case_reference.kind,
            "label": case.case_reference.label,
            "value": case.case_reference.value,
        },
        "reference_numbers": [
            _build_number_values(number) for number in case.reference_numbers
        ],
        "contacts": [_build_contact_values(contact) for contact in case.contacts],
    }


def _build_number_values(number: CaseNumber) -> dict[str, object]:
    return {
        "kind": number.kind,
        "label": number.label,
        "value": number.value,
        "source_letter_date": number.source_letter_date,
        "is_current": number.is_current,
    }


def _build_contact_values(contact: CaseContact) -> dict[str, object]:
    return {
        "department": contact.department,
        "officer_name": contact.officer_name,
        "phone": contact.phone,
        "email": contact.email,
        "address": contact.address,
        "source_letter_date": contact.source_letter_date,
        "is_current": contact.is_current,
    }
