"""Request and response models of the `users` feature (API_DESIGN §1.12, §4.2, §4.3).

The models check the form of each field. Rules that need the clock, the
database or an outside service run in the router and in the service.
"""

import re
import unicodedata
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    SecretStr,
    StrictBool,
    StringConstraints,
    field_validator,
)
from pydantic_core import PydanticCustomError

from app.core.exceptions import FieldErrorCode
from app.features.users.constants import MINIMUM_AGE_IN_YEARS, AccountStatus, UserRole
from app.features.users.identity_normalisation import (
    APOSTROPHE_CHARACTERS,
    HYPHEN_CHARACTERS,
    PERIOD_CHARACTER,
)

# Field limits (API_DESIGN §1.12).
NAME_MAX_CHARACTERS = 50
ADDRESS_LINE_MAX_CHARACTERS = 100
CITY_MAX_CHARACTERS = 50
REFERENCE_LABEL_MAX_CHARACTERS = 50
REFERENCE_NUMBER_MAX_CHARACTERS = 50
EMAIL_MAX_CHARACTERS = 254
PASSWORD_MIN_CHARACTERS = 12
# bcrypt in Supabase Auth uses only the first 72 bytes (MEMORY D-189).
PASSWORD_MAX_BYTES = 72

# Besides Latin letters, a name may hold only these characters. They are the
# ones the normalisation turns into a space or removes (MEMORY D-123, D-189).
NAME_PUNCTUATION_CHARACTERS = frozenset(
    " " + HYPHEN_CHARACTERS + APOSTROPHE_CHARACTERS + PERIOD_CHARACTER
)

# Only the ISO form `YYYY-MM-DD` (API_DESIGN §4.2).
ISO_DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")

# Exactly 6 ASCII digits (API_DESIGN §4.2). `[0-9]`, not `\d`: in Python,
# `\d` also matches other digits, for example Bengali digits.
VERIFICATION_CODE_PATTERN = re.compile(r"[0-9]{6}")


def _is_latin_letter(character: str) -> bool:
    # Unicode names Latin letters "LATIN ...", for example "é" is
    # "LATIN SMALL LETTER E WITH ACUTE". Bengali and Cyrillic letters are not.
    return character.isalpha() and unicodedata.name(character, "").startswith("LATIN ")


def check_name_characters(name: str) -> str:
    """Allow only Latin letters, spaces, hyphens, apostrophes and periods.

    Names on German letters are written in Latin letters. A name in another
    script could give a wrong identity hash (MEMORY D-123, D-189).

    Args:
        name: The trimmed name.

    Returns:
        The name in Unicode NFC form.

    Raises:
        PydanticCustomError: `invalid_format`: another character, or no
            Latin letter at all (for example "-" or ".").
    """
    # NFC first, so a letter plus a separate accent counts as one letter.
    composed_name = unicodedata.normalize("NFC", name)
    has_latin_letter = False
    for character in composed_name:
        if _is_latin_letter(character):
            has_latin_letter = True
        elif character not in NAME_PUNCTUATION_CHARACTERS:
            raise PydanticCustomError(
                FieldErrorCode.INVALID_FORMAT,
                "The name has a character that is not allowed.",
            )

    # A name without a letter would be empty after normalisation (MEMORY D-186).
    if not has_latin_letter:
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The name has no Latin letter."
        )
    return composed_name


def check_email_format(email: str) -> str:
    """Check the form of an email address, without any DNS lookup.

    Args:
        email: The trimmed email address.

    Returns:
        The address in the normal form of `email-validator`. The service
        writes it in lowercase (MEMORY D-186).

    Raises:
        PydanticCustomError: `invalid_format`: the address is not valid.
    """
    try:
        validated_email = validate_email(
            email, check_deliverability=False, allow_smtputf8=False
        )
    except EmailNotValidError as error:
        # The message never repeats the address (RULES §7).
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The email address is not valid."
        ) from error
    return validated_email.normalized


def check_password_length(password: SecretStr) -> SecretStr:
    """Check the shortest and the longest allowed password.

    Args:
        password: The password, hidden in a `SecretStr`.

    Returns:
        The same password.

    Raises:
        PydanticCustomError: `password_too_short` under 12 characters;
            `too_long` over 72 bytes in UTF-8.
    """
    password_text = password.get_secret_value()
    if len(password_text) < PASSWORD_MIN_CHARACTERS:
        raise PydanticCustomError(
            FieldErrorCode.PASSWORD_TOO_SHORT,
            "The password must have at least 12 characters.",
        )

    # Bytes, not characters: "ä" is one character but two bytes.
    if len(password_text.encode("utf-8")) > PASSWORD_MAX_BYTES:
        raise PydanticCustomError(
            FieldErrorCode.TOO_LONG, "The password must have at most 72 bytes."
        )
    return password


def require_consent(consent: bool) -> bool:
    """Allow only an accepted consent (API_DESIGN §4.2, SECURITY §16.2).

    Args:
        consent: The value from the request.

    Returns:
        Always `True`.

    Raises:
        PydanticCustomError: `consent_required`: the value is `false`.
    """
    if not consent:
        raise PydanticCustomError(
            FieldErrorCode.CONSENT_REQUIRED, "This consent is required."
        )
    return consent


def require_iso_date_text(value: object) -> str:
    """Allow only a text in the form `YYYY-MM-DD` before Pydantic reads the date.

    Pydantic would also accept a number of seconds or a date with a time.

    Args:
        value: The raw value from the request.

    Returns:
        The same text, for Pydantic's own date check.

    Raises:
        PydanticCustomError: `invalid_format`: not a text in this form.
    """
    if not isinstance(value, str) or not ISO_DATE_PATTERN.fullmatch(value):
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The date must have the form YYYY-MM-DD."
        )
    return value


def check_verification_code_format(code: str) -> str:
    """Allow only exactly 6 ASCII digits, so a wrong form needs no outside call.

    Args:
        code: The code from the request.

    Returns:
        The same code.

    Raises:
        PydanticCustomError: `invalid_format`: not exactly 6 ASCII digits.
    """
    if not VERIFICATION_CODE_PATTERN.fullmatch(code):
        # The message never repeats the code (RULES §7).
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The code must have exactly 6 digits."
        )
    return code


def get_latest_allowed_date_of_birth(today: date) -> date:
    """Return the latest date of birth of a person who is 18 today.

    Args:
        today: Today's date in Berlin, from the app clock.

    Returns:
        The same day 18 years ago. On 29 February it is 28 February,
        because a person born on 29 February turns 18 on 1 March in a year
        without that day (MEMORY D-189).
    """
    year_of_birth = today.year - MINIMUM_AGE_IN_YEARS
    if today.month == 2 and today.day == 29:
        # 18 years before a leap year is never a leap year.
        return date(year_of_birth, 2, 28)
    return today.replace(year=year_of_birth)


def refuse_null_value(value: object) -> object:
    """Refuse a sent `null`; Pydantic never checks a missing field's default.

    Args:
        value: The raw value from the request.

    Returns:
        The same value, for the field's own checks.

    Raises:
        PydanticCustomError: `invalid_format`: the value is `null`.
    """
    if value is None:
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The value must not be null."
        )
    return value


PersonName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=NAME_MAX_CHARACTERS
    ),
    AfterValidator(check_name_characters),
]
EmailAddress = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=EMAIL_MAX_CHARACTERS),
    AfterValidator(check_email_format),
]
Password = Annotated[SecretStr, AfterValidator(check_password_length)]
Consent = Annotated[StrictBool, AfterValidator(require_consent)]
DateOfBirth = Annotated[date, BeforeValidator(require_iso_date_text)]
VerificationCode = Annotated[str, AfterValidator(check_verification_code_format)]
AddressLine = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=ADDRESS_LINE_MAX_CHARACTERS
    ),
]
# `[0-9]`, not `\d`: `\d` also matches digits of other scripts.
PostalCode = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9]{5}$")
]
City = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=CITY_MAX_CHARACTERS
    ),
]
ReferenceLabel = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=REFERENCE_LABEL_MAX_CHARACTERS
    ),
]
ReferenceNumber = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=REFERENCE_NUMBER_MAX_CHARACTERS
    ),
]


class RegistrationRequest(BaseModel):
    """The body of `POST /api/v1/registrations` (API_DESIGN §4.2).

    The age check needs "today" from the app clock, so the router does it
    (MEMORY D-189). An unknown field is refused.

    Attributes:
        email: The email address; at most 254 characters.
        password: The password; 12 characters to 72 bytes. Never shown in a
            log or an error.
        first_name: The first name in Latin letters; 1 to 50 characters.
        last_name: The last name in Latin letters; 1 to 50 characters.
        date_of_birth: The date of birth as `YYYY-MM-DD`.
        disclaimer_accepted: Must be `true`.
        privacy_terms_accepted: Must be `true`; includes the consent for
            health and social data (SECURITY §16.2).
    """

    model_config = ConfigDict(extra="forbid")

    email: EmailAddress
    password: Password
    first_name: PersonName
    last_name: PersonName
    date_of_birth: DateOfBirth
    disclaimer_accepted: Consent
    privacy_terms_accepted: Consent


class RegistrationResponse(BaseModel):
    """The answer of a successful registration (API_DESIGN §4.2).

    Attributes:
        next_step: Always `enter_verification_code`.
    """

    next_step: Literal["enter_verification_code"]


class RegistrationVerificationRequest(BaseModel):
    """The body of `POST /api/v1/registrations/verify` (API_DESIGN §4.2).

    An unknown field is refused.

    Attributes:
        email: The email address of the registration; at most 254 characters.
        code: The 6-digit code from the email.
    """

    model_config = ConfigDict(extra="forbid")

    email: EmailAddress
    code: VerificationCode


class RegistrationVerificationResponse(BaseModel):
    """The answer of a successful code check (API_DESIGN §4.2).

    Attributes:
        account_status: Always `verified`.
    """

    account_status: Literal["verified"]


class VerificationCodeResendRequest(BaseModel):
    """The body of `POST /api/v1/registrations/verification-code` (API_DESIGN §4.2).

    An unknown field is refused.

    Attributes:
        email: The email address of the registration; at most 254 characters.
    """

    model_config = ConfigDict(extra="forbid")

    email: EmailAddress


class PasswordResetRequest(BaseModel):
    """The body of `POST /api/v1/password-resets` (API_DESIGN §4.2).

    An unknown field is refused, also a new password: the new password is
    sent later to `POST /api/v1/me/password` (MEMORY D-170).

    Attributes:
        email: The login email of the account; at most 254 characters.
    """

    model_config = ConfigDict(extra="forbid")

    email: EmailAddress


class PasswordChangeRequest(BaseModel):
    """The body of `POST /api/v1/me/password` (API_DESIGN §4.3).

    The new password has the same length rules as at registration. An unknown
    field is refused.

    Attributes:
        password: The new password; 12 characters to 72 bytes. Never shown in
            a log or an error.
    """

    model_config = ConfigDict(extra="forbid")

    password: Password


class UserAddressResponse(BaseModel):
    """The postal address in `GET /api/v1/me` (API_DESIGN §4.3).

    Attributes:
        address_line: Street and house number.
        postal_code: The postal code.
        city: The city.
    """

    address_line: str
    postal_code: str
    city: str


class NotificationSettingsResponse(BaseModel):
    """The reminder settings in `GET /api/v1/me` (API_DESIGN §4.3).

    Attributes:
        reminder_email_enabled: Reminders by email are on.
        reminder_push_enabled: Reminders by push message are on.
        reminder_days_before_deadline: The days before a deadline that get a
            reminder.
    """

    reminder_email_enabled: bool
    reminder_push_enabled: bool
    reminder_days_before_deadline: list[int]


class OwnAccountResponse(BaseModel):
    """The answer of `GET /api/v1/me` (API_DESIGN §4.3).

    `is_read_only` comes with T-206 (MEMORY D-197).

    Attributes:
        id: The account id.
        customer_number: Shown in the app only, never on a letter (PRD A-05).
        email: The login email.
        first_name: The decrypted first name.
        last_name: The decrypted last name.
        date_of_birth: The decrypted date of birth.
        address: The decrypted address; `None` until the profile is complete.
        account_status: `verified` or `active`.
        role: `user` or `admin`.
        is_profile_complete: `True` when the status is `active`.
        notification_settings: The reminder settings.
        created_at: When the account was created.
    """

    id: UUID
    customer_number: str
    email: str
    first_name: str
    last_name: str
    date_of_birth: date
    address: UserAddressResponse | None
    account_status: AccountStatus
    role: UserRole
    is_profile_complete: bool
    notification_settings: NotificationSettingsResponse
    created_at: datetime


class OwnAccountChangeRequest(BaseModel):
    """The body of `PATCH /api/v1/me` (API_DESIGN §4.3).

    A missing field keeps its stored value; a sent `null` is refused. The
    router checks that the three address fields come together, so each
    missing one gets its own error, and it does the age check, which needs
    the app clock (MEMORY D-189).

    Attributes:
        first_name: The new first name, with the rules of the registration.
        last_name: The new last name, with the rules of the registration.
        date_of_birth: The new date of birth as `YYYY-MM-DD`.
        address_line: Street and house number.
        postal_code: The German postal code: exactly 5 digits.
        city: The city.
    """

    model_config = ConfigDict(extra="forbid")

    first_name: PersonName | None = None
    last_name: PersonName | None = None
    date_of_birth: DateOfBirth | None = None
    address_line: AddressLine | None = None
    postal_code: PostalCode | None = None
    city: City | None = None

    @field_validator(
        "first_name",
        "last_name",
        "date_of_birth",
        "address_line",
        "postal_code",
        "city",
        mode="before",
    )
    @classmethod
    def refuse_null(cls, value: object) -> object:
        """Refuse a sent `null` with `refuse_null_value`."""
        return refuse_null_value(value)


class ReferenceNumberCreationRequest(BaseModel):
    """The body of `POST /api/v1/me/reference-numbers` (API_DESIGN §4.3).

    Attributes:
        authority_id: The authority of the number; it must be active.
        reference_label: The name of the number, like "Versichertennummer".
        reference_number: The number itself.
    """

    model_config = ConfigDict(extra="forbid")

    authority_id: UUID
    reference_label: ReferenceLabel
    reference_number: ReferenceNumber


class ReferenceNumberChangeRequest(BaseModel):
    """The body of `PATCH /api/v1/me/reference-numbers/{reference_number_id}`.

    A missing field keeps its stored value; a sent `null` is refused; an empty
    body changes nothing (API_DESIGN §4.3).

    Attributes:
        reference_label: The new name of the number.
        reference_number: The new number itself.
    """

    model_config = ConfigDict(extra="forbid")

    reference_label: ReferenceLabel | None = None
    reference_number: ReferenceNumber | None = None

    @field_validator("reference_label", "reference_number", mode="before")
    @classmethod
    def refuse_null(cls, value: object) -> object:
        """Refuse a sent `null` with `refuse_null_value`."""
        return refuse_null_value(value)


class ReferenceNumberAuthorityResponse(BaseModel):
    """The authority of one reference number (API_DESIGN §4.3).

    Attributes:
        id: The authority id.
        display_name: The name of the authority.
    """

    id: UUID
    display_name: str


class ReferenceNumberResponse(BaseModel):
    """One reference number (API_DESIGN §4.3).

    Attributes:
        id: The id of the reference number.
        authority: The authority of the number.
        reference_label: The name of the number.
        reference_number: The number, decrypted.
        updated_at: When the number was last changed.
    """

    id: UUID
    authority: ReferenceNumberAuthorityResponse
    reference_label: str
    reference_number: str
    updated_at: datetime


class ReferenceNumberListResponse(BaseModel):
    """The body of `GET /api/v1/me/reference-numbers` (API_DESIGN §4.3).

    Attributes:
        items: The numbers, sorted by authority name, case ignored, then by
            authority id (MEMORY D-201).
    """

    items: list[ReferenceNumberResponse]
