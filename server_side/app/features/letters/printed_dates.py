"""Read the dates that are printed in a quote of a letter (RAG §8.1).

A model can copy the right words and still give a wrong date. So the date of a
deadline must be one of the dates in its quote. When it is not clear whether a
number is a year, it counts as a year. So in doubt the deadline is dropped, and
the user is asked to check the letter.
"""

import re
import unicodedata
from collections.abc import Iterable
from datetime import date
from typing import Final

# Year, month and day. The year is None when the letter prints no year. Nobody
# checks here that the day exists, because it is only compared with a real date.
type PrintedDate = tuple[int | None, int, int]

_MONTH_NUMBERS: Final = {
    "januar": 1,
    "jänner": 1,
    "jan": 1,
    "jän": 1,
    "februar": 2,
    "feber": 2,
    "febr": 2,
    "feb": 2,
    "märz": 3,
    "maerz": 3,
    "mär": 3,
    "mrz": 3,
    "april": 4,
    "apr": 4,
    "mai": 5,
    "juni": 6,
    "jun": 6,
    "juli": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "oktober": 10,
    "okt": 10,
    "november": 11,
    "nov": 11,
    "dezember": 12,
    "dez": 12,
}

# Stands in place of a date that was cut out. It keeps the numbers beside it apart.
CUT_OUT_SIGN: Final = " ; "

# How a line break after a hyphen looks in the prepared quote.
_LINE_END_HYPHEN: Final = "- "
_HYPHEN_BEFORE_SPACE: Final = re.compile("[-\u2010\u2011\u00ad]\\s+")
_OTHER_HYPHENS: Final = re.compile("[\u2010\u2011]")

_DAY: Final = "(?P<day>0?[1-9]|[12][0-9]|3[01])"
_MONTH: Final = "(?P<month>0?[1-9]|1[0-2])"
_MONTH_NAME: Final = "(?P<month_name>{})".format(
    "|".join(f"(?:{_LINE_END_HYPHEN})?".join(name) for name in _MONTH_NUMBERS)
)
# "15.01. 10 Uhr", "15.01. 10:30" and "15.01. 50 Euro" have no year.
_YEAR: Final = r"(?P<year>[0-9]{4}|[0-9]{2})(?!\w)(?![.,:]\d)(?! ?(?:uhr|eur|€))"
# The date is not a part of a longer number, such as "7.15.01.2026".
_NO_NUMBER_BEFORE: Final = r"(?<!\w)(?<!\d\.)"
_YEAR_OR_NO_DIGIT: Final = rf"(?: ?{_YEAR}|(?!\d))"

_DATE_PATTERNS: Final = (
    # 15.01.2026, 15. 1. 26 and 15.01.
    re.compile(rf"{_NO_NUMBER_BEFORE}{_DAY}\. ?{_MONTH}\.{_YEAR_OR_NO_DIGIT}"),
    # 15. Januar 2026, 15 Jan. 26 and 15. Januar
    re.compile(
        rf"{_NO_NUMBER_BEFORE}{_DAY}\.? ?{_MONTH_NAME}(?![^\W\d_])\.?"
        rf"{_YEAR_OR_NO_DIGIT}"
    ),
    # 15/01/2026
    re.compile(rf"(?<!\w)(?<!\d/){_DAY}/{_MONTH}/{_YEAR}(?!/\d)"),
    # 2026-01-15, and not a part of a number such as "KD-2026-01-15-7"
    re.compile(
        r"(?<!\w)(?<!\w-)(?P<year>[0-9]{4})- ?(?P<month>[0-9]{2})- ?(?P<day>[0-9]{2})"
        r"(?!\w)(?!-\w)"
    ),
)


def is_date_in_quote(deadline_date: date, quote: str, letter_date: date | None) -> bool:
    """Find out whether a quote prints exactly the date of a deadline.

    Args:
        deadline_date: The date that the model gave.
        quote: The words of the letter that the model copied.
        letter_date: The date of the letter. When the quote prints no year, the
            deadline must be less than 12 months after it.

    Returns:
        Whether one of the dates in the quote is this date. A quote without a
        readable date proves nothing.
    """
    return is_printed_date(deadline_date, find_printed_dates(quote), letter_date)


def is_printed_date(
    wanted_date: date, printed_dates: Iterable[PrintedDate], letter_date: date | None
) -> bool:
    """Find out whether a date is one of the printed dates.

    Args:
        wanted_date: The date that the model gave.
        printed_dates: The dates from `find_printed_dates`.
        letter_date: The date of the letter. The wanted date must be less than
            12 months after it when the letter prints no year.

    Returns:
        Whether one of the printed dates is this date.
    """
    return any(
        _is_same_date(printed_date, wanted_date, letter_date)
        for printed_date in printed_dates
    )


def find_printed_dates(quote: str) -> list[PrintedDate]:
    """Read all dates in a quote.

    Args:
        quote: The words of the letter, with any spaces and line breaks.

    Returns:
        Year, month and day of each date. The year is None when there is none.
    """
    text = _prepare_quote(quote)
    return [
        _read_match(match)
        for pattern in _DATE_PATTERNS
        for match in pattern.finditer(text)
    ]


def cut_out_printed_dates(text: str) -> tuple[str, list[PrintedDate]]:
    """Read all dates of a text and take them out of it.

    Args:
        text: Any text.

    Returns:
        The text on one line and in small letters, with a sign in place of each
        date, so its parts are no numbers any more. Then the dates.
    """
    rest = _prepare_quote(text)
    dates: list[PrintedDate] = []
    for pattern in _DATE_PATTERNS:
        dates += [_read_match(match) for match in pattern.finditer(rest)]
        rest = pattern.sub(CUT_OUT_SIGN, rest)
    return rest, dates


def _is_same_date(
    printed_date: PrintedDate, deadline_date: date, letter_date: date | None
) -> bool:
    year, month, day = printed_date
    if (month, day) != (deadline_date.month, deadline_date.day):
        return False
    if year is not None:
        return year == deadline_date.year
    # Compared as numbers, because 29 February has no day one year later.
    return letter_date is None or (
        (deadline_date.year, month, day)
        < (letter_date.year + 1, letter_date.month, letter_date.day)
    )


def _prepare_quote(quote: str) -> str:
    text = _HYPHEN_BEFORE_SPACE.sub(_LINE_END_HYPHEN, quote)
    text = _OTHER_HYPHENS.sub("-", text)
    # Invisible signs, such as a soft hyphen inside a word.
    text = "".join(sign for sign in text if unicodedata.category(sign) != "Cf")
    # Small letters here and not in the patterns: a pattern that ignores capital
    # letters also accepts foreign letters that are no key of the month names.
    return " ".join(unicodedata.normalize("NFC", text).split()).casefold()


def _read_match(match: re.Match[str]) -> PrintedDate:
    parts = match.groupdict()
    month_name = parts.get("month_name")
    month = (
        _MONTH_NUMBERS[month_name.replace(_LINE_END_HYPHEN, "")]
        if month_name
        else int(parts["month"])
    )
    year_text = parts["year"]
    if year_text is None:
        return None, month, int(parts["day"])
    # A year with two digits is always in this century.
    year = int(year_text) + (2000 if len(year_text) == 2 else 0)
    return year, month, int(parts["day"])
