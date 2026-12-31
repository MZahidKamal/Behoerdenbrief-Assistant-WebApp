"""Checks of model answers that more than one step of a letter needs (RAG §8.1).

The steps are the letter reading, the translation, the recognition of the
authority and the explanation. Each step has its own module; here is only what
at least two of them share.

All functions are pure. No log line holds a text of the letter (SECURITY §15).
"""

import logging
import re
import unicodedata
from collections.abc import Sequence
from datetime import date
from typing import Final
from uuid import UUID

from email_validator import EmailNotValidError, validate_email

from app.features.letters.constants import (
    EARLIEST_LETTER_DATE,
    LATEST_LETTER_DATE,
    MAX_DEADLINE_QUOTE_CHARACTERS,
    MAX_HEADER_EMAIL_CHARACTERS,
    MIN_BENGALI_LETTER_PERCENT,
)
from app.features.letters.letter_text_comparison import (
    PreparedLetterText,
    is_quote_in_letter_text,
)
from app.features.letters.printed_dates import is_date_in_quote
from app.features.letters.schemas import DeadlineAnswer, LetterHeaderDeadline

# Only the digits 0 to 9, because `\d` also finds digits of other scripts.
_ISO_DATE: Final = re.compile("[0-9]{4}-[0-9]{2}-[0-9]{2}")

# Python also reads other forms as a UUID, for example without hyphens. Our
# tools and blocks print only this form, so another one was not copied.
_PRINTED_ID: Final = re.compile("[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")

_FIRST_BENGALI_SIGN: Final = "\u0980"
_LAST_BENGALI_SIGN: Final = "\u09ff"
# Unicode keeps these two in the block of another Indian script.
_BENGALI_SENTENCE_ENDS: Final = "\u0964\u0965"

logger = logging.getLogger(__name__)


def read_answer_date(date_text: str | None) -> date | None:
    """Read a date that a model wrote as `YYYY-MM-DD`.

    Args:
        date_text: The text of the answer.

    Returns:
        The date, or `None` when it does not exist or is not from 2000-01-01 to
        2100-12-31.
    """
    text = (date_text or "").strip()
    if _ISO_DATE.fullmatch(text) is None:
        return None
    try:
        parsed_date = date.fromisoformat(text)
    except ValueError:
        return None
    is_possible = EARLIEST_LETTER_DATE <= parsed_date <= LATEST_LETTER_DATE
    return parsed_date if is_possible else None


def read_answer_id(id_text: str) -> UUID | None:
    """Read an id that a model copied from a tool result or from a block.

    Args:
        id_text: The text of the answer. Capital letters are allowed.

    Returns:
        The id, or `None` when the text is no UUID in its normal form.
    """
    text = id_text.strip().lower()
    return UUID(text) if _PRINTED_ID.fullmatch(text) else None


def check_deadline(
    answer: DeadlineAnswer, letter_date: date | None, letter_text: PreparedLetterText
) -> LetterHeaderDeadline | None:
    """Keep a deadline only when the letter proves it.

    A wrong deadline is worse than a missing one, because the user trusts it.

    Args:
        answer: The date and the quote of the model.
        letter_date: The date of the letter, when it is known.
        letter_text: The text of all pages, from `prepare_letter_text`.

    Returns:
        The deadline, or `None` when it is dropped: the date is not real or
        lies before the letter, or the quote is too long, prints another date
        or does not stand in the letter.
    """
    deadline_date = read_answer_date(answer.date)
    quote = collapse_spaces(answer.quote)
    # The search is the slow check, so it comes last. A too long quote never
    # reaches it.
    if (
        deadline_date is None
        or (letter_date is not None and deadline_date < letter_date)
        or len(quote) > MAX_DEADLINE_QUOTE_CHARACTERS
        or not is_date_in_quote(deadline_date, answer.quote or "", letter_date)
        or not is_quote_in_letter_text(answer.quote or "", letter_text)
    ):
        return None
    return LetterHeaderDeadline(date=deadline_date, quote=quote)


def has_enough_bengali(text: str) -> bool:
    """Find out whether a text is written in Bengali, and not only in German.

    Only letters count. The vowel signs and joiners of Bengali are no letters,
    and digits belong to no language.

    Args:
        text: The text for the user, without the marked reference numbers.

    Returns:
        Whether at least 20 percent of the letters are Bengali. A text without
        any letter is not.
    """
    letters = [sign for sign in text if sign.isalpha()]
    bengali_letter_count = sum(
        _FIRST_BENGALI_SIGN <= letter <= _LAST_BENGALI_SIGN for letter in letters
    )
    # Whole numbers, so exactly 20 percent is always enough.
    return bool(letters) and (
        bengali_letter_count * 100 >= MIN_BENGALI_LETTER_PERCENT * len(letters)
    )


def has_bengali_sign(text: str) -> bool:
    """Find out whether a text has any Bengali sign, for a text that is German.

    Args:
        text: Any text of an answer.

    Returns:
        Whether there is a letter, a digit, a vowel sign or another sign of the
        Bengali script. The two signs for the end of a Bengali sentence count too.
    """
    return any(
        _FIRST_BENGALI_SIGN <= sign <= _LAST_BENGALI_SIGN
        or sign in _BENGALI_SENTENCE_ENDS
        for sign in text
    )


def keep_known_ids(
    named_ids: Sequence[str], known_ids: Sequence[UUID]
) -> tuple[UUID, ...]:
    """Keep only the ids that the model really got.

    Args:
        named_ids: The ids as the model wrote them.
        known_ids: The ids of the knowledge blocks and of the search results, in
            the order in which the model got them.

    Returns:
        The known ones, each once, in the order of `known_ids`. So the best
        source stands first.
    """
    read_ids = {read_answer_id(named_id) for named_id in named_ids}
    return tuple(
        known_id for known_id in dict.fromkeys(known_ids) if known_id in read_ids
    )


def has_visible_text(text: str) -> bool:
    """Find out whether a user would see anything of a text.

    Args:
        text: Any text of an answer.

    Returns:
        Whether it has more than spaces, line breaks and invisible signs, such
        as a joiner that stands alone.
    """
    return any(
        not sign.isspace() and unicodedata.category(sign) != "Cf" for sign in text
    )


def is_email_address(text: str) -> bool:
    """Find out whether a text is one email address.

    The AI and the user have the same check. So the user can always save the
    address of the AI again.

    Args:
        text: The trimmed text.

    Returns:
        Whether the form is right. Nobody asks whether the address exists.
    """
    try:
        validate_email(text, check_deliverability=False, allow_smtputf8=False)
    except EmailNotValidError:
        return False
    return len(text) <= MAX_HEADER_EMAIL_CHARACTERS


def collapse_spaces(text: str | None) -> str:
    """Write a text on one line with single spaces.

    Args:
        text: The text of the answer, or `None`.

    Returns:
        The text; empty for `None`.
    """
    return " ".join((text or "").split())


def tidy_line(text: str | None, max_characters: int, field_name: str) -> str | None:
    """Write a text on one line and cut it at its limit.

    Args:
        text: The text of the answer, or `None`.
        max_characters: The limit of the field.
        field_name: The name for the log line.

    Returns:
        The text, or `None` when nothing is left that a user could see.
    """
    line = cut_text(collapse_spaces(text), max_characters, field_name)
    return line if has_visible_text(line) else None


def cut_text(text: str, max_characters: int, field_name: str) -> str:
    """Cut a too long text at the end of a word, with one log line.

    A text without any space is cut hard.

    Args:
        text: The text of the answer.
        max_characters: The limit of the field.
        field_name: The name for the log line.

    Returns:
        The text with at most this number of characters.
    """
    if len(text) <= max_characters:
        return text
    short_text = text[:max_characters]
    if not text[max_characters].isspace():
        word_ends = [match.start() for match in re.finditer(r"\s", short_text)]
        if word_ends:
            short_text = short_text[: word_ends[-1]]
    short_text = short_text.rstrip()
    log_shorter_field(field_name, len(text), len(short_text))
    return short_text


def log_shorter_field(field_name: str, original_length: int, kept_length: int) -> None:
    """Log that a field was cut or dropped.

    Only the name and the lengths, never the text (RAG §8.1).

    Args:
        field_name: The name of the field in the answer.
        original_length: The number of characters before.
        kept_length: The number of characters after; 0 for a dropped value.
    """
    logger.warning(
        "A field of a letter was too long or not valid.",
        extra={
            "field_name": field_name,
            "original_length": original_length,
            "kept_length": kept_length,
        },
    )
