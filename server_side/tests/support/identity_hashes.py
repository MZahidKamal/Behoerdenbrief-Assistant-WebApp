"""The expected identity hash, built without the app's helper (MEMORY D-178).

The format is the one of `build_identity_hash` (SECURITY §5.4): the
normalised parts joined with `|`, UTF-8, HMAC-SHA256 as lowercase hex.
"""

import hashlib
import hmac


def build_expected_identity_hash(
    normalised_first_name: str,
    normalised_last_name: str,
    normalised_date_of_birth: str,
    identity_hash_key: bytes,
) -> str:
    """Return the identity hash that the app must build.

    Args:
        normalised_first_name: The first name, normalised by hand in the test.
        normalised_last_name: The last name, normalised by hand in the test.
        normalised_date_of_birth: The date of birth as `YYYY-MM-DD`.
        identity_hash_key: The key as bytes.

    Returns:
        HMAC-SHA256 of the joined parts as lowercase hex.
    """
    identity_text = "|".join(
        (normalised_first_name, normalised_last_name, normalised_date_of_birth)
    )
    return hmac.new(
        identity_hash_key, identity_text.encode("utf-8"), hashlib.sha256
    ).hexdigest()
