"""Unit tests for the dates that are printed in a quote (RAG §8.1).

Every quote is invented.
"""

from datetime import date

import allure
import pytest

from app.features.letters.printed_dates import (
    PrintedDate,
    find_printed_dates,
    is_date_in_quote,
)

pytestmark = [allure.feature("letters"), allure.story("RAG §8.1")]

FULL_DATE = (2026, 1, 15)
NO_YEAR = (None, 1, 15)


@pytest.mark.parametrize(
    ("quote", "expected_date"),
    [
        ("bis zum 15.01.2026.", FULL_DATE),
        ("bis zum 15.1.26", FULL_DATE),
        ("bis zum 15. 01. 2026", FULL_DATE),
        ("bis zum 15. 1. 26 schicken", FULL_DATE),
        ("bis zum 15/01/2026", FULL_DATE),
        ("bis zum 15/1/26", FULL_DATE),
        ("bis zum 2026-01-15", FULL_DATE),
        ("bis zum 15. Januar 2026", FULL_DATE),
        ("bis zum 15 JANUAR 2026", FULL_DATE),
        ("bis zum 15.Januar 26", FULL_DATE),
        ("bis zum 15. Jan. 2026", FULL_DATE),
        ("bis zum 15. Jan 2026", FULL_DATE),
        ("bis zum 15. Jänner 2026", FULL_DATE),
        ("bis zum 15. Ja\u0308nner 2026", FULL_DATE),
        ("(15.01.2026)", FULL_DATE),
        ("bis zum 15.01.", NO_YEAR),
        ("bis zum 15.1. um 12 Uhr", NO_YEAR),
        ("bis zum 15. Januar", NO_YEAR),
        ("bis zum 15. Jan. schicken", NO_YEAR),
        ("bis zum 15.01. 10 Uhr", NO_YEAR),
        ("bis zum 15.01. 10:30 Uhr", NO_YEAR),
        ("bis zum 15. Januar 10.30 Uhr", NO_YEAR),
        ("bis zum 15. Januar 2000 Euro", NO_YEAR),
        ("bis zum 15.01. 50,00 €", NO_YEAR),
    ],
)
def test_every_printed_form_of_a_date_is_read(
    quote: str, expected_date: PrintedDate
) -> None:
    assert find_printed_dates(quote) == [expected_date]


@pytest.mark.parametrize(
    "quote",
    [
        "bis zum 15.\n01.\n2026",
        "bis zum 15.\u00a0Januar\u00a02026",
        "bis zum 15.\u202f01.\u202f2026",
        "bis zum 15. Janu-\nar 2026",
        "bis zum 15. Ja- nuar 2026",
        "bis zum 15. Janu\u00ad\nar 2026",
        "bis zum 15. Ja\u00adnuar 2026",
        "bis zum 15. Janu\u2010\r\nar 2026",
        "bis zum 2026-\n01-15",
        "bis zum 2026\u201101\u201115",
        "bis zum 15.01.\u200b2026",
    ],
    ids=[
        "line_breaks",
        "non_breaking_spaces",
        "narrow_spaces",
        "hyphen_at_line_end",
        "hyphen_and_space",
        "soft_hyphen_at_line_end",
        "soft_hyphen",
        "other_hyphen",
        "iso_with_line_break",
        "non_breaking_hyphens",
        "invisible_space",
    ],
)
def test_spaces_line_breaks_and_hyphens_do_not_disturb_a_date(quote: str) -> None:
    assert find_printed_dates(quote) == [FULL_DATE]


@pytest.mark.parametrize(
    ("month_name", "month"),
    [
        ("Januar", 1),
        ("Jan", 1),
        ("Jän", 1),
        ("Februar", 2),
        ("Feber", 2),
        ("Febr", 2),
        ("Feb", 2),
        ("März", 3),
        ("MÄRZ", 3),
        ("Maerz", 3),
        ("Mär", 3),
        ("Mrz", 3),
        ("April", 4),
        ("Apr", 4),
        ("Mai", 5),
        ("Juni", 6),
        ("Jun", 6),
        ("Juli", 7),
        ("Jul", 7),
        ("August", 8),
        ("Aug", 8),
        ("September", 9),
        ("Sept", 9),
        ("Sep", 9),
        ("Oktober", 10),
        ("Okt", 10),
        ("November", 11),
        ("Nov", 11),
        ("Dezember", 12),
        ("Dez", 12),
    ],
)
def test_every_name_of_a_month_is_read(month_name: str, month: int) -> None:
    assert find_printed_dates(f"am 9. {month_name} 2026") == [(2026, month, 9)]


@pytest.mark.parametrize(
    "quote",
    [
        "",
        "innerhalb eines Monats",
        "Aktenzeichen 115.01.2026",
        "Abschnitt 7.15.01.2026",
        "Nummer 15.01.20261",
        "Nummer 15.01.202",
        "Nummer 15.01.2026.7",
        "Nummer A15.01.2026",
        "Nummer 7/15/01/2026",
        "Nummer 15/01/2026/7",
        "Nummer KD-2026-01-15",
        "Nummer 2026-01-15-7",
        "Betrag 1.500,15 Euro",
        "am 32.01.2026",
        "am 15.13.2026",
        "am 0.01.2026",
        "zahlen Sie 15.01 Euro",
        "15. Maier",
        "Januar 2026",
        "15. Jun\u0131 2026",
        "\u0661\u0665.\u0660\u0661.\u0662\u0660\u0662\u0666",
    ],
)
def test_number_that_only_looks_like_a_date_is_no_date(quote: str) -> None:
    assert find_printed_dates(quote) == []


@pytest.mark.parametrize(
    ("quote", "expected_dates"),
    [
        ("vom 15.01.2026 bis 20.02.2026", {FULL_DATE, (2026, 2, 20)}),
        ("vom 15.01.-20.02.2026", {NO_YEAR, (2026, 2, 20)}),
        ("vom 15.01.-\n20.02.2026", {NO_YEAR, (2026, 2, 20)}),
        ("vom 15. Januar bis 20.02.2026", {NO_YEAR, (2026, 2, 20)}),
        ("vom 15.01. 20.02.2026", {NO_YEAR, (2026, 2, 20)}),
    ],
)
def test_all_dates_of_one_quote_are_read(
    quote: str, expected_dates: set[PrintedDate]
) -> None:
    assert set(find_printed_dates(quote)) == expected_dates


@pytest.mark.parametrize(
    ("deadline_date", "is_found"),
    [
        (date(2026, 1, 15), True),
        (date(2026, 2, 20), True),
        (date(2026, 1, 20), False),
        (date(2026, 2, 15), False),
        (date(2027, 1, 15), False),
        (date(2025, 1, 15), False),
    ],
    ids=[
        "first_date",
        "second_date",
        "day_of_the_other_date",
        "month_of_the_other_date",
        "next_year",
        "last_year",
    ],
)
def test_deadline_must_be_one_whole_date_of_the_quote(
    deadline_date: date, is_found: bool
) -> None:
    quote = "vom 15.01.2026 bis zum 20. Februar 2026"

    assert is_date_in_quote(deadline_date, quote, date(2025, 12, 1)) == is_found


@pytest.mark.parametrize(
    ("quote", "deadline_date", "letter_date", "is_found"),
    [
        ("bis 15.01.", date(2027, 1, 15), date(2026, 12, 20), True),
        ("bis 15.01.", date(2028, 1, 15), date(2026, 12, 20), False),
        ("bis 15.01.", date(2027, 1, 16), date(2026, 12, 20), False),
        ("bis 15.01.", date(2027, 2, 15), date(2026, 12, 20), False),
        ("bis 15. Januar", date(2027, 1, 15), date(2026, 1, 16), True),
        ("bis 15. Januar", date(2027, 1, 15), date(2026, 1, 15), False),
        ("bis 15. Januar", date(2026, 1, 15), date(2026, 1, 15), True),
        ("bis 15. Januar", date(2040, 1, 15), None, True),
        ("bis 29.02.", date(2028, 2, 29), date(2028, 1, 10), True),
        ("bis 28.02.", date(2029, 2, 28), date(2028, 2, 29), True),
        ("bis 01.03.", date(2029, 3, 1), date(2028, 2, 29), False),
        ("bis 29.02.2028", date(2028, 2, 29), date(2026, 1, 10), True),
        ("bis 29.02.2027", date(2027, 2, 28), date(2026, 12, 20), False),
        ("bis 29.02.2027", date(2027, 3, 1), date(2026, 12, 20), False),
    ],
    ids=[
        "turn_of_the_year",
        "one_year_too_late",
        "other_day",
        "other_month",
        "one_day_less_than_a_year",
        "exactly_a_year",
        "day_of_the_letter",
        "no_letter_date",
        "leap_day_without_year",
        "letter_on_a_leap_day",
        "a_year_after_a_leap_day",
        "leap_day_with_year",
        "wrong_leap_day_is_not_the_28th",
        "wrong_leap_day_is_not_the_first_of_march",
    ],
)
def test_date_without_a_year_must_be_near_the_letter_date(
    quote: str, deadline_date: date, letter_date: date | None, is_found: bool
) -> None:
    assert is_date_in_quote(deadline_date, quote, letter_date) == is_found


def test_quote_without_a_date_proves_no_deadline() -> None:
    assert not is_date_in_quote(date(2026, 1, 15), "innerhalb eines Monats", None)
