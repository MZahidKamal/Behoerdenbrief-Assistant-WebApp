"""Compare the dates and euro amounts of a German letter with their sources.

The user may not be able to read the German letter. So a date or an amount that
stands neither in the Bengali preview nor in the letter of the authority is
invented, and the letter is refused (RAG §8.1).

The sources can write the same value in another form: "৪৫০ ইউরো" in the preview,
"450,00 EUR" in the letter. So the values are compared, not the texts.

In doubt, a text of the model is refused, and a source is read generously. A
wrong refusal costs a second try, but a wrong amount harms the user.

The tool of the reply chat uses the same readers: a sentence that replaces another one
must not lose its dates and numbers without a reason (RAG §7.8).
"""

import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

from app.features.letters.answer_checks import collapse_spaces
from app.features.letters.printed_dates import (
    CUT_OUT_SIGN,
    PrintedDate,
    cut_out_printed_dates,
    find_printed_dates,
)
from app.features.replies.bengali_dates import (
    MonthWithYear,
    cut_out_bengali_dates,
    cut_out_months_with_year,
    find_bengali_dates,
)

# No amount of a letter is longer. A longer one would only cost time.
_MAX_NUMBER_CHARACTERS: Final = 30

# "15.01.2026এর" and "450EUR": without a space, no pattern finds the number.
_BETWEEN_DIGIT_AND_LETTER: Final = re.compile(
    r"(?<=[0-9])(?=[^\W\d_])|(?<=[^\W\d_])(?=[0-9])"
)

_NUMBER_START: Final = r"(?<![0-9])(?<![0-9][.,'’])"
# "1 234,56": groups of three digits with spaces between them.
_SPACED_NUMBER: Final = r"[0-9]{1,3}(?: [0-9]{3}){1,4}(?![0-9])(?:,[0-9]+)?"
# Everything else that a reader sees as one number, also with a wrong form. Only one
# sign between two parts: with more, a hostile text would be searched for minutes.
_CLOSED_NUMBER: Final = r"[0-9]+(?:[.,'’][0-9]+)*"
_NUMBER: Final = rf"{_NUMBER_START}(?:{_SPACED_NUMBER}|{_CLOSED_NUMBER})"

# "450,- €"
_DASHES_FOR_CENTS: Final = "[.,][-–—]{1,2}"
_CURRENCY_AFTER: Final = r"(?:€|eur(?:os?)?(?![^\W\d_]))"
_CURRENCY_BEFORE: Final = r"(?<![^\W\d_])(?:€|euro?)"

# The first form comes first: in "450 Euro 2 Mal" the word belongs to 450.
_EURO_AMOUNT: Final = re.compile(
    rf"(?P<first>{_NUMBER})(?:{_DASHES_FOR_CENTS})?[ (\-‐‑]{{0,2}}{_CURRENCY_AFTER}"
    rf"|{_CURRENCY_BEFORE}[):]{{0,2}} ?(?P<last>{_NUMBER})"
)
# Both ways to read "2 450,00" in a table: one number or two.
_SOURCE_NUMBERS: Final = (
    re.compile(_NUMBER_START + _SPACED_NUMBER),
    re.compile(_NUMBER_START + _CLOSED_NUMBER),
)

# The same sign must stand between all groups.
_NUMBER_WITH_GROUPS: Final = re.compile(
    r"[0-9]{1,3}([. '’])[0-9]{3}(?:\1[0-9]{3})*(?:,[0-9]+)?"
)
_PLAIN_NUMBER: Final = re.compile(r"[0-9]+(?:,[0-9]+|\.[0-9]{1,2})?")
_GROUP_SIGNS: Final = re.compile("[. '’]")

# One reading of each number.
_ANY_NUMBER: Final = re.compile(_NUMBER)
# A date, a month with its year, a number, or the text of a number that nobody can
# read for sure.
type _Value = PrintedDate | MonthWithYear | Decimal | str


@dataclass(frozen=True, kw_only=True)
class KnownFacts:
    """The dates and numbers that a German letter may use.

    Attributes:
        years_by_day: The printed years of each month and day. `None` stands for
            a date without a year.
        numbers: Every number, with or without a currency.
    """

    years_by_day: Mapping[tuple[int, int], frozenset[int | None]] = field(repr=False)
    numbers: frozenset[Decimal] = field(repr=False)


def read_known_facts(reply_preview: str, letter_text: str | None) -> KnownFacts:
    """Read all dates and numbers of the sources.

    Args:
        reply_preview: The Bengali preview. Only here, a date can also have a
            Bengali month name.
        letter_text: The text of the letter, or `None`.

    Returns:
        The values, whatever their form was.
    """
    preview_source = prepare_text(reply_preview)
    letter_source = prepare_text(letter_text or "")

    years_by_day: dict[tuple[int, int], frozenset[int | None]] = {}
    for year, month, day in (
        *find_printed_dates(preview_source),
        *find_bengali_dates(preview_source),
        *find_printed_dates(letter_source),
    ):
        known_years = years_by_day.get((month, day), frozenset())
        years_by_day[month, day] = known_years | {year}

    numbers = {
        value
        for source_text in (preview_source, letter_source)
        for value in read_all_numbers(source_text)
        if isinstance(value, Decimal)
    }
    return KnownFacts(years_by_day=years_by_day, numbers=frozenset(numbers))


def read_all_numbers(prepared_text: str) -> set[Decimal | str]:
    """Read every number of a source, in every way in which a reader can see it.

    Args:
        prepared_text: A text from `prepare_text`.

    Returns:
        The numbers. One that nobody can read for sure, such as "1.23.4", counts as
        its text.
    """
    return {
        _read_value(match.group())
        for pattern in _SOURCE_NUMBERS
        for match in pattern.finditer(prepared_text)
    }


def has_invented_date(text: str, known_facts: KnownFacts) -> bool:
    """Find out whether a German text has a date that no source has.

    Args:
        text: One text of the German letter.
        known_facts: The values from `read_known_facts`.

    Returns:
        Whether day and month of a date are unknown, or its year is another one.
        Without a year on one of the two sides, the years are not compared.
    """
    for year, month, day in find_printed_dates(prepare_text(text)):
        known_years = known_facts.years_by_day.get((month, day), frozenset())
        is_known = bool(known_years) and (
            year is None or None in known_years or year in known_years
        )
        if not is_known:
            return True
    return False


def has_invented_amount(text: str, known_facts: KnownFacts) -> bool:
    """Find out whether a German text has an amount in euro that no source has.

    Args:
        text: One text of the German letter.
        known_facts: The values from `read_known_facts`.

    Returns:
        Whether the number of an amount is unknown. A number that nobody can
        read for sure, such as "1.23.4 €", counts as unknown.
    """
    return any(
        _read_number(match["first"] or match["last"]) not in known_facts.numbers
        for match in _EURO_AMOUNT.finditer(prepare_text(text))
    )


def find_lost_values(
    old_text: str, new_text: str, removed_values: Iterable[str]
) -> tuple[str, ...]:
    """Find the dates and numbers that a new version of a text has lost.

    A value that stands several times in the old text is there as long as the new
    one has it once. A lost word without a number is not found.

    Args:
        old_text: The old text, for example one sentence of a preview.
        new_text: The text that replaces it.
        removed_values: The values that may go, in any form.

    Returns:
        Each lost value once, with the digits 0 to 9. Empty when nothing is lost.
    """
    old_values = _read_values(old_text)
    # The sign between them keeps "60" and "150" from becoming one number.
    known_values = {
        **_read_values(new_text),
        **_read_values(CUT_OUT_SIGN.join(removed_values)),
    }
    # The new text can add the year of a date.
    known_values |= {
        (None, *value[1:]): value_text
        for value, value_text in known_values.items()
        if isinstance(value, tuple) and len(value) == 3
    }
    return tuple(
        value_text
        for value, value_text in old_values.items()
        if value not in known_values
    )


def _read_values(text: str) -> dict[_Value, str]:
    # Each value with its text.
    rest, dates = cut_out_dates(prepare_text(text))
    values: dict[_Value, str] = {date: write_date(date) for date in dates}
    for value, match in find_numbers(rest):
        values.setdefault(value, match.group())
    return values


def cut_out_dates(prepared_text: str) -> tuple[str, list[PrintedDate | MonthWithYear]]:
    """Take every date and every month with its year out of a text.

    A date leaves the text before the numbers are read, so its parts never count as
    numbers, whatever its spelling is.

    Args:
        prepared_text: A text from `prepare_text`.

    Returns:
        The rest with a sign in place of each date, then the dates.
    """
    rest, printed_dates = cut_out_printed_dates(prepared_text)
    rest, bengali_dates = cut_out_bengali_dates(rest)
    rest, months = cut_out_months_with_year(rest)
    return rest, [*printed_dates, *bengali_dates, *months]


def write_date(date: PrintedDate | MonthWithYear) -> str:
    """Write a date in the form of the preview.

    Args:
        date: Year, month and day, or a year and its month.

    Returns:
        "15.01.2027", "15.01." without a year, or "01.2027" without a day.
    """
    if len(date) == 2:
        return f"{date[1]:02d}.{date[0]}"
    year, month, day = date
    return f"{day:02d}.{month:02d}.{year or ''}"


def find_numbers(rest: str) -> Iterator[tuple[Decimal | str, re.Match[str]]]:
    """Find each number of a text once, with its place.

    Args:
        rest: A text from `cut_out_dates`.

    Yields:
        The value and its place. A number with a wrong form counts as its text.
    """
    for match in _ANY_NUMBER.finditer(rest):
        yield _read_value(match.group()), match


def prepare_text(text: str) -> str:
    """Give a text the form in which its numbers and dates can be read.

    Args:
        text: Any text.

    Returns:
        The text on one line, in NFC and in small letters. It has only the digits 0
        to 9 and a space between a digit and a letter.
    """
    # The digits of every script become 0 to 9, so "৪৫০" is 450. Invisible signs
    # inside a number would hide it.
    visible_text = "".join(
        str(unicodedata.decimal(sign)) if sign.isdecimal() else sign
        for sign in text
        if unicodedata.category(sign) != "Cf"
    )
    # Last, because an invisible sign can stand between two parts of one letter.
    normal_text = unicodedata.normalize("NFC", visible_text)
    spaced_text = _BETWEEN_DIGIT_AND_LETTER.sub(" ", normal_text)
    return collapse_spaces(spaced_text).casefold()


def _read_value(number_text: str) -> Decimal | str:
    number = _read_number(number_text)
    return number_text if number is None else number


def _read_number(number_text: str) -> Decimal | None:
    if len(number_text) > _MAX_NUMBER_CHARACTERS:
        return None
    if _NUMBER_WITH_GROUPS.fullmatch(number_text):
        number_text = _GROUP_SIGNS.sub("", number_text)
    elif not _PLAIN_NUMBER.fullmatch(number_text):
        return None
    # `Decimal`, so 450 and 450,00 are equal and no cent is lost.
    return Decimal(number_text.replace(",", "."))
