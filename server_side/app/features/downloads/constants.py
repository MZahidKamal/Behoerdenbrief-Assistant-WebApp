"""Fixed values of the `downloads` feature (RULES §4.1)."""

from enum import StrEnum


class DownloadsErrorCode(StrEnum):
    """The error codes of the `downloads` feature (API_DESIGN §3.5, §4.7).

    The frontend shows a translated text for each code.
    """

    # The token is unknown, expired, used or no token at all, or its file does
    # not exist any more. The answer never says which one.
    DOWNLOAD_TOKEN_INVALID = "download_token_invalid"  # noqa: S105  (an error code)
