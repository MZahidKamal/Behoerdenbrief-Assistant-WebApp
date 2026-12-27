"""Fixed values of the `mcp_access` feature (SECURITY §10a.2)."""

import re
from datetime import UTC, datetime, timedelta
from typing import Final

MCP_ACCESS_TOKEN_RANDOM_BYTES: Final = 32

# The form of `secrets.token_urlsafe(32)`. A text in another form is refused
# before any hash and any query.
MCP_ACCESS_TOKEN_FORM: Final = re.compile("[A-Za-z0-9_-]{43}")

# The first characters help an admin to tell two tokens apart (DATA_MODEL §3.11).
MCP_ACCESS_TOKEN_PREFIX_CHARACTERS: Final = 8

# A client can send 30 requests per minute. So the last use is written at most
# once in this time, and not on every request.
LAST_USE_WRITE_INTERVAL: Final = timedelta(minutes=1)

# The limits of API_DESIGN §1.12.
PARTNER_NAME_MAX_CHARACTERS: Final = 100
LATEST_EXPIRY: Final = datetime(2100, 12, 31, 23, 59, 59, tzinfo=UTC)
