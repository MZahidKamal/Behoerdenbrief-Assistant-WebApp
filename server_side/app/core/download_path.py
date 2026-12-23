"""The path of the download endpoint, and how its token is hidden.

Several modules of `core/` need this path. It has its own module, which
imports nothing of the app, so they never import each other in a circle.
"""

import re
from typing import Final

# The path of a download is this text and then the token (API_DESIGN §1.8).
DOWNLOAD_PATH_PREFIX: Final = "/api/v1/downloads/"

MASKED_DOWNLOAD_TOKEN: Final = "***"  # noqa: S105  (a placeholder, not a password)

# The token is everything after the prefix, up to the next `/`, `?`, `#` or
# space.
_DOWNLOAD_TOKEN_PATTERN: Final = re.compile(
    rf"({re.escape(DOWNLOAD_PATH_PREFIX)})[^/?#\s]+"
)


def mask_download_token(text: str) -> str:
    """Hide the token of every download path in a text.

    A download token works like a password for one file. So it must never be
    in a log line or in the body of an error (SECURITY §15).

    Args:
        text: Any text, for example the path of a request.

    Returns:
        The same text with `***` in place of each token.
    """
    return _DOWNLOAD_TOKEN_PATTERN.sub(rf"\g<1>{MASKED_DOWNLOAD_TOKEN}", text)
