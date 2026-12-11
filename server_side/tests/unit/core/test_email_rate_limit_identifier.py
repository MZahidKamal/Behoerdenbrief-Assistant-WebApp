"""Unit tests: the counter identifier of an email (SECURITY §11; T-398).

The expected values are built here with `hmac`, not with the app helper, so a
wrong prefix, key, hash or text encoding fails on the test's own assertion.
Every email and key is invented.
"""

import hashlib
import hmac

import allure

from app.core.email_rate_limit_identifier import build_email_identifier

pytestmark = [allure.feature("server")]

RATE_LIMIT_STORY = "SECURITY §11"

FIRST_KEY = bytes(range(32))
SECOND_KEY = bytes(range(32, 64))
REGISTRATION_EMAIL = "rahim@example.com"
HEXADECIMAL_CHARACTERS = set("0123456789abcdef")


def _build_expected_identifier(key: bytes, hashed_text: str) -> str:
    return hmac.new(key, hashed_text.encode("utf-8"), hashlib.sha256).hexdigest()


def test_build_email_identifier_returns_prefixed_hmac_when_email_is_given() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Act
    identifier = build_email_identifier(REGISTRATION_EMAIL, FIRST_KEY)

    # Assert: the prefix `email:` is part of the hashed text (MEMORY D-191).
    expected = _build_expected_identifier(FIRST_KEY, "email:rahim@example.com")
    assert identifier == expected


def test_build_email_identifier_returns_64_hexadecimal_characters_when_built() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Act
    identifier = build_email_identifier(REGISTRATION_EMAIL, FIRST_KEY)

    # Assert
    assert len(identifier) == 64
    assert set(identifier) <= HEXADECIMAL_CHARACTERS


def test_build_email_identifier_returns_other_value_when_key_differs() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Act
    first_identifier = build_email_identifier(REGISTRATION_EMAIL, FIRST_KEY)
    second_identifier = build_email_identifier(REGISTRATION_EMAIL, SECOND_KEY)

    # Assert
    assert first_identifier != second_identifier


def test_build_email_identifier_hashes_utf8_when_domain_is_not_ascii() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Act
    identifier = build_email_identifier("rahim@bücher.example", FIRST_KEY)

    # Assert: UTF-8 bytes, as decided for T-398.
    expected = _build_expected_identifier(FIRST_KEY, "email:rahim@bücher.example")
    assert identifier == expected
