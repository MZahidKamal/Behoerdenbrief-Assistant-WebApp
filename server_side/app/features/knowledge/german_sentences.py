"""Finds where a sentence starts in a German text (RAG §5.1).

A full stop in an official text is often no end: "Abs. 1", "z. B.", "am 18.
Geburtstag". A wrong border would tear a rule apart, so when it is not sure,
there is no border. A missing border only makes a piece a little longer.
"""

import re
from typing import Final

MONTH_NAMES: Final = frozenset(
    {
        *("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August"),
        *("September", "Oktober", "November", "Dezember"),
    }
)

# In small letters and without the last full stop. A single letter, such as in
# "z. B.", is never the end of a sentence and is not listed.
_ABBREVIATIONS: Final = frozenset(
    {
        *("abs", "abschn", "alg", "allg", "anl", "art", "aufl", "az", "bd", "beisp"),
        *("bes", "betr", "bspw", "buchst", "bzgl", "bzw", "ca", "dgl", "dr", "ebd"),
        *("einschl", "entspr", "etc", "evtl", "ff", "gem", "ggf", "ggü", "grds"),
        *("hrsg", "inkl", "insb", "insbes", "kap", "lit", "lt", "max", "min", "mind"),
        *("mio", "mrd", "mtl", "nr", "nrn", "od", "prof", "rd", "rn", "rz", "sog"),
        *("sonst", "st", "std", "str", "tel", "tsd", "tz", "usw", "vgl", "vorl"),
        *("zit", "ziff", "zzgl", "zzt", "jan", "feb", "mär", "apr", "jun", "jul"),
        *("aug", "sep", "sept", "okt", "nov", "dez"),
    }
)

_POSSIBLE_END: Final = re.compile(r"([.!?])[\"“”»«’)\]]{0,3}\s+(?=\S)")
_WORD_BEFORE: Final = re.compile(r"[^\s(\[„“\"»«/-]*$")
_ROMAN_NUMBER: Final = re.compile(r"[IVXLC]{1,5}")
_MAX_WORD_CHARACTERS: Final = 40


def find_sentence_starts(text: str) -> list[int]:
    """Find the positions where a new sentence or line starts.

    Args:
        text: A cleaned text.

    Returns:
        The positions in their order, without the start of the text.
    """
    starts = {match.end() for match in re.finditer(r"\n\s*(?=\S)", text)}
    starts.update(
        match.end()
        for match in _POSSIBLE_END.finditer(text)
        if _is_sentence_end(text, match)
    )
    return sorted(starts)


def _is_sentence_end(text: str, match: re.Match[str]) -> bool:
    next_character = text[match.end()]
    if next_character.islower() or next_character in ",;.:)-–":
        return False
    if match[1] != ".":
        return True

    sign_position = match.start()
    text_before = text[max(sign_position - _MAX_WORD_CHARACTERS, 0) : sign_position]
    word_match = _WORD_BEFORE.search(text_before)
    word = word_match[0] if word_match is not None else ""
    if len(word) <= 1:
        # "z. B.", "d. h.", or a sign that is no word: only ")." is an end.
        return not word and text_before.endswith((")", "]", "“", "”", '"', "»", "«"))
    if word[0].isdigit():
        return _is_end_after_number(word)
    # "z.B." counts like "z. B.".
    last_part = word.rpartition(".")[2]
    return not (
        len(last_part) <= 1
        or last_part.lower() in _ABBREVIATIONS
        or _ROMAN_NUMBER.fullmatch(word) is not None
    )


def _is_end_after_number(number: str) -> bool:
    # "am 18. Geburtstag" and "am 24.12. Danach" are not sure. But the full stop
    # after "2026", "1.200", "12,50" or "65%" belongs to no number.
    if re.fullmatch(r"[\d.]+", number, re.ASCII) is None:
        return True
    last_part = number.rpartition(".")[2]
    return len(last_part) >= 4 or (len(last_part) == 3 and "." in number)
