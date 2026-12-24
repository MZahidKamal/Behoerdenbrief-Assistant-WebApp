"""Field validators that request schemas of several features share."""

from pydantic_core import PydanticCustomError

from app.core.exceptions import FieldErrorCode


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
