"""The counter identifier of an email for the rate limits (SECURITY §11).

Redis must never hold an email, because an email is personal data. So the
identifier is the HMAC-SHA256 of the email with the secret
`RATE_LIMIT_IP_HASH_KEY`, written as 64 hexadecimal characters, like the
identifier of an IP address (MEMORY D-181, D-191).

The hashed text starts with `email:`. So an email can never give the same
identifier as an IP address, although both use the same key.
"""

import hashlib
import hmac
from typing import Final

# Put before the email in the hashed text (MEMORY D-191).
EMAIL_IDENTIFIER_PREFIX: Final = "email:"


def build_email_identifier(lowercase_email: str, rate_limit_hash_key: bytes) -> str:
    """Build the counter identifier of one email.

    Args:
        lowercase_email: The email in lowercase, as it is stored (MEMORY
            D-174). The caller lowercases it, so `Rahim@…` and `rahim@…`
            share one counter.
        rate_limit_hash_key: The secret key from `get_rate_limit_hash_key`.

    Returns:
        64 hexadecimal characters. They never show the email.
    """
    hashed_text = f"{EMAIL_IDENTIFIER_PREFIX}{lowercase_email}".encode()
    return hmac.new(rate_limit_hash_key, hashed_text, hashlib.sha256).hexdigest()
