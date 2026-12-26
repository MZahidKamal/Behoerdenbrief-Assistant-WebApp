"""Check that a quote or a number really stands in the text of a letter (RAG §8.1).

A model can invent a deadline or a number. So we keep only what we find in the
letter. The comparison allows other spaces and line breaks, and nothing else:
letters, digits and signs must be the same.

A match may not cut a number in two. "3.12.2026" does not stand in
"13.12.2026", and "12345" does not stand in "123456789".
"""

import re
import unicodedata
from typing import Final, NewType

# Its own type, so nobody searches a quote in the text as it is stored.
PreparedLetterText = NewType("PreparedLetterText", str)

# Stands for a hyphen at the end of a line. The texts are cleaned before, so no
# letter has this character itself.
_LINE_END_HYPHEN: Final = "\0"

_HYPHEN_AT_LINE_END: Final = re.compile("[-\u2010\u00ad][^\\S\n]*\n\\s*")
_SPACES: Final = re.compile(r"\s+")


def prepare_letter_text(letter_text: str) -> PreparedLetterText:
    """Bring the text of a letter into the form for the search of quotes.

    This reads every sign of the letter, so it is done once and not again for
    each quote. An answer can have thousands of deadlines.

    Args:
        letter_text: The text of all pages.

    Returns:
        The text for `is_quote_in_letter_text`.
    """
    return PreparedLetterText(_normalise(letter_text))


def is_quote_in_letter_text(quote: str, letter_text: PreparedLetterText) -> bool:
    """Find out whether a quote stands in the letter.

    Spaces and line breaks count as one space. A word that the letter splits
    with a hyphen at the end of a line can stand whole in the quote.

    Args:
        quote: The words that the model copied from the letter.
        letter_text: The text of all pages, from `prepare_letter_text`.

    Returns:
        Whether the letter has these words. A quote without a letter or a digit
        is never found.
    """
    normal_quote = _normalise(quote).strip()
    if not _has_letter_or_digit(normal_quote):
        return False
    pattern = _build_quote_pattern(normal_quote)
    # Only digits: a part of a word changes no date, but a part of a number does.
    before = r"(?<!\d)" if normal_quote[0].isdigit() else ""
    after = r"(?!\d)" if normal_quote[-1].isdigit() else ""
    return re.search(before + pattern + after, letter_text) is not None


def is_number_in_letter_text(number: str, letter_text: str) -> bool:
    """Find out whether a reference number stands in the letter.

    The comparison leaves out all spaces, because a letter often prints a
    number in groups.

    Args:
        number: The number as the model wrote it. It can have letters.
        letter_text: The text of all pages.

    Returns:
        Whether the letter has this number, and not only a longer one around
        it. A number without a letter or a digit is never found.
    """
    signs = remove_spaces(unicodedata.normalize("NFC", number))
    if not _has_letter_or_digit(signs):
        return False
    pattern = r"\s*".join(re.escape(sign) for sign in signs)
    before = f"(?<!{_find_same_kind(signs[0])})" if signs[0].isalnum() else ""
    after = f"(?!{_find_same_kind(signs[-1])})" if signs[-1].isalnum() else ""
    normal_text = unicodedata.normalize("NFC", letter_text)
    return re.search(before + pattern + after, normal_text) is not None


def remove_spaces(text: str) -> str:
    """Remove every space and line break.

    Args:
        text: Any text, for example a number that is printed in groups.

    Returns:
        The text without them.
    """
    return _SPACES.sub("", text)


def normalise_quote(quote: str) -> str:
    """Bring a quote into one form, so two equal quotes can be found.

    Args:
        quote: The words that the model copied from the letter.

    Returns:
        The quote with single spaces, without a hyphen at a line end.
    """
    return _normalise(quote).replace(_LINE_END_HYPHEN, "").strip()


def _normalise(text: str) -> str:
    text = _HYPHEN_AT_LINE_END.sub(_LINE_END_HYPHEN, text)
    # Invisible signs, such as a soft hyphen inside a word.
    text = "".join(sign for sign in text if unicodedata.category(sign) != "Cf")
    return _SPACES.sub(" ", unicodedata.normalize("NFC", text))


def _has_letter_or_digit(text: str) -> bool:
    return any(sign.isalnum() for sign in text)


def _find_same_kind(sign: str) -> str:
    # The class of signs that would make a number longer: digits after a digit,
    # letters after a letter.
    return r"\d" if sign.isdigit() else r"[^\W\d_]"


def _build_quote_pattern(quote: str) -> str:
    parts: list[str] = []
    position = 0
    while position < len(quote):
        sign = quote[position]
        next_sign = quote[position + 1 : position + 2]
        is_before_letter = sign.isalpha() and next_sign.isalpha()
        if sign == _LINE_END_HYPHEN:
            # The quote kept the hyphen of the line end, and the text did not
            # have to.
            is_between_letters = (
                quote[position - 1 : position].isalpha() and next_sign.isalpha()
            )
            parts.append(f"(?:{sign}|- ?)" + ("?" if is_between_letters else ""))
        elif sign == "-" and next_sign == " ":
            # The model wrote a space for the line break after the hyphen.
            parts.append(f"(?:{_LINE_END_HYPHEN}|- )")
            position += 1
        elif sign == "-":
            parts.append(f"(?:{_LINE_END_HYPHEN}|-)")
        else:
            # Inside a word, the letter may have a hyphen and a line break.
            optional_hyphen = f"{_LINE_END_HYPHEN}?" if is_before_letter else ""
            parts.append(re.escape(sign) + optional_hyphen)
        position += 1
    return "".join(parts)
