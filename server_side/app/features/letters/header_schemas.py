"""Request and response schemas of the letter header (API_DESIGN §1.12, §4.5).

Every header that passes these checks can also be saved with its cases. So a
label fits the CHECK constraints of the case tables, and a number is never empty
for the lookup hash (SECURITY §5.6).

The limits are the ones of the header of the AI. So a user can always save the
header of the AI again.
"""

import unicodedata
from datetime import date, datetime
from typing import Annotated, Final
from uuid import UUID

from pydantic import AfterValidator, BeforeValidator, ConfigDict, Field
from pydantic_core import PydanticCustomError

from app.core.exceptions import FieldErrorCode
from app.core.hidden_values_model import HiddenValuesModel
from app.core.schema_validators import require_iso_date_text
from app.features.letters.answer_checks import has_visible_text, is_email_address
from app.features.letters.constants import (
    EARLIEST_LETTER_DATE,
    LATEST_LETTER_DATE,
    MAX_DEPARTMENT_CHARACTERS,
    MAX_HEADER_ADDRESS_CHARACTERS,
    MAX_HEADER_ADDRESS_LINES,
    MAX_HEADER_EMAIL_CHARACTERS,
    MAX_OFFICER_NAME_CHARACTERS,
    MAX_PHONE_CHARACTERS,
    MAX_RECEIVER_NAME_CHARACTERS,
    MAX_REFERENCE_NUMBER_LABEL_CHARACTERS,
    MAX_REFERENCE_NUMBER_VALUE_CHARACTERS,
    MAX_REFERENCE_NUMBERS,
    MIN_HEADER_EMAIL_CHARACTERS,
    LetterHeaderVersionSource,
    ReferenceNumberKind,
)
from app.features.letters.schemas import LetterHeader

# Control characters, halves of characters, line and paragraph separators. A
# joiner or a soft hyphen is allowed, because a printed text can have it.
_REFUSED_CATEGORIES: Final = frozenset({"Cc", "Cs", "Zl", "Zp"})


def _trim_line(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


def _tidy_address(value: object) -> object:
    # The same form as an address of the AI: trimmed lines, none of them empty.
    if not isinstance(value, str):
        return value
    lines = value.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.strip() for line in lines if line.strip())


def _require_visible_line(text: str) -> str:
    has_refused_sign = any(
        unicodedata.category(sign) in _REFUSED_CATEGORIES for sign in text
    )
    if has_refused_sign or not has_visible_text(text):
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The text must have only visible characters."
        )
    return text


def _require_letter_or_digit(text: str) -> str:
    # The number of the AI has the same rule. Without it, the lookup hash could
    # have nothing to work with.
    if not any(sign.isalnum() for sign in text):
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The number must have a letter or a digit."
        )
    return text


def _check_address(text: str) -> str:
    lines = text.split("\n")
    if len(lines) > MAX_HEADER_ADDRESS_LINES:
        raise PydanticCustomError(
            FieldErrorCode.TOO_LONG, "The address must have at most 6 lines."
        )
    for line in lines:
        _require_visible_line(line)
    return text


def _check_email_address(text: str) -> str:
    if not is_email_address(text):
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The text must be an email address."
        )
    return text


_Department = Annotated[
    str,
    BeforeValidator(_trim_line),
    Field(min_length=1, max_length=MAX_DEPARTMENT_CHARACTERS),
    AfterValidator(_require_visible_line),
]
_OfficerName = Annotated[
    str,
    BeforeValidator(_trim_line),
    Field(min_length=1, max_length=MAX_OFFICER_NAME_CHARACTERS),
    AfterValidator(_require_visible_line),
]
_Phone = Annotated[
    str,
    BeforeValidator(_trim_line),
    Field(min_length=1, max_length=MAX_PHONE_CHARACTERS),
    AfterValidator(_require_visible_line),
]
_Email = Annotated[
    str,
    BeforeValidator(_trim_line),
    Field(
        min_length=MIN_HEADER_EMAIL_CHARACTERS, max_length=MAX_HEADER_EMAIL_CHARACTERS
    ),
    AfterValidator(_check_email_address),
]
_Address = Annotated[
    str,
    BeforeValidator(_tidy_address),
    Field(min_length=1, max_length=MAX_HEADER_ADDRESS_CHARACTERS),
    AfterValidator(_check_address),
]
_ReceiverName = Annotated[
    str,
    BeforeValidator(_trim_line),
    Field(min_length=1, max_length=MAX_RECEIVER_NAME_CHARACTERS),
    AfterValidator(_require_visible_line),
]
_ReferenceNumberLabel = Annotated[
    str,
    BeforeValidator(_trim_line),
    Field(min_length=1, max_length=MAX_REFERENCE_NUMBER_LABEL_CHARACTERS),
    AfterValidator(_require_visible_line),
]
_ReferenceNumberValue = Annotated[
    str,
    BeforeValidator(_trim_line),
    Field(min_length=1, max_length=MAX_REFERENCE_NUMBER_VALUE_CHARACTERS),
    AfterValidator(_require_visible_line),
    AfterValidator(_require_letter_or_digit),
]
_LetterDate = Annotated[
    date,
    Field(ge=EARLIEST_LETTER_DATE, le=LATEST_LETTER_DATE),
    BeforeValidator(require_iso_date_text),
]


class _HeaderRequestModel(HiddenValuesModel):
    # A field that the API does not know is refused, also `deadlines`. Every
    # known field is required, so a forgotten one never deletes a value.
    model_config = ConfigDict(extra="forbid")


class LetterHeaderSenderRequest(_HeaderRequestModel):
    """The sender in a corrected header. `null` means "not known".

    Attributes:
        department: The part of the authority.
        officer_name: The person who works on the case.
        phone: The phone number.
        email: The email address.
        address: The postal address with at most 6 lines.
    """

    department: _Department | None
    officer_name: _OfficerName | None
    phone: _Phone | None
    email: _Email | None
    address: _Address | None


class LetterHeaderReceiverRequest(_HeaderRequestModel):
    """The receiver in a corrected header. `null` means "not known".

    Attributes:
        name: The name of the person.
        address: The postal address with at most 6 lines.
    """

    name: _ReceiverName | None
    address: _Address | None


class LetterHeaderReferenceNumberRequest(_HeaderRequestModel):
    """One reference number in a corrected header.

    Attributes:
        kind: The kind of the number.
        label: The label of the number.
        value: The number. It needs a letter or a digit.
    """

    kind: ReferenceNumberKind
    label: _ReferenceNumberLabel
    value: _ReferenceNumberValue


class LetterHeaderRequest(_HeaderRequestModel):
    """The whole corrected header, without the deadlines (PRD E-11).

    Attributes:
        sender: Who wrote the letter.
        receiver: Who got the letter.
        letter_date: The date on the letter, or `null` when it has none.
        reference_numbers: At most 10 numbers.
    """

    sender: LetterHeaderSenderRequest
    receiver: LetterHeaderReceiverRequest
    letter_date: _LetterDate | None
    reference_numbers: Annotated[
        tuple[LetterHeaderReferenceNumberRequest, ...],
        Field(max_length=MAX_REFERENCE_NUMBERS),
    ]


class LetterHeaderVersionCreateRequest(_HeaderRequestModel):
    """The request for a new header version.

    Attributes:
        header: The corrected header.
    """

    header: LetterHeaderRequest


class LetterHeaderVersionResponse(HiddenValuesModel):
    """One version of the header of a letter.

    Attributes:
        id: The id of the version.
        version_number: The number, from 1.
        version_source: Who made the version.
        confirmed_at: When the user confirmed it, or `None`.
        header: The header with its deadlines.
    """

    id: UUID
    version_number: int
    version_source: LetterHeaderVersionSource
    confirmed_at: datetime | None
    header: LetterHeader


class LetterHeaderResponse(HiddenValuesModel):
    """The header of a letter with all its versions.

    Attributes:
        current: The newest confirmed version, or version 1 while nothing is
            confirmed.
        items: All versions, the newest first.
    """

    current: LetterHeaderVersionResponse
    items: list[LetterHeaderVersionResponse]
