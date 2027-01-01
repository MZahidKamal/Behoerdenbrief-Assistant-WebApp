"""The check that a text is exactly one plain email address."""

import re
from typing import Final

# The longest address that a mail server must accept (RFC 5321).
MAXIMUM_EMAIL_ADDRESS_LENGTH: Final = 254

# No space, comma, semicolon, colon or bracket. So a text with two addresses or
# with a name beside the address never fits.
_ADDRESS_PART: Final = r"[^\s@,;:<>()\[\]\\\"]+"
_ADDRESS_PATTERN: Final = re.compile(
    rf"{_ADDRESS_PART}@{_ADDRESS_PART}\.{_ADDRESS_PART}"
)


def is_single_email_address(text: str) -> bool:
    """Tell whether a text is one address, without a name and without a second one.

    It does not check that the address exists. The registration has the strict
    check (API_DESIGN §1.12); this one only makes sure that one email goes to
    one recipient.

    Args:
        text: The text to check.

    Returns:
        `True` for exactly one address.
    """
    return (
        len(text) <= MAXIMUM_EMAIL_ADDRESS_LENGTH
        # No control characters and no broken characters.
        and text.isprintable()
        and _ADDRESS_PATTERN.fullmatch(text) is not None
    )
