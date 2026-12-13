"""Fixed values of the `authorities` feature (API_DESIGN §3.5)."""

from enum import StrEnum


class AuthoritiesErrorCode(StrEnum):
    """The error codes of the `authorities` feature (API_DESIGN §3.5, §4.3).

    The frontend shows a translated text for each code.
    """

    # The authority is unknown or not active.
    AUTHORITY_NOT_FOUND = "authority_not_found"
