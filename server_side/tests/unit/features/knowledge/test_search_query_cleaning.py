"""Unit tests: numbers of a person leave the search queries (RAG §6.1 step 1).

All numbers and names are invented (SECURITY §16a).
"""

import logging

import allure
import pytest

from app.features.knowledge.search_query_cleaning import clean_search_queries

pytestmark = [allure.feature("knowledge")]

QUERY_STORY = "RAG §6.1"


@pytest.mark.parametrize(
    "search_query",
    [
        "Fragebogen Familienversicherung Frist Rücksendung",
        "§ 10 Abs. 5 SGB V",
        "§ 28 SGB 5",
        "Kindergeld 2026",
        "Straßenverkehrsamt Führerschein über 18 Jahre",
        "§§ 28, 29 SGB 10",
        "Mitwirkungspflicht § 60/61 SGB I",
        "Bürgergeld-Bescheid Widerspruch",
        "Antrag 1234",
        "§ 16b Abs. 3 AufenthG",
        "জন্মনিবন্ধন সনদ ২০২৬",
    ],
)
def test_clean_queries_keeps_a_query_with_short_numbers(search_query: str) -> None:
    allure.dynamic.story(QUERY_STORY)

    assert clean_search_queries([search_query]) == [search_query]


@pytest.mark.parametrize(
    ("search_query", "cleaned_query"),
    [
        # Exactly 5 digits are the first number that is too long.
        ("Bescheid 12345", "Bescheid"),
        ("Postleitzahl 10115 Berlin", "Postleitzahl Berlin"),
        # A customer number, also in groups.
        ("Kundennummer 987654321 Beitrag", "Kundennummer Beitrag"),
        ("Kundennummer 987 654 321 Beitrag", "Kundennummer Beitrag"),
        ("Kundennummer 12 34 5 Beitrag", "Kundennummer Beitrag"),
        ("Aktenzeichen 12/345-67 Widerspruch", "Aktenzeichen Widerspruch"),
        # Dates.
        ("Bescheid vom 12.03.2026 Frist", "Bescheid vom Frist"),
        ("Bescheid vom 2026-03-12 Frist", "Bescheid vom Frist"),
        ("geboren 1. 3. 1985 Kindergeld", "geboren Kindergeld"),
        ("Frist 12/03/26 Rücksendung", "Frist Rücksendung"),
        # Phone numbers.
        ("Telefon 030 1234567 Jobcenter", "Telefon Jobcenter"),
        ("Telefon 030/1234567 Jobcenter", "Telefon Jobcenter"),
        ("Telefon 030 / 123 45 67 Jobcenter", "Telefon Jobcenter"),
        # An IBAN: the letters at its start go too.
        ("IBAN DE89370400440532013000 Erstattung", "IBAN Erstattung"),
        ("IBAN DE89 3704 0044 0532 0130 00 Erstattung", "IBAN Erstattung"),
        # Letters in the same word go with the digits.
        ("Versichertennummer A123456789 Karte", "Versichertennummer Karte"),
        ("Nummer 123456XY Karte", "Nummer Karte"),
        ("Nummer Ä12345ß Karte", "Nummer Karte"),
        # An identity card number: many digits in one word, never together.
        ("Ausweis L01X00T471 verlängern", "Ausweis verlängern"),
        # Similar dashes: hyphen, non-breaking hyphen, en dash, minus.
        ("Nummer 123\u2010456 Karte", "Nummer Karte"),
        ("Nummer 123\u2011456 Karte", "Nummer Karte"),
        ("Nummer 123\u2013456 Karte", "Nummer Karte"),
        ("Nummer 123\u2212456 Karte", "Nummer Karte"),
        # Other spaces: no-break space, thin space, tab, two spaces.
        ("Nummer 123\u00a0456 Karte", "Nummer Karte"),
        ("Nummer 123\u2009456 Karte", "Nummer Karte"),
        ("Nummer 123\t456 Karte", "Nummer Karte"),
        ("Nummer 123  456 Karte", "Nummer Karte"),
        # Digits of other scripts: full-width, Bengali, Arabic, in circles.
        ("Nummer １２３４５ Karte", "Nummer Karte"),
        ("Nummer １２３ ４５６ Karte", "Nummer Karte"),
        ("নম্বর ১২৩৪৫ সনদ", "নম্বর সনদ"),
        ("Nummer ١٢٣٤٥ Karte", "Nummer Karte"),
        ("Nummer ①②③④⑤ Karte", "Nummer Karte"),
        # A short number next to a long one stays.
        ("§ 28 SGB 5, Kundennummer 123456", "§ 28 SGB 5, Kundennummer"),
    ],
)
def test_clean_queries_removes_a_long_number(
    search_query: str, cleaned_query: str
) -> None:
    allure.dynamic.story(QUERY_STORY)

    assert clean_search_queries([search_query]) == [cleaned_query]


def test_clean_queries_tidies_the_spaces() -> None:
    allure.dynamic.story(QUERY_STORY)

    assert clean_search_queries(["  Kindergeld \n\t Antrag  "]) == ["Kindergeld Antrag"]


@pytest.mark.parametrize("code_point", [0x00, 0x07, 0x7F, 0xD800, 0xDFFF], ids=hex)
def test_clean_queries_removes_characters_that_no_database_takes(
    code_point: int,
) -> None:
    allure.dynamic.story("SECURITY §15")

    # The error text of the database driver would show the whole query. And a
    # long number must not hide behind such a character.
    character = chr(code_point)
    search_queries = [f"Kindergeld{character}Antrag", f"Nummer 123{character}4567"]

    assert clean_search_queries(search_queries) == ["Kindergeld Antrag", "Nummer"]


@pytest.mark.parametrize(
    "search_query",
    ["", "   ", "123456", "§ 28", "2026", "12.03.2026.", "DE893704004405320130", "?!"],
)
def test_clean_queries_drops_a_query_without_a_letter(search_query: str) -> None:
    allure.dynamic.story(QUERY_STORY)

    assert clean_search_queries([search_query, "Kindergeld"]) == ["Kindergeld"]


def test_clean_queries_drops_repeated_queries_and_keeps_the_order() -> None:
    allure.dynamic.story(QUERY_STORY)

    # The first and the third query are the same only after the cleaning.
    cleaned_queries = clean_search_queries(
        ["Wohngeld Antrag 123456", "Kindergeld", "Wohngeld  Antrag", "Kindergeld"]
    )

    assert cleaned_queries == ["Wohngeld Antrag", "Kindergeld"]


def test_clean_queries_returns_nothing_when_nothing_is_left() -> None:
    allure.dynamic.story(QUERY_STORY)

    assert clean_search_queries([]) == []
    assert clean_search_queries(["123456", " "]) == []


def test_clean_queries_writes_no_log_line(caplog: pytest.LogCaptureFixture) -> None:
    allure.dynamic.story("RULES §8")

    with caplog.at_level(logging.DEBUG):
        clean_search_queries(["Kundennummer 123456789", ""])

    assert caplog.records == []
