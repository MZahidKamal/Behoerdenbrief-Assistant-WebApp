"""Field validators that request schemas of several features share."""

import re
import unicodedata
from typing import Final

from pydantic_core import PydanticCustomError

from app.core.exceptions import FieldErrorCode

# Only the ISO form `YYYY-MM-DD` (API_DESIGN §4.2, §4.5).
ISO_DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")

# A date, a time and a time zone (API_DESIGN §1.4). The seconds can be missing.
ISO_MOMENT_PATTERN: Final = re.compile(
    "[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}"
    r"(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:Z|[+-][0-9]{2}:[0-9]{2})"
)

# Control and format signs, single surrogates, line and paragraph separators.
_HIDDEN_CATEGORIES: Final = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})
# Some Bengali words need these two invisible signs between their letters.
_BENGALI_JOINERS: Final = "\u200c\u200d"


def require_iso_date_text(value: object) -> str:
    """Allow only a text in the form `YYYY-MM-DD` before Pydantic reads the date.

    Pydantic would also accept a number of seconds or a date with a time.

    Args:
        value: The raw value from the request.

    Returns:
        The same text, for Pydantic's own date check.

    Raises:
        PydanticCustomError: `invalid_format`: not a text in this form.
    """
    if not isinstance(value, str) or not ISO_DATE_PATTERN.fullmatch(value):
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The date must have the form YYYY-MM-DD."
        )
    return value


def refuse_null_value(value: object) -> object:
    """Refuse a sent `null`; Pydantic never checks a missing field's default.

    Args:
        value: The raw value from the request.

    Returns:
        The same value, for the field's own checks.

    Raises:
        PydanticCustomError: `invalid_format`: the value is `null`.
    """
    if value is None:
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The value must not be null."
        )
    return value


def refuse_nul_character(text: str) -> str:
    r"""Refuse a text with the NUL character (`\x00`).

    JSON allows it, but Postgres can store it neither in `text` nor in `jsonb`.
    Without this check, such a text would give `500 internal_error`.

    Args:
        text: The text from the request.

    Returns:
        The same text.

    Raises:
        PydanticCustomError: `invalid_format`: the text has a NUL character.
    """
    if "\x00" in text:
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The text must not have a NUL character."
        )
    return text


def refuse_control_characters(text: str) -> str:
    """Refuse a longer text with control characters, but allow its lines.

    Line breaks and tabs stay. Postgres cannot store the NUL character at all,
    and the other control characters only disturb a list or a log line.

    Args:
        text: The text from the request.

    Returns:
        The same text.

    Raises:
        PydanticCustomError: `invalid_format`: the text has another control
            character.
    """
    if any(
        unicodedata.category(sign) == "Cc" and sign not in "\n\r\t" for sign in text
    ):
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The text must not have control characters."
        )
    return text


def refuse_hidden_characters(text: str) -> str:
    """Refuse a name with control characters or with signs that nobody can see.

    Two names could look the same, or a line break could change a list. The two
    joiners of Bengali words are allowed, but not alone.

    Args:
        text: The trimmed name from the request.

    Returns:
        The same name.

    Raises:
        PydanticCustomError: `invalid_format`: the name has a hidden character,
            or no visible one.
    """
    categories = [
        unicodedata.category(sign) for sign in text if sign not in _BENGALI_JOINERS
    ]
    has_hidden_character = not _HIDDEN_CATEGORIES.isdisjoint(categories)
    # Letters, digits, punctuation and symbols.
    has_visible_character = any(category[0] in "LNPS" for category in categories)
    if has_hidden_character or not has_visible_character:
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The name must have only visible characters."
        )
    return text


def refuse_hidden_characters_in_address(text: str) -> str:
    """Refuse a line of a German address with any sign that nobody can see.

    The German letter prints this line. A German address needs no joiner of a
    Bengali word, so these two are refused too.

    Args:
        text: The trimmed line from the request.

    Returns:
        The same line.

    Raises:
        PydanticCustomError: `invalid_format`: the line has a hidden character,
            or no visible one.
    """
    if not set(_BENGALI_JOINERS).isdisjoint(text):
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT,
            "The address must have only visible characters.",
        )
    return refuse_hidden_characters(text)


def require_iso_moment_text(value: object) -> object:
    """Allow only a text with a date, a time and a time zone, or `null`.

    Pydantic would also accept a number of seconds, also as a text, and a date
    alone.

    Args:
        value: The raw value from the request.

    Returns:
        The same value, for Pydantic's own check of the time.

    Raises:
        PydanticCustomError: `invalid_format`: not a text in this form.
    """
    if value is not None and not (
        isinstance(value, str) and ISO_MOMENT_PATTERN.fullmatch(value)
    ):
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT,
            "The time must have the form YYYY-MM-DDThh:mm:ss with a time zone.",
        )
    return value
