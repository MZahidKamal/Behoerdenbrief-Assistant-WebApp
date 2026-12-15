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
