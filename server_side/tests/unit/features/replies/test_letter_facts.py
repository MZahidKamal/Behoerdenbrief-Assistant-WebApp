"""Unit tests: dates and euro amounts of a German letter have a source (RAG §8.1).

Every date and every amount is invented.
"""

import allure
import pytest

from app.features.replies.letter_facts import (
    has_invented_amount,
    has_invented_date,
    read_known_facts,
)

pytestmark = [allure.feature("replies")]

CHECK_STORY = "RAG §8.1"


@pytest.mark.parametrize(
    ("source_text", "german_text", "is_invented"),
    [
        ("am 03.12.2026", "am 03.12.2026", False),
        ("am 3. Dezember 2026", "am 03.12.2026", False),
        ("2026-12-03", "am 3. Dezember 2026", False),
        # Without a year on one side, day and month are enough.
        ("am 03.12.", "am 03.12.2026", False),
        ("am 03.12.2026", "am 3. Dezember", False),
        ("am 03.12.2026", "am 03.12.2027", True),
        ("am 03.12.2026", "am 04.12.2026", True),
        ("am 03.12.2026", "am 03.11.2026", True),
        ("am 03.12.2026 und am 03.12.2027", "am 03.12.2027", False),
        ("", "am 03.12.2026", True),
        ("", "ohne Datum", False),
        ("২০২৬ সালে ০৩.১২.২০২৬ তারিখে", "am 03.12.2026", False),
        ("03.12.2026এর মধ্যে", "am 03.12.2026", False),
        ("am 03.12.2026", "am 03.12.2026 und am 05.12.2026", True),
        # An invisible sign inside a date hides nothing.
        ("am 03.12.2026", "am 04.\u200b12.2026", True),
    ],
    ids=[
        "same",
        "month_name_in_the_source",
        "month_name_in_the_letter",
        "no_year_in_the_source",
        "no_year_in_the_letter",
        "other_year",
        "other_day",
        "other_month",
        "two_years",
        "no_source",
        "no_date",
        "bengali_digits",
        "bengali_ending",
        "second_date_invented",
        "invisible_sign",
    ],
)
def test_date_needs_the_same_day_in_a_source(
    source_text: str, german_text: str, is_invented: bool
) -> None:
    allure.dynamic.story(CHECK_STORY)

    known_facts = read_known_facts(source_text, None)

    assert has_invented_date(german_text, known_facts) is is_invented


@pytest.mark.parametrize(
    ("source_text", "german_text", "is_invented"),
    [
        ("450 €", "450 €", False),
        ("450", "450,00 Euro", False),
        ("450,00 EUR", "450 €", False),
        ("৪৫০ ইউরো", "450,00 €", False),
        ("৪৫০টাকা", "450 €", False),
        ("1.234,56 €", "1234,56 EUR", False),
        ("1 234,56 €", "1.234,56 €", False),
        ("1.234 €", "1234,00 €", False),
        ("450.00 €", "450,00 €", False),
        ("450,- €", "450 €", False),
        ("450 €", "450,- Euro", False),
        ("450 €", "€ 450", False),
        ("450 €", "EUR 450,00", False),
        ("450 €", "450EUR", False),
        ("450 €", "450-Euro-Rate", False),
        # A table can have two numbers beside each other.
        ("Zimmer 2 450,00", "450,00 €", False),
        ("Zimmer 2 450,00", "2450,00 €", False),
        ("450 €", "451 €", True),
        ("450 €", "450,01 €", True),
        ("450 €", "4.500 €", True),
        ("450 €", "45 €", True),
        ("450 €", "1 450 €", True),
        ("450 €", "€ 451", True),
        ("450 €", "EUR 451", True),
        ("450 €", "450 € und 20 €", True),
        ("51 €", "4\u200b51 €", True),
        ("450 €", "450.1.2 €", True),
        ("450 €", "45" + "0" * 40 + " €", True),
        # No amount has 31 characters, so it is refused even with the same source.
        ("4" * 30 + " €", "4" * 30 + " €", False),
        ("4" * 31 + " €", "4" * 31 + " €", True),
        # A date gives no amount.
        ("am 03.12.2026", "2.026 €", True),
        ("", "450 €", True),
        ("", "keine Kosten", False),
        ("", "450 Zimmer", False),
        ("", "450 Europa", False),
        ("450", "450 Euro 2 Mal", False),
        ("450", "451 (Euro)", True),
    ],
    ids=[
        "same",
        "no_currency_in_the_source",
        "without_cents",
        "bengali_digits",
        "bengali_ending",
        "dot_between_groups",
        "space_between_groups",
        "groups_without_cents",
        "dot_before_cents",
        "dash_in_the_source",
        "dash_in_the_letter",
        "sign_first",
        "word_first",
        "no_space",
        "hyphens",
        "table_second_number",
        "table_one_number",
        "one_euro_more",
        "one_cent_more",
        "ten_times",
        "tenth",
        "thousand_more",
        "sign_first_other_number",
        "word_first_other_number",
        "second_amount_invented",
        "invisible_sign",
        "wrong_form",
        "very_long",
        "longest_number",
        "one_character_too_long",
        "year_of_a_date",
        "no_source",
        "no_amount",
        "no_currency",
        "word_with_the_same_start",
        "number_after_the_currency",
        "currency_in_brackets",
    ],
)
def test_euro_amount_needs_the_same_number_in_a_source(
    source_text: str, german_text: str, is_invented: bool
) -> None:
    allure.dynamic.story(CHECK_STORY)

    known_facts = read_known_facts(source_text, None)

    assert has_invented_amount(german_text, known_facts) is is_invented


def test_every_source_text_counts_and_no_value_is_printed() -> None:
    allure.dynamic.story("SECURITY §15")

    known_facts = read_known_facts("৪৫০ ইউরো", "am 03.12.2026: 77 €")

    assert not has_invented_amount("450 € und 77 €", known_facts)
    assert not has_invented_date("am 03.12.2026", known_facts)
    assert repr(known_facts) == "KnownFacts()"
