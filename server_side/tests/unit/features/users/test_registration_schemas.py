"""Unit tests: the registration request schema (API_DESIGN §1.12, §4.2).

Every test uses invented names, emails and passwords only.
"""

from datetime import date

import allure
import pytest
from pydantic import SecretStr, ValidationError

from app.core.exceptions import get_field_error_code
from app.features.users.schemas import (
    RegistrationRequest,
    get_latest_allowed_date_of_birth,
)

pytestmark = [allure.feature("users")]

FIELD_LIMITS_STORY = "API_DESIGN §1.12"
REGISTRATION_STORY = "API_DESIGN §4.2"

REGISTRATION_PASSWORD = SecretStr("an-invented-long-passphrase-2026")
VALID_REGISTRATION_BODY: dict[str, object] = {
    "email": "rahim@example.com",
    "password": REGISTRATION_PASSWORD.get_secret_value(),
    "first_name": "Rahim",
    "last_name": "Uddin",
    "date_of_birth": "1990-05-14",
    "disclaimer_accepted": True,
    "privacy_terms_accepted": True,
}
NAME_FIELDS = ["first_name", "last_name"]


def _build_body(field_name: str, value: object) -> dict[str, object]:
    return {**VALID_REGISTRATION_BODY, field_name: value}


def _find_field_errors(body: dict[str, object]) -> list[tuple[object, object]]:
    # Each error as (place, our field code), the code the API answers with.
    # `.get(...)`, so a missing key fails on the test's own assert.
    try:
        RegistrationRequest.model_validate(body)
    except ValidationError as error:
        field_errors: list[tuple[object, object]] = []
        for validation_error in error.errors():
            error_type = validation_error.get("type")
            field_code = (
                get_field_error_code(error_type)
                if isinstance(error_type, str)
                else None
            )
            field_errors.append((validation_error.get("loc"), field_code))
        return field_errors
    return []


def test_registration_request_accepts_body_when_all_fields_are_valid() -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange: text around email and names is trimmed (API_DESIGN §1.12).
    body = {
        **VALID_REGISTRATION_BODY,
        "email": " rahim@example.com ",
        "first_name": "  Rahim ",
        "last_name": " Uddin  ",
    }

    # Act
    registration_request = RegistrationRequest.model_validate(body)

    # Assert
    assert registration_request.email == "rahim@example.com"
    assert registration_request.password == REGISTRATION_PASSWORD
    assert registration_request.first_name == "Rahim"
    assert registration_request.last_name == "Uddin"
    assert registration_request.date_of_birth == date(1990, 5, 14)
    assert registration_request.disclaimer_accepted is True
    assert registration_request.privacy_terms_accepted is True


@pytest.mark.parametrize("field_name", NAME_FIELDS)
@pytest.mark.parametrize(
    ("name", "expected_name"),
    [
        ("José", "José"),
        ("José", "José"),
        ("Søren", "Søren"),
        ("Anna Maria", "Anna Maria"),
        ("Meyer-Schmidt", "Meyer-Schmidt"),
        ("Meyer‐Schmidt", "Meyer‐Schmidt"),
        ("Meyer‑Schmidt", "Meyer‑Schmidt"),
        ("Meyer–Schmidt", "Meyer–Schmidt"),
        ("D'Souza", "D'Souza"),
        ("D’Souza", "D’Souza"),
        ("DʼSouza", "DʼSouza"),
        ("Md. Rahim", "Md. Rahim"),
        ("A" * 50, "A" * 50),
    ],
    ids=[
        "accent",
        "decomposed_accent",
        "no_decomposition",
        "space",
        "hyphen_minus",
        "hyphen",
        "non_breaking_hyphen",
        "en_dash",
        "straight_apostrophe",
        "typographic_apostrophe",
        "modifier_letter_apostrophe",
        "period",
        "fifty_characters",
    ],
)
def test_registration_request_accepts_name_when_characters_are_allowed(
    field_name: str, name: str, expected_name: str
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange
    body = _build_body(field_name, name)

    # Act: first without raising, so a refused name fails on the assert.
    field_errors = _find_field_errors(body)

    # Assert: a decomposed accent comes back as one NFC letter.
    assert field_errors == []
    registration_request = RegistrationRequest.model_validate(body)
    assert getattr(registration_request, field_name) == expected_name


@pytest.mark.parametrize("field_name", NAME_FIELDS)
@pytest.mark.parametrize(
    "name",
    [
        "Rahim2",
        "রহম",
        "Иван",
        "Rahim!",
        "Rahim_Uddin",
        "Anna\tMaria",
        "-",
        ".",
        "'",
    ],
    ids=[
        "digit",
        "bengali",
        "cyrillic",
        "exclamation_mark",
        "underscore",
        "tab",
        "only_hyphen",
        "only_period",
        "only_apostrophe",
    ],
)
def test_registration_request_rejects_name_when_characters_are_not_allowed(
    field_name: str, name: str
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Act
    field_errors = _find_field_errors(_build_body(field_name, name))

    # Assert
    assert field_errors == [((field_name,), "invalid_format")]


@pytest.mark.parametrize("field_name", NAME_FIELDS)
@pytest.mark.parametrize(
    ("name", "expected_code"),
    [("", "too_short"), ("   ", "too_short"), ("A" * 51, "too_long")],
    ids=["empty", "only_spaces", "fifty_one_characters"],
)
def test_registration_request_reports_length_error_when_name_is_out_of_range(
    field_name: str, name: str, expected_code: str
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Act
    field_errors = _find_field_errors(_build_body(field_name, name))

    # Assert
    assert field_errors == [((field_name,), expected_code)]


@pytest.mark.parametrize(
    ("password_text", "expected_errors"),
    [("a" * 11, [(("password",), "password_too_short")]), ("a" * 12, [])],
    ids=["eleven_characters", "twelve_characters"],
)
def test_registration_request_rejects_password_when_shorter_than_twelve(
    password_text: str, expected_errors: list[tuple[object, object]]
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Act
    field_errors = _find_field_errors(_build_body("password", password_text))

    # Assert
    assert field_errors == expected_errors


@pytest.mark.parametrize(
    ("password_text", "expected_errors"),
    [
        ("ä" * 36, []),
        ("ä" * 37, [(("password",), "too_long")]),
        ("a" * 72, []),
        ("a" * 73, [(("password",), "too_long")]),
    ],
    ids=[
        "seventy_two_bytes_umlaut",
        "seventy_four_bytes_umlaut",
        "seventy_two_bytes",
        "seventy_three_bytes",
    ],
)
def test_registration_request_rejects_password_when_longer_than_72_bytes(
    password_text: str, expected_errors: list[tuple[object, object]]
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Act
    field_errors = _find_field_errors(_build_body("password", password_text))

    # Assert: "ä" is two bytes in UTF-8, so 37 of them are 74 bytes.
    assert field_errors == expected_errors


CONSENT_FIELDS = ["disclaimer_accepted", "privacy_terms_accepted"]


@pytest.mark.parametrize("field_name", CONSENT_FIELDS)
@pytest.mark.parametrize(
    ("consent", "expected_code"),
    [(False, "consent_required"), ("true", "invalid_format"), (1, "invalid_format")],
    ids=["false", "text_true", "number_one"],
)
def test_registration_request_rejects_consent_when_it_is_not_true(
    field_name: str, consent: object, expected_code: str
) -> None:
    allure.dynamic.story(REGISTRATION_STORY)

    # Act
    field_errors = _find_field_errors(_build_body(field_name, consent))

    # Assert: only the JSON value `true` counts as consent (API_DESIGN §4.2).
    assert field_errors == [((field_name,), expected_code)]


@pytest.mark.parametrize(
    "email",
    [
        "rahim",
        "rahim@",
        "@example.com",
        "rahim uddin@example.com",
        "rahim@example",
        "rähim@example.com",
        "Rahim <rahim@example.com>",
        "",
    ],
    ids=[
        "no_at_sign",
        "no_domain",
        "no_local_part",
        "space_inside",
        "domain_without_dot",
        "non_ascii_local_part",
        "display_name",
        "empty",
    ],
)
def test_registration_request_rejects_email_when_format_is_invalid(
    email: str,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Act
    field_errors = _find_field_errors(_build_body("email", email))

    # Assert
    assert field_errors == [(("email",), "invalid_format")]


def test_registration_request_rejects_email_when_longer_than_254_characters() -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange: 64 + 1 + 190 = 255 characters; each domain label is at most 63.
    domain = "b" * 63 + "." + "b" * 63 + "." + "c" * 62
    email = "a" * 64 + "@" + domain

    # Act
    field_errors = _find_field_errors(_build_body("email", email))

    # Assert
    assert field_errors == [(("email",), "too_long")]


@pytest.mark.parametrize(
    "date_of_birth",
    ["14.05.1990", 642643200, "1990-02-30", "1990-05-14T00:00:00", "1990-5-14"],
    ids=[
        "german_form",
        "seconds_since_1970",
        "day_does_not_exist",
        "date_with_time",
        "month_without_zero",
    ],
)
def test_registration_request_rejects_date_of_birth_when_format_is_not_iso(
    date_of_birth: object,
) -> None:
    allure.dynamic.story(REGISTRATION_STORY)

    # Act
    field_errors = _find_field_errors(_build_body("date_of_birth", date_of_birth))

    # Assert: 642643200 seconds is 1990-05-14 00:00 UTC; Pydantic alone would
    # accept it.
    assert field_errors == [(("date_of_birth",), "invalid_format")]


def test_registration_request_rejects_body_when_it_has_an_unknown_field() -> None:
    allure.dynamic.story(REGISTRATION_STORY)

    # Act
    field_errors = _find_field_errors(_build_body("referral_code", "ABC123"))

    # Assert
    assert field_errors == [(("referral_code",), "invalid_format")]


@pytest.mark.parametrize(
    ("today", "expected_date"),
    [
        (date(2026, 5, 14), date(2008, 5, 14)),
        (date(2028, 2, 29), date(2010, 2, 28)),
        (date(2026, 3, 1), date(2008, 3, 1)),
    ],
    ids=["normal_day", "leap_day", "first_of_march"],
)
def test_get_latest_allowed_date_of_birth_returns_day_18_years_back(
    today: date, expected_date: date
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Act
    latest_allowed_date_of_birth = get_latest_allowed_date_of_birth(today)

    # Assert: on 29 February the limit is 28 February, so a person born on
    # 29 February turns 18 on 1 March (MEMORY D-189).
    assert latest_allowed_date_of_birth == expected_date
