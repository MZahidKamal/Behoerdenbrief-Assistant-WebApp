"""Reads the header `Retry-After` in the answer of an outside service."""

from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Final

# A longer wait is not sensible: our messages would be too late anyway.
MAXIMUM_RETRY_AFTER: Final = timedelta(days=1)
_MAXIMUM_TEXT_LENGTH: Final = 40


def read_retry_after(text: str, now: datetime) -> timedelta | None:
    """Read how long the service asks us to wait.

    The header is a number of seconds or a date (RFC 9110).

    Args:
        text: The value of the header. Empty when it is missing.
        now: The current time, to turn a date into a waiting time.

    Returns:
        The waiting time. `None` for a wrong value, a past date and a wait of
        more than one day.
    """
    if len(text) > _MAXIMUM_TEXT_LENGTH:
        return None
    if text.isascii() and text.isdigit():
        seconds = int(text)
        if seconds > MAXIMUM_RETRY_AFTER.total_seconds():
            return None
        retry_after = timedelta(seconds=seconds)
    else:
        try:
            retry_at = parsedate_to_datetime(text)
        except ValueError:
            return None
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        retry_after = retry_at - now
    return retry_after if timedelta(0) < retry_after <= MAXIMUM_RETRY_AFTER else None
