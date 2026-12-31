"""Response schemas of the `cases` feature (API_DESIGN §4.4).

No response has a user id, a hash or the id of a history row: they are internal.
"""

from datetime import date
from uuid import UUID

from pydantic import BaseModel

from app.core.hidden_values_model import HiddenValuesModel
from app.features.cases.constants import CaseReferenceKind


class CaseAuthorityResponse(BaseModel):
    """The authority of a case.

    Attributes:
        id: The authority id.
        display_name: The name of the authority.
    """

    id: UUID
    display_name: str


class CaseReferenceResponse(HiddenValuesModel):
    """The number that identifies a case.

    Attributes:
        kind: The kind of the number.
        label: The label of the number.
        value: The number.
    """

    kind: CaseReferenceKind
    label: str
    value: str


class CaseSummaryResponse(HiddenValuesModel):
    """One case in the list.

    Attributes:
        id: The case id.
        authority: The authority of the case.
        case_reference: The number that identifies the case.
        newest_letter_date: The newest date of its letters, or `None` when no
            letter has a date.
    """

    id: UUID
    authority: CaseAuthorityResponse
    case_reference: CaseReferenceResponse
    newest_letter_date: date | None


class CaseListResponse(HiddenValuesModel):
    """All cases of the user.

    Attributes:
        items: The cases by authority, then the newest letter first.
    """

    items: list[CaseSummaryResponse]


class CaseNumberResponse(HiddenValuesModel):
    """One number in the history of a case.

    Attributes:
        kind: The kind of the number.
        label: The label of the number.
        value: The number.
        source_letter_id: The letter that printed it.
        source_letter_date: The date of this letter, or `None`.
        is_current: Whether the newest letter with a number of this kind has
            this number. Several numbers of one kind can be current.
    """

    kind: CaseReferenceKind
    label: str
    value: str
    source_letter_id: UUID
    source_letter_date: date | None
    is_current: bool


class CaseContactResponse(HiddenValuesModel):
    """One contact in the history of a case.

    Attributes:
        department: The part of the authority, or `None`.
        officer_name: The person who works on the case, or `None`.
        phone: The phone number, or `None`.
        email: The email address, or `None`.
        address: The postal address with its line breaks, or `None`.
        source_letter_id: The letter that printed it.
        source_letter_date: The date of this letter, or `None`.
        is_current: Whether this is the newest contact of the case.
    """

    department: str | None
    officer_name: str | None
    phone: str | None
    email: str | None
    address: str | None
    source_letter_id: UUID
    source_letter_date: date | None
    is_current: bool


class CaseResponse(HiddenValuesModel):
    """One case with its whole history.

    Attributes:
        id: The case id.
        authority: The authority of the case.
        case_reference: The number that identifies the case.
        reference_numbers: All numbers, the newest letter first.
        contacts: All contacts, the newest letter first.
    """

    id: UUID
    authority: CaseAuthorityResponse
    case_reference: CaseReferenceResponse
    reference_numbers: list[CaseNumberResponse]
    contacts: list[CaseContactResponse]
