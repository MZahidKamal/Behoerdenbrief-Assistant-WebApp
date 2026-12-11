"""Unit tests: name and date of birth normalisation for the identity hash.

The steps and their order are fixed in MEMORY D-123. Every test uses
invented names only.
"""

from datetime import UTC, date, datetime

import allure
import pytest

from app.features.users.identity_normalisation import (
    normalise_date_of_birth,
    normalise_name,
)

pytestmark = [allure.feature("users")]

# One account per person: the duplicate check uses these values (PRD A-07).
DUPLICATE_CHECK_STORY = "PRD A-07"

# A date of birth is a date without a time (RULES §4.5).
DATE_WITHOUT_TIME_STORY = "RULES §4.5"


@pytest.mark.parametrize(
    "name",
    ["Müller", "Mueller", "MUELLER", "müller", "MÜLLER", "  Müller  "],
    ids=["umlaut", "ue", "upper_ue", "lower_umlaut", "upper_umlaut", "spaces"],
)
def test_normalise_name_returns_mueller_when_spelling_of_mueller_differs(
    name: str,
) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Act
    normalised_name = normalise_name(name)

    # Assert
    assert normalised_name == "mueller"


def test_normalise_name_returns_mueller_when_umlaut_is_decomposed() -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Arrange: "u" + combining diaeresis (U+0308), two characters that look
    # like one "ü". NFC must join them first (MEMORY D-123, step 1).
    decomposed_name = "Müller"

    # Act
    normalised_name = normalise_name(decomposed_name)

    # Assert
    assert normalised_name == "mueller"


@pytest.mark.parametrize(
    ("name", "expected_name"),
    [
        ("Özdemir", "oezdemir"),
        ("Bäcker", "baecker"),
        ("Straße", "strasse"),
        ("STRAẞE", "strasse"),
        ("Strasse", "strasse"),
    ],
    ids=["o_umlaut", "a_umlaut", "sharp_s", "capital_sharp_s", "double_s"],
)
def test_normalise_name_applies_german_rules_when_name_has_german_letters(
    name: str, expected_name: str
) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Act
    normalised_name = normalise_name(name)

    # Assert
    assert normalised_name == expected_name


def test_normalise_name_gives_same_result_when_hyphen_and_case_differ() -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Act
    first_result = normalise_name("  MÜLLER-Lüdenscheidt ")
    second_result = normalise_name("mueller luedenscheidt")

    # Assert: the example from the docstring.
    assert first_result == second_result == "mueller luedenscheidt"


@pytest.mark.parametrize(
    ("name", "expected_name"),
    [
        ("José", "jose"),
        ("Jose", "jose"),
        ("François", "francois"),
        ("Muñoz", "munoz"),
    ],
    ids=["e_acute", "no_accent", "c_cedilla", "n_tilde"],
)
def test_normalise_name_removes_accents_when_name_has_other_accents(
    name: str, expected_name: str
) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Act
    normalised_name = normalise_name(name)

    # Assert
    assert normalised_name == expected_name


def test_normalise_name_keeps_letters_when_they_do_not_decompose() -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Act: "ø", "ł" and "ı" have no accent to split off; "ç" has one.
    normalised_name = normalise_name("Søren Łukasz Kılıç")

    # Assert: only the cedilla of "ç" is removed (MEMORY D-123, step 4).
    assert normalised_name == "søren łukasz kılıc"


@pytest.mark.parametrize(
    "hyphen_character",
    ["-", "‐", "‑", "–"],
    ids=["hyphen_minus", "hyphen", "non_breaking_hyphen", "en_dash"],
)
def test_normalise_name_turns_hyphen_into_space_when_name_has_hyphen(
    hyphen_character: str,
) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Act
    normalised_name = normalise_name(f"Meyer{hyphen_character}Schmidt")

    # Assert
    assert normalised_name == "meyer schmidt"


@pytest.mark.parametrize(
    "apostrophe_character",
    ["'", "’", "ʼ"],
    ids=["straight", "typographic", "modifier_letter"],
)
def test_normalise_name_removes_apostrophe_when_name_has_apostrophe(
    apostrophe_character: str,
) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Act
    normalised_name = normalise_name(f"D{apostrophe_character}Souza")

    # Assert
    assert normalised_name == "dsouza"


@pytest.mark.parametrize(
    "name",
    ["Md. Rahim", "Md.Rahim", "MD.  Rahim", "Md Rahim"],
    ids=["period_and_space", "period_only", "upper_period_spaces", "no_period"],
)
def test_normalise_name_turns_period_into_space_when_name_has_period(
    name: str,
) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Act
    normalised_name = normalise_name(name)

    # Assert: a period becomes a space, like a hyphen (MEMORY D-189).
    assert normalised_name == "md rahim"


@pytest.mark.parametrize(
    "name",
    ["  Anna   Maria  ", "Anna\tMaria", "Anna\nMaria", "Anna Maria"],
    ids=["many_spaces", "tab", "line_break", "non_breaking_space"],
)
def test_normalise_name_uses_one_space_when_whitespace_differs(name: str) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Act
    normalised_name = normalise_name(name)

    # Assert
    assert normalised_name == "anna maria"


@pytest.mark.parametrize(
    "name",
    ["", "   ", "\t\n", "-", "'", "  -  ", ".", " . ", "’‑ʼ", "́"],
    ids=[
        "empty",
        "only_spaces",
        "only_tab_and_line_break",
        "only_hyphen",
        "only_apostrophe",
        "hyphen_between_spaces",
        "only_period",
        "period_between_spaces",
        "only_typographic_marks",
        "only_combining_accent",
    ],
)
def test_normalise_name_raises_value_error_when_result_is_empty(name: str) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Act and assert: the result is checked, not the input (MEMORY D-123).
    with pytest.raises(ValueError, match="empty after normalisation"):
        normalise_name(name)


@pytest.mark.parametrize(
    "name",
    ["  MÜLLER-Lüdenscheidt ", "D’Souza", "José", "Søren", "Md. Rahim"],
    ids=["german", "apostrophe", "accent", "no_decomposition", "period"],
)
def test_normalise_name_returns_same_value_when_result_is_normalised_again(
    name: str,
) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Arrange
    normalised_name = normalise_name(name)

    # Act
    normalised_again = normalise_name(normalised_name)

    # Assert: a stored result never changes when it is normalised again.
    assert normalised_again == normalised_name


@pytest.mark.parametrize(
    ("date_of_birth", "expected_text"),
    [(date(1990, 5, 1), "1990-05-01"), (date(2000, 12, 31), "2000-12-31")],
    ids=["leading_zeros", "end_of_year"],
)
def test_normalise_date_of_birth_returns_iso_text_when_date_given(
    date_of_birth: date, expected_text: str
) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Act
    normalised_date_of_birth = normalise_date_of_birth(date_of_birth)

    # Assert
    assert normalised_date_of_birth == expected_text


def test_normalise_date_of_birth_raises_type_error_when_datetime_given() -> None:
    allure.dynamic.story(DATE_WITHOUT_TIME_STORY)

    # Arrange: a `datetime` is also a `date`, so mypy accepts it here.
    date_and_time = datetime(1990, 5, 1, tzinfo=UTC)

    # Act and assert: a time would change the text and so the hash.
    with pytest.raises(TypeError, match="not a datetime"):
        normalise_date_of_birth(date_and_time)
