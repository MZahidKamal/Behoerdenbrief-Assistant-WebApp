"""Read and write the keys of Web Push as texts.

Browsers and the tools for VAPID write each key as base64url without `=`. A
text has exactly one right form here, so two texts are equal exactly when
their keys are equal.
"""

import base64
from typing import Final

from cryptography.hazmat.primitives.asymmetric import ec

# An uncompressed point on P-256: one byte `4`, then x and y with 32 bytes each.
PUBLIC_KEY_LENGTH_IN_BYTES: Final = 65
AUTHENTICATION_SECRET_LENGTH_IN_BYTES: Final = 16


class WebPushKeyError(ValueError):
    """A key has a wrong form. The message never shows a part of the key."""


def encode_base64url(value: bytes) -> str:
    """Write bytes as base64url without `=`.

    Args:
        value: The bytes.

    Returns:
        The text.
    """
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def decode_base64url(text: str, expected_length: int) -> bytes:
    """Read a base64url text without `=`.

    Args:
        text: The text, for example from a browser.
        expected_length: How many bytes the text must give.

    Returns:
        The bytes.

    Raises:
        WebPushKeyError: The text has another form or another length.
    """
    try:
        value = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except ValueError:
        value = b""
    # Python skips wrong characters and forgives wrong last bits. Writing the
    # value again finds both.
    if len(value) != expected_length or encode_base64url(value) != text:
        raise WebPushKeyError(
            f"must be base64url without '=' and give {expected_length} bytes"
        )
    return value


def decode_public_key(text: str) -> bytes:
    """Read a public key and check that it is a real point on P-256.

    Without the check, a wrong key would fail only at the first message.

    Args:
        text: The key as base64url.

    Returns:
        The 65 bytes of the key.

    Raises:
        WebPushKeyError: The text is no such key.
    """
    key_bytes = decode_base64url(text, PUBLIC_KEY_LENGTH_IN_BYTES)
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key_bytes)
    except ValueError as error:
        raise WebPushKeyError("must be a point on the curve P-256") from error
    return key_bytes


def decode_authentication_secret(text: str) -> bytes:
    """Read the authentication secret of a browser.

    Args:
        text: The secret as base64url.

    Returns:
        The 16 bytes of the secret.

    Raises:
        WebPushKeyError: The text is no such secret.
    """
    return decode_base64url(text, AUTHENTICATION_SECRET_LENGTH_IN_BYTES)
