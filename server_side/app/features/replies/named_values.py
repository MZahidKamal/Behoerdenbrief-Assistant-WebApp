"""Find dates and numbers of a new preview text that nobody has named (RAG §7.8).

The preview speaks in the name of the user. In a trial, the model wrote a deadline into
it that only a tool had given: the letter had another date, and the user had not asked
for a change. So each value of a new text must stand in what the model got before its
first tool call (MEMORY D-348).

The values are compared, not the texts, like in `letter_facts.py`. The sources are read
generously, because a user writes "10 january" or "10/1". A number in words, such as
"five hundred", is not read: then the model must copy the words or ask the user.

All functions are pure. No log line and no error holds a text (SECURITY §15).
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from app.features.letters.printed_dates import (
    CUT_OUT_SIGN,
    PrintedDate,
    cut_out_printed_dates,
)
from app.features.replies.bengali_dates import (
    MONTH_BY_NAME,
    NO_DAY_AFTER,
    NO_YEAR_BUT_AMOUNT,
    MonthWithYear,
    cut_out_bengali_dates,
    cut_out_months_with_year,
)
from app.features.replies.letter_facts import (
    cut_out_dates,
    find_numbers,
    prepare_text,
    read_all_numbers,
    write_date,
)

_MONTH_NUMBERS: Final[Mapping[str, int]] = MONTH_BY_NAME | {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "agost": 8,
    "sep": 9,
    "sept": 9,
    "oct": 10,
    "okt": 10,
    "nov": 11,
    "dec": 12,
    "dez": 12,
}
_LETTER: Final = "[^\\W\\d_]"
_BENGALI: Final = "[\u0980-\u09ff]"
_LATIN_NAMES: Final = "|".join(name for name in _MONTH_NUMBERS if name < "\u0980")
_BENGALI_NAMES: Final = "|".join(name for name in _MONTH_NUMBERS if name >= "\u0980")
# "march", "মার্চ" and "মার্চের", but not a longer word that only starts like this.
_MONTH_NAME: Final = (
    f"(?<!{_LETTER})(?<!{_BENGALI})(?:(?P<latin>{_LATIN_NAMES})(?!{_LETTER})"
    f"|(?P<bengali>{_BENGALI_NAMES})(?:ের|র|ে|তে|ই)?(?!{_BENGALI}))"
)
_YEAR: Final = "(?:19|20)[0-9]{2}"
_YEAR_AFTER: Final = f"(?:[ ,.]{{1,2}}(?P<year>{_YEAR}){NO_YEAR_BUT_AMOUNT})"
_NO_NUMBER_BEFORE: Final = "(?<![0-9])(?<![0-9][.,/-])"
_DAY: Final = "(?P<day>[0-9]{1,2})"
_DAY_ENDING: Final = "(?:st|nd|rd|th|of|er|tarikh|তারিখ|লা|রা|ঠা|ই|শে|এর)"

# "10 january 2027", "10th of january", "10 tarikh january"
# The 9 of "5-9 january" is a day too.
_DAY_AND_NAME: Final = (
    f"(?<![0-9])(?<![0-9][.,/]){_DAY}[ .-]{{0,2}}"
    f"(?:{_DAY_ENDING}[ .]{{1,2}}){{0,2}}{_MONTH_NAME}"
)
_DAY_BEFORE_NAME: Final = re.compile(f"{_DAY_AND_NAME}{_YEAR_AFTER}?")
_DAY_BEFORE_NAME_AND_YEAR: Final = re.compile(f"{_DAY_AND_NAME}{_YEAR_AFTER}")
# "january 10, 2027", "জানুয়ারির 10", "january er 10", but not "january 2 কপি"
_NAME_BEFORE_DAY: Final = re.compile(
    f"{_MONTH_NAME}[ .-]{{1,2}}(?:er )?{_DAY}{NO_DAY_AFTER}{_YEAR_AFTER}?"
)
# "10/1", "10.01" and "10-01-2027"
_SHORT_DATE: Final = re.compile(
    f"{_NO_NUMBER_BEFORE}{_DAY}(?:[./] ?(?P<month>[0-9]{{1,2}})"
    f"|-(?P<month_with_year>[0-9]{{1,2}})-(?P<year>{_YEAR}))"
    "(?![0-9])(?![.,/-][0-9])"
)
_ANY_NAME: Final = re.compile(_MONTH_NAME)
_ANY_YEAR: Final = re.compile(f"(?<![0-9]){_YEAR}(?![0-9])")

_LARGEST_SMALL_NUMBER: Final = 9
_CONTEXT_CHARACTERS: Final = 40
# "5 €", "5-7 ইউরো", "5 হাজার", "5%": a small number that says a lot.
_AMOUNT_WORD: Final = (
    f"(?:€|%|(?:euros?|eur|cents?|prozent|percent|tausend|thousand)(?!{_LETTER})"
    "|ইউরো|টাকা|সেন্ট|শতাংশ|পার্সেন্ট|শত|শো|হাজার|লাখ|লক্ষ|কোটি)"
)
_AMOUNT_AFTER: Final = re.compile(
    "(?:[.,][-–—]{1,2})?(?: ?(?:[-–—/]|থেকে|বা|ও) ?[0-9]+(?:[.,][0-9]+)*)?"
    f"[ (-]{{0,2}}{_AMOUNT_WORD}"
)
_AMOUNT_BEFORE: Final = re.compile("(?:€|euro?|ইউরো)[ :)]{0,3}$")
# "5 তারিখে" and "5 ই" are the day of a date.
_DAY_WORD_AFTER: Final = re.compile(f" ?(?:তারিখ|(?:লা|রা|ঠা|ই|শে)(?!{_BENGALI}))")
_DAY_WORD_BEFORE: Final = re.compile("তারিখ[ :]{0,2}$")


# `repr=False`: the values are data of the user (SECURITY §15).
@dataclass(frozen=True, kw_only=True, repr=False)
class NamedValues:
    """Every date and number of the sources.

    Attributes:
        dates: The complete dates, and with the year `None` those without a year.
        months: Each month with its year.
        lone_months: Each month that stands without its year, such as the first one of
            "September bis November 2026".
        years: Every year, wherever it stands.
        numbers: Every number. One with a wrong form is a text.
    """

    dates: frozenset[PrintedDate]
    months: frozenset[MonthWithYear]
    lone_months: frozenset[int]
    years: frozenset[int]
    numbers: frozenset[Decimal | str]


def read_named_values(source_texts: Iterable[str]) -> NamedValues:
    """Read all values of the texts that may be a source of the preview.

    Args:
        source_texts: The texts. The output of a tool is never one of them.

    Returns:
        The values, whatever their spelling was.
    """
    dates: set[PrintedDate] = set()
    months: set[MonthWithYear] = set()
    lone_months: set[int] = set()
    years: set[int] = set()
    numbers: set[Decimal | str] = set()
    # One by one, so the end of a text and the start of the next one are no number.
    for source_text in source_texts:
        prepared_text = prepare_text(source_text)
        years |= {int(year) for year in _ANY_YEAR.findall(prepared_text)}
        rest, found_dates = cut_out_dates(prepared_text)
        # Without the dates: the 15 of "15.01.2027" does not allow "15 €".
        numbers |= read_all_numbers(rest)
        for pattern in (_DAY_BEFORE_NAME, _NAME_BEFORE_DAY, _SHORT_DATE):
            rest, spoken_dates = _cut_out_spoken_dates(rest, pattern)
            found_dates += spoken_dates
        # In "10th of january 2027", the month and its year are cut out already.
        found_dates += _cut_out_spoken_dates(prepared_text, _DAY_BEFORE_NAME)[1]
        for found_date in found_dates:
            if len(found_date) == 2:
                months.add(found_date)
            else:
                dates.add(found_date)
        lone_months |= {_read_month_name(match) for match in _ANY_NAME.finditer(rest)}

    # "15.01.27" has a year too, and a complete date has a month.
    years |= {year for year, *_ in dates if year is not None}
    months |= {(year, month) for year, month, _ in dates if year is not None}
    lone_months |= {month for year, month, _ in dates if year is None}
    # "Zimmer 3.12." looks like a date without a year.
    numbers |= {
        Decimal(f"{day}.{month:02d}") for year, month, day in dates if year is None
    }
    return NamedValues(
        dates=frozenset(dates),
        months=frozenset(months),
        lone_months=frozenset(lone_months),
        years=frozenset(years),
        numbers=frozenset(numbers),
    )


def find_unnamed_values(new_text: str, named_values: NamedValues) -> tuple[str, ...]:
    """Find the dates and numbers of a new text that no source has.

    A whole number from 1 to 9 needs no source, such as "2 copies", when it is no
    amount, no percentage and no part of a date.

    Args:
        new_text: One new sentence, attachment or question.
        named_values: The values of the sources.

    Returns:
        Each unknown value once, with the digits 0 to 9. Empty when all are named.
    """
    rest, dates = _cut_out_new_dates(prepare_text(new_text))
    unnamed_values = [
        write_date(date) for date in dates if not _is_named_date(date, named_values)
    ]
    named_days = {day for *_, day in named_values.dates}
    for value, match in find_numbers(rest):
        if value in named_values.numbers:
            continue
        before = rest[max(0, match.start() - _CONTEXT_CHARACTERS) : match.start()]
        after = rest[match.end() : match.end() + _CONTEXT_CHARACTERS]
        if _DAY_WORD_AFTER.match(after) or _DAY_WORD_BEFORE.search(before):
            is_allowed = value in named_days
        else:
            is_allowed = (
                _is_small_number(value) or value in named_values.years
            ) and not (_AMOUNT_AFTER.match(after) or _AMOUNT_BEFORE.search(before))
        if not is_allowed:
            unnamed_values.append(match.group())
    return tuple(dict.fromkeys(unnamed_values))


def _cut_out_new_dates(
    prepared_text: str,
) -> tuple[str, list[PrintedDate | MonthWithYear]]:
    # The day beside a month name comes before the month with its year. The other way
    # round, the 8 of "8 january 2027" stays alone and passes as a small number.
    rest, dates = _cut_out_spoken_dates(prepared_text, _DAY_BEFORE_NAME_AND_YEAR)
    rest, printed_dates = cut_out_printed_dates(rest)
    rest, bengali_dates = cut_out_bengali_dates(rest)
    rest, days_before_name = _cut_out_spoken_dates(rest, _DAY_BEFORE_NAME)
    rest, days_after_name = _cut_out_spoken_dates(rest, _NAME_BEFORE_DAY)
    rest, months = cut_out_months_with_year(rest)
    return rest, [
        *dates,
        *printed_dates,
        *bengali_dates,
        *days_before_name,
        *days_after_name,
        *months,
    ]


def _is_named_date(
    date: PrintedDate | MonthWithYear, named_values: NamedValues
) -> bool:
    if len(date) == 2:
        year, month = date
        return date in named_values.months or (
            month in named_values.lone_months and year in named_values.years
        )
    date_year, month, day = date
    if date_year is None:
        return any(
            (month, day) == (named_month, named_day)
            for _, named_month, named_day in named_values.dates
        )
    return date in named_values.dates or (
        (None, month, day) in named_values.dates and date_year in named_values.years
    )


def _is_small_number(value: Decimal | str) -> bool:
    return (
        isinstance(value, Decimal)
        and 1 <= value <= _LARGEST_SMALL_NUMBER
        and value == value.to_integral_value()
    )


def _cut_out_spoken_dates(
    text: str, pattern: re.Pattern[str]
) -> tuple[str, list[PrintedDate]]:
    dates: list[PrintedDate] = []

    def cut_out(match: re.Match[str]) -> str:
        parts = match.groupdict()
        month_text = parts.get("month") or parts.get("month_with_year")
        month = int(month_text) if month_text else _read_month_name(match)
        day = int(parts["day"])
        if not (1 <= month <= 12 and 1 <= day <= 31):
            return match.group()
        dates.append((int(parts["year"]) if parts["year"] else None, month, day))
        return CUT_OUT_SIGN

    return pattern.sub(cut_out, text), dates


def _read_month_name(match: re.Match[str]) -> int:
    return _MONTH_NUMBERS[match["latin"] or match["bengali"]]
