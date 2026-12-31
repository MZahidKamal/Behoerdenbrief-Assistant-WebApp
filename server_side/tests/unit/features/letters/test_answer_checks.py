"""Unit tests for the checks that several steps of a letter share (RAG §8.1).

The steps test the cutting of texts and the deadline with whole answers.
"""

import allure
import pytest

from app.features.letters.answer_checks import (
    has_bengali_sign,
    has_enough_bengali,
    has_visible_text,
    is_email_address,
    read_answer_id,
    tidy_line,
)

pytestmark = [allure.feature("letters")]

CHECK_STORY = "RAG §8.1"

# Only the first one is a letter.
KA = "\u0995"
VOWEL_SIGN = "\u09bf"
JOINER = "\u200d"
BENGALI_DIGIT = "\u09e7"


@pytest.mark.parametrize(
    ("text", "is_enough"),
    [
        (KA * 20 + "a" * 80, True),
        (KA * 19 + "a" * 81, False),
        (KA + "a" * 4, True),
        (KA + "a" * 5, False),
        # Signs, digits and spaces are no letters, on neither side.
        (KA + VOWEL_SIGN + JOINER + "a" * 5, False),
        (KA + "a" * 4 + "1234567890 .,€" * 9, True),
        (BENGALI_DIGIT * 50 + "a", False),
        # Letters of other scripts count as letters that are not Bengali.
        (KA + "\u0915" * 5, False),
        ("", False),
        ("123 \u200d", False),
    ],
    ids=[
        "exactly_twenty_percent",
        "below_twenty_percent",
        "one_of_five",
        "one_of_six",
        "vowel_signs_do_not_help",
        "digits_do_not_hurt",
        "bengali_digits_do_not_help",
        "another_indian_script",
        "empty",
        "no_letter",
    ],
)
def test_text_needs_twenty_percent_bengali_letters(text: str, is_enough: bool) -> None:
    allure.dynamic.story(CHECK_STORY)

    assert has_enough_bengali(text) is is_enough


@pytest.mark.parametrize(
    ("sign", "is_bengali"),
    [
        ("\u0980", True),
        (KA, True),
        (VOWEL_SIGN, True),
        (BENGALI_DIGIT, True),
        ("\u09ff", True),
        # The end of a Bengali sentence.
        ("\u0964", True),
        ("\u0965", True),
        # The signs directly beside these two ranges.
        ("\u097f", False),
        ("\u0a00", False),
        ("\u0963", False),
        ("\u0966", False),
        (JOINER, False),
        ("ß", False),
        ("", False),
    ],
    ids=lambda value: f"U+{ord(value):04X}" if value and value is not True else None,
)
def test_one_bengali_sign_in_a_german_text_is_found(
    sign: str, is_bengali: bool
) -> None:
    allure.dynamic.story(CHECK_STORY)

    assert has_bengali_sign(f"Straße 1 {sign}") is is_bengali


@pytest.mark.parametrize(
    ("id_text", "is_read"),
    [
        ("0b9f6c1e-2a3d-4e5f-8a7b-9c0d1e2f3a4b", True),
        ("0B9F6C1E-2A3D-4E5F-8A7B-9C0D1E2F3A4B", True),
        (" 0b9f6c1e-2a3d-4e5f-8a7b-9c0d1e2f3a4b\n", True),
        ("0b9f6c1e2a3d4e5f8a7b9c0d1e2f3a4b", False),
        ("{0b9f6c1e-2a3d-4e5f-8a7b-9c0d1e2f3a4b}", False),
        ("0b9f6c1e-2a3d-4e5f-8a7b-9c0d1e2f3a4", False),
        ("0b9f6c1e-2a3d-4e5f-8a7b-9c0d1e2f3a4bc", False),
        ("0b9f6c1e-2a3d-4e5f-8a7b-9c0d1e2f3a4g", False),
        ("", False),
        ("null", False),
    ],
    ids=[
        "normal",
        "capital_letters",
        "spaces_around",
        "no_hyphens",
        "in_brackets",
        "too_short",
        "too_long",
        "wrong_letter",
        "empty",
        "word_null",
    ],
)
def test_id_is_read_only_in_its_printed_form(id_text: str, is_read: bool) -> None:
    allure.dynamic.story(CHECK_STORY)

    read_id = read_answer_id(id_text)

    expected_id = "0b9f6c1e-2a3d-4e5f-8a7b-9c0d1e2f3a4b" if is_read else "None"
    assert str(read_id) == expected_id


@pytest.mark.parametrize(
    ("text", "is_visible"),
    [("a", True), (f" {KA}\n", True), ("-", True), (" \n\t", False), (JOINER, False)],
    ids=["letter", "bengali", "sign", "spaces", "only_a_joiner"],
)
def test_text_with_only_spaces_and_joiners_is_not_visible(
    text: str, is_visible: bool
) -> None:
    allure.dynamic.story(CHECK_STORY)

    assert has_visible_text(text) is is_visible


def test_line_with_only_invisible_signs_is_no_value() -> None:
    allure.dynamic.story("MEMORY D-252")

    # The user could not save such a value again.
    assert tidy_line(f" {JOINER} {JOINER}", 100, "invented_field") is None
    assert tidy_line(f" {KA}{JOINER} \n b", 100, "invented_field") == f"{KA}{JOINER} b"
    assert tidy_line(None, 100, "invented_field") is None


@pytest.mark.parametrize(
    ("text", "is_address"),
    [
        ("amt@musteramt.example", True),
        ("Amt <amt@musteramt.example>", False),
        ("amt@musteramt.example, amt@musteramt.example", False),
        ("amt", False),
        ("", False),
        ("a\u200bmt@musteramt.example", False),
        ("ämt@musteramt.example", False),
        (f"{'a' * 64}@{'b' * 63}.{'c' * 63}.{'d' * 58}.de", True),
        (f"{'a' * 64}@{'b' * 63}.{'c' * 63}.{'d' * 59}.de", False),
    ],
    ids=[
        "normal",
        "with_a_name",
        "two_addresses",
        "no_at_sign",
        "empty",
        "invisible_sign",
        "umlaut_before_the_at_sign",
        "longest",
        "one_too_long",
    ],
)
def test_only_one_plain_email_address_is_accepted(text: str, is_address: bool) -> None:
    allure.dynamic.story("API_DESIGN §1.12")

    assert is_email_address(text) is is_address
