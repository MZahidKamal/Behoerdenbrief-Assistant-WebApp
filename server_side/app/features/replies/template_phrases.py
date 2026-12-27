"""Find a salutation and a closing that the template of the letter prints itself.

The template has "Sehr geehrte Damen und Herren," and "Mit freundlichen Grüßen"
with the name of the user (RAG §7.6). When the model writes them too, the letter
would have them twice.

A paragraph with any other content is never removed: in doubt a greeting stands
twice, but no sentence of the user is lost. So only words that can be a name may
stand beside the greeting: words with a capital letter, a few small words such as
"von", and the placeholders.
"""

import re
from collections.abc import Sequence
from typing import Final

from app.features.replies.constants import GermanLetterPlaceholder

_PLACEHOLDER: Final = "|".join(map(re.escape, GermanLetterPlaceholder))
# "Müller-Beispiel", "Dr." and "M.", but no word with a digit or a colon.
_CAPITAL_WORD: Final = r"[A-ZÀ-ÖØ-ÞĆČĞİŁŚŞŠŻŽ][^\W\d_]*(?:[-.'’][^\W\d_]+)*\.?"
_SMALL_WORD: Final = "(?:und|von|van|de|der|den|des|zu|zur|zum|im|in|aus|beim?)"
_NAME_WORDS: Final = rf"(?:(?:{_CAPITAL_WORD}|{_SMALL_WORD}|{_PLACEHOLDER})(?: |$))"

_SALUTATION_PART: Final = re.compile(
    "(?i:sehr geehrte[nrs]?|liebe[rs]?|werte[rs]?|guten (?:tag|morgen|abend)|hallo)"
    rf"(?: {_NAME_WORDS}{{1,12}})?"
)
_CLOSING_START: Final = re.compile(
    "(?i:(?:mit )?(?:freundliche|beste|viele|herzliche|schöne|liebe)[mn]? "
    r"(?:grüßen?|grüssen?|gruß|gruss)|hochachtungsvoll|mfg)(?=$|[ ,.!:])"
)
_NAME: Final = re.compile(f"{_NAME_WORDS}{{0,12}}")

# A name and an address can stand below the greeting.
_MAX_PARAGRAPHS_AFTER_CLOSING: Final = 3


def remove_template_phrases(paragraphs: Sequence[str]) -> tuple[str, ...]:
    """Remove a salutation at the start and a closing at the end.

    Args:
        paragraphs: The paragraphs of the body, each on one line.

    Returns:
        The paragraphs that the template does not print itself.
    """
    first_position = 0
    while first_position < len(paragraphs) and _is_salutation(
        paragraphs[first_position]
    ):
        first_position += 1
    body = tuple(paragraphs[first_position:])

    # The name of the user can stand in the same paragraph or below it.
    first_checked = max(0, len(body) - _MAX_PARAGRAPHS_AFTER_CLOSING - 1)
    for position in range(first_checked, len(body)):
        if is_closing(body[position:]):
            return body[:position]
    return body


def is_closing(paragraphs: Sequence[str]) -> bool:
    """Tell whether paragraphs are only a closing, with or without a name.

    A closing can end with a colon ("Mit freundlichen Grüßen:"). It announces
    nothing.

    Args:
        paragraphs: At least one paragraph; the closing must start the first one.

    Returns:
        Whether nothing else stands there.
    """
    match = _CLOSING_START.match(paragraphs[0])
    if match is None:
        return False
    # Only here: a later line such as "Anlagen:" is no name.
    first_name = paragraphs[0][match.end() :].lstrip(" :")
    names = (first_name, *paragraphs[1:])
    return all(_NAME.fullmatch(name.strip(" ,.!")) for name in names)


def _is_salutation(paragraph: str) -> bool:
    # "Sehr geehrte Frau Muster, sehr geehrter Herr Beispiel,"
    parts = [part.strip() for part in paragraph.rstrip(" ,.!:").split(",")]
    return all(_SALUTATION_PART.fullmatch(part) for part in parts)
