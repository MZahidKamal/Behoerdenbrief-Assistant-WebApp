"""The path of the download endpoint.

Several modules of `core/` need this path. It has its own module, which
imports nothing of the app, so they never import each other in a circle.
"""

from typing import Final

# The path of a download is this text and then the token (API_DESIGN §1.8).
DOWNLOAD_PATH_PREFIX: Final = "/api/v1/downloads/"
