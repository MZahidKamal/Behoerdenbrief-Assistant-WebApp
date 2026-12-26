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
_DAY_ENDING: Final = "(?:লা|রা|ঠা|ই|শে)?"
# "মের", "এপ্রিলের", "মার্চে": a longer word such as "মেয়ে" is no month.
_MONTH_ENDING: Final = "(?:ের|র|ে|তে|ই)?(?![\u0980-\u09ff])"
# In "৫ মে ২০০০ ইউরো" the last number is an amount.
_NO_YEAR_AFTER: Final = "(?![0-9]|[.,][0-9]| ?(?:€|eur|ইউরো))"

_BENGALI_DATE: Final = re.compile(
    rf"(?:(?<![0-9])(?P<year_before>{_YEAR}) সাল(?:ের|ে)?[ ,]{{1,2}})?"
    r"(?<![0-9])(?<![0-9][.,])(?P<day>[0-9]{1,2})"
    rf"[. \-]{{0,2}}{_DAY_ENDING} ?"
    rf"(?P<month>{'|'.join(_MONTH_BY_NAME)}){_MONTH_ENDING}"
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
        Year, month and day of each date. The year is `None` when there is none.
    """
    found_dates: list[PrintedDate] = []
    for match in _BENGALI_DATE.finditer(prepared_text):
        year_text = match["year_after"] or match["year_before"]
        year = int(year_text) if year_text else None
        month, day = _MONTH_BY_NAME[match["month"]], int(match["day"])
        try:
            date(year or _LEAP_YEAR, month, day)
        except ValueError:
            continue
        found_dates.append((year, month, day))
    return found_dates
