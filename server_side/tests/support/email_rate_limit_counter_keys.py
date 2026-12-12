"""The expected Redis key of a per-email rate limit counter, for tests.

It builds the key itself, without the app helper, so a wrong prefix, key or
hash in the app fails on the test's own assertion (MEMORY D-180, D-191).
"""

import hashlib
import hmac
from datetime import datetime

from app.core.rate_limit import RateLimit


def build_expected_email_counter_key(
    rate_limit: RateLimit,
    lowercase_email: str,
    rate_limit_hash_key: bytes,
    now: datetime,
) -> str:
    """Build the counter key that the app should use for one email.

    Args:
        rate_limit: The group; its name and window are part of the key.
        lowercase_email: The email in lowercase (MEMORY D-174).
        rate_limit_hash_key: The HMAC key of the test.
        now: The time of the request.

    Returns:
        `rate_limit:<group name>:<window number>:<HMAC-SHA256 in hex>`.
    """
    identifier = hmac.new(
        rate_limit_hash_key, f"email:{lowercase_email}".encode(), hashlib.sha256
    ).hexdigest()
    window_number = int(now.timestamp() // rate_limit.window_seconds)
    return f"rate_limit:{rate_limit.name}:{window_number}:{identifier}"
