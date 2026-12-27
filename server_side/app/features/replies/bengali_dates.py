"""Read dates with a Bengali month name in a reply preview.

The prompt asks for DD.MM.YYYY, but the user can also bring "৫ মে ২০২৭" into the
preview. Without this module, the German letter with the correct 05.05.2027 would
be refused again and again (MEMORY D-337).

Only the check of the German letter uses it. The letters of an authority are
German, so `printed_dates.py` does not need it.
"""

import re
import unicodedata
from datetime import date
from typing import Final

from app.features.letters.printed_dates import PrintedDate

# The usual name first, then other spellings that people often write.
_MONTH_NAMES: Final = (
    ("জানুয়ারি", "জানুয়ারী", "জানুআরি"),
    ("ফেব্রুয়ারি", "ফেব্রুয়ারী", "ফেব্রুআরি"),
    ("মার্চ",),
    ("এপ্রিল", "এপ্রীল"),
    ("মে",),
    ("জুন",),
    ("জুলাই",),
    ("আগস্ট", "অগাস্ট", "আগষ্ট", "অগস্ট"),
    ("সেপ্টেম্বর", "সেপ্টেমবর"),
    ("অক্টোবর", "অক্টবর"),
    ("নভেম্বর", "নবেম্বর"),
    ("ডিসেম্বর", "ডিসেমবর"),
)
# One letter such as "য়" has two forms in Unicode, so names and text need the same.
_MONTH_BY_NAME: Final = {
    unicodedata.normalize("NFC", name): month
    for month, names in enumerate(_MONTH_NAMES, start=1)
    for name in names
}

_YEAR: Final = "(?:19|20)[0-9]{2}"
# "১লা", "২রা", "৪ঠা", "৫ই", "২১শে": the endings of a day.
_ENDING_WORD: Final = "(?:লা|রা|ঠা|ই|শে)"
_DAY_ENDING: Final = f"{_ENDING_WORD}?"
# "মের", "এপ্রিলের", "মার্চে": a longer word such as "মেয়ে" is no month.
_MONTH_ENDING: Final = "(?:ের|র|ে|তে|ই)?(?![\u0980-\u09ff])"
# In "৫ মে ২০০০ ইউরো" the last number is an amount.
_NO_YEAR_AFTER: Final = "(?![0-9]|[.,][0-9]| ?(?:€|eur|ইউরো))"
# "৫-৭ মে" and "৫ই থেকে ৭ই মে"
_RANGE_SIGN: Final = " ?(?:[-–—]|থেকে) ?"
# "দিনের" and "মাসে", but not the city "দিনাজপুর".
_UNIT_WORD: Final = f"(?:দিন|কর্মদিবস|সপ্তাহ|মাস|বছর|ঘণ্টা|ঘন্টা|মিনিট|শতাংশ|কপি){_MONTH_ENDING}"
_UNIT: Final = f"(?:€|%|eur|ইউরো|টা|টি|জন|{_UNIT_WORD})"
# In "মে ৫ ইউরো", "মে ৫টি", "মে ৩০ দিন", "মে ৫-৭ দিন" and "মে ১০:৩০" the
# number is no day.
_NO_DAY_AFTER: Final = f"(?![0-9]|[.,:][0-9]|(?:{_RANGE_SIGN}[0-9]+)? ?{_UNIT})"

_MONTH: Final = "|".join(_MONTH_BY_NAME)
_DAY_START: Final = "(?<![0-9])(?<![0-9][.,])"

# "৫ মে", also with the first day of a range before it.
_DAY_FIRST: Final = (
    rf"(?:{_DAY_START}(?P<range_start>[0-9]{{1,2}}) ?{_DAY_ENDING}{_RANGE_SIGN})?"
    rf"{_DAY_START}(?P<day>[0-9]{{1,2}})[. \-]{{0,2}}{_DAY_ENDING} ?"
    rf"(?P<month>{_MONTH}){_MONTH_ENDING}"
)
# "মে ৫". The word "গ্রামে" (in the village) also ends with these letters.
_MONTH_FIRST: Final = (
    rf"(?<![\u0980-\u09ff])(?P<leading_month>{_MONTH}) ?"
    rf"(?:(?P<leading_range_start>[0-9]{{1,2}}){_RANGE_SIGN})?"
    rf"(?P<following_day>[0-9]{{1,2}}){_NO_DAY_AFTER}(?: ?{_ENDING_WORD})?"
)
# One pattern for both, so "১০" in "৫ মে ১০টায়" is never read as a second date.
_BENGALI_DATE: Final = re.compile(
    rf"(?:(?<![0-9])(?P<year_before>{_YEAR}) সাল(?:ের|ে)?[ ,]{{1,2}})?"
    rf"(?:{_DAY_FIRST}|{_MONTH_FIRST})"
    rf"(?:[ ,]{{1,2}}(?P<year_after>{_YEAR}){_NO_YEAR_AFTER})?"
)
# Without a year, 29 February must be a real day too.
_LEAP_YEAR: Final = 2000


def find_bengali_dates(prepared_text: str) -> list[PrintedDate]:
    """Find every date with a Bengali month name.

    Args:
        prepared_text: A text in NFC, with the digits 0 to 9, without invisible
            signs, and with a space between a digit and a letter.

    Returns:
        Year, month and day of each date. The year is `None` when there is none. A
        range gives its first and its last day.
    """
    found_dates: list[PrintedDate] = []
    for match in _BENGALI_DATE.finditer(prepared_text):
        year_text = match["year_after"] or match["year_before"]
        year = int(year_text) if year_text else None
        month = _MONTH_BY_NAME[match["month"] or match["leading_month"]]
        days = [int(match["day"] or match["following_day"])]

        # "৩০-২ মে" starts in April, so its first number is no day of May.
        range_start = match["range_start"] or match["leading_range_start"]
        if range_start and int(range_start) < days[0]:
            days.insert(0, int(range_start))
        found_dates += [
            (year, month, day) for day in days if _is_real_day(year, month, day)
        ]
    return found_dates


def _is_real_day(year: int | None, month: int, day: int) -> bool:
    try:
        date(year or _LEAP_YEAR, month, day)
    except ValueError:
        return False
    return True
