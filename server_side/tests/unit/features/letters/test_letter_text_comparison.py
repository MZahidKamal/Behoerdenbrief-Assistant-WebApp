"""Unit tests for the comparison of a quote or a number with a letter (RAG §8.1).

All sentences and numbers are invented.
"""

import allure
import pytest

from app.features.letters.letter_text_comparison import (
    is_number_in_letter_text,
    is_quote_in_letter_text,
    normalise_quote,
    prepare_letter_text,
)

pytestmark = [allure.feature("letters")]

COMPARISON_STORY = "RAG §8.1"


@pytest.mark.parametrize(
    ("quote", "letter_text"),
    [
        ("bis zum 03.12.2026", "Bitte bis zum 03.12.2026 melden."),
        ("bis  zum\n03.12.2026", "Bitte bis zum 03.12.2026 melden."),
        ("bis zum 03.12.2026", "Bitte bis\nzum \t 03.12.2026 melden."),
        ("bis zum 03.12.2026", "Bitte bis\u00a0zum\u202f03.12.2026 melden."),
        ("bis zum 03.12.2026", "Seite 1: bis zum\n\n\n03.12.2026 Seite 2"),
        ("im Dezember 2026", "im Dezem-\nber 2026"),
        ("im Dezember 2026", "im Dezem- \n  ber 2026"),
        ("im Dezember 2026", "im Dezem\u2010\nber 2026"),
        ("im Dezember 2026", "im Dezem\u00ad\nber 2026"),
        ("im Dezember 2026", "im De\u00adzember 2026"),
        ("im Dezem-\nber 2026", "im Dezem-\nber 2026"),
        ("im Dezem- ber 2026", "im Dezem-\nber 2026"),
        ("im Dezem-ber 2026", "im Dezem-\nber 2026"),
        ("im Dezem-\nber 2026", "im Dezember 2026"),
        ("Muster-Antrag", "der Muster-\nAntrag"),
        ("Muster-\nAntrag", "der Muster-Antrag"),
        ("Muster- und Testamt", "Muster-\nund Testamt"),
        ("Muster- und Testamt", "Muster- und Testamt"),
        ("fu\u0308r Mai", "für Mai"),
        ("für Mai", "fu\u0308r Mai"),
        ("(bis 3.5.) [neu]?", "Frist (bis 3.5.) [neu]? Ja"),
        ("3.12.2026", "am 3.12.2026"),
        ("3.12.2026", "am 13.12.2026, nein: am 3.12.2026"),
    ],
    ids=[
        "same_words",
        "other_spaces_in_quote",
        "line_break_and_tab_in_letter",
        "non_breaking_spaces",
        "over_a_page_break",
        "hyphen_at_line_end",
        "hyphen_with_spaces",
        "typographic_hyphen",
        "soft_hyphen_at_line_end",
        "soft_hyphen_in_word",
        "same_hyphen_in_quote",
        "hyphen_and_space_in_quote",
        "only_hyphen_in_quote",
        "hyphen_only_in_quote",
        "real_hyphen_at_line_end",
        "real_hyphen_joined_in_letter",
        "open_hyphen_at_line_end",
        "open_hyphen_in_line",
        "split_umlaut_in_quote",
        "split_umlaut_in_letter",
        "signs_of_a_pattern",
        "whole_date",
        "whole_date_after_longer_one",
    ],
)
def test_quote_is_found_when_only_spaces_or_hyphens_differ(
    quote: str, letter_text: str
) -> None:
    allure.dynamic.story(COMPARISON_STORY)

    assert is_quote_in_letter_text(quote, prepare_letter_text(letter_text))


@pytest.mark.parametrize(
    ("quote", "letter_text"),
    [
        ("bis zum 04.12.2026", "Bitte bis zum 03.12.2026 melden."),
        ("Bis zum 03.12.2026", "Bitte bis zum 03.12.2026 melden."),
        ("bis zum 03.12.2026!", "Bitte bis zum 03.12.2026 melden."),
        ("biszum 03.12.2026", "Bitte bis zum 03.12.2026 melden."),
        ("bis zum 03.12.2026", "Bitte biszum 03.12.2026 melden."),
        ("fur Mai", "für Mai"),
        ("im Dezember", "im Dezem-ber"),
        ("im Dezem-ber", "im Dezember"),
        ("3.12.2026", "am 13.12.2026"),
        ("am 3.12.202", "am 3.12.2026"),
        ("am 1012", "am 10-\n12"),
        ("a.c", "abc"),
        ("", "Bitte bis zum 03.12.2026 melden."),
        (" \n ", "Bitte bis zum 03.12.2026 melden."),
        ("...", "Bitte warten ..."),
        ("-", "Muster-\nAntrag"),
        ("bis zum 03.12.2026", ""),
    ],
    ids=[
        "other_digit",
        "other_capital_letter",
        "extra_sign",
        "missing_space_in_quote",
        "missing_space_in_letter",
        "other_letter",
        "hyphen_inside_a_line",
        "extra_hyphen_in_quote",
        "cut_number_at_start",
        "cut_number_at_end",
        "digits_joined_over_line_end",
        "dot_is_no_pattern",
        "empty_quote",
        "only_spaces",
        "only_dots",
        "only_hyphen",
        "empty_letter",
    ],
)
def test_quote_is_not_found_when_a_letter_digit_or_sign_differs(
    quote: str, letter_text: str
) -> None:
    allure.dynamic.story(COMPARISON_STORY)

    assert not is_quote_in_letter_text(quote, prepare_letter_text(letter_text))


@pytest.mark.parametrize(
    ("number", "letter_text"),
    [
        ("K123456", "Nummer: K 123 456"),
        ("K 123 456", "Nummer: K123456"),
        ("K 123 456", "Nummer: K\u00a0123\n456"),
        ("12-AB/7", "Zeichen 12-AB/7."),
        ("12-AB/7", "Zeichen 12-\nAB/7."),
        ("123456", "BG123456"),
        ("AB", "7AB7"),
        ("U\u0308 1", "Ü1"),
        ("/12", "3/12"),
    ],
    ids=[
        "spaces_in_letter",
        "spaces_in_number",
        "other_spaces",
        "signs",
        "line_end",
        "digits_after_letters",
        "letters_between_digits",
        "split_umlaut",
        "sign_at_start",
    ],
)
def test_number_is_found_when_only_spaces_differ(number: str, letter_text: str) -> None:
    allure.dynamic.story(COMPARISON_STORY)

    assert is_number_in_letter_text(number, letter_text)


@pytest.mark.parametrize(
    ("number", "letter_text"),
    [
        ("K123457", "Nummer: K 123 456"),
        ("k123456", "Nummer: K 123 456"),
        ("123456", "Nummer: 1234567"),
        ("123456", "Nummer: 0123456"),
        ("AB1", "Nummer: CAB1"),
        ("1AB", "Nummer: 1ABC"),
        ("12AB7", "Zeichen 12-AB/7"),
        ("", "Nummer: K 123 456"),
        ("--", "Nummer: --"),
        ("K123456", ""),
    ],
    ids=[
        "other_digit",
        "small_letter",
        "longer_at_end",
        "longer_at_start",
        "more_letters_at_start",
        "more_letters_at_end",
        "missing_signs",
        "empty_number",
        "only_signs",
        "empty_letter",
    ],
)
def test_number_is_not_found_when_the_letter_has_another_one(
    number: str, letter_text: str
) -> None:
    allure.dynamic.story(COMPARISON_STORY)

    assert not is_number_in_letter_text(number, letter_text)


def test_normalise_quote_gives_equal_quotes_one_form() -> None:
    allure.dynamic.story(COMPARISON_STORY)

    quotes = [
        "im Dezember für Sie",
        " im  Dezem-\nber fu\u0308r\nSie ",
        "im De\u00adzember\u00a0für Sie",
    ]

    assert {normalise_quote(quote) for quote in quotes} == {"im Dezember für Sie"}
