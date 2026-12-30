"""Encrypt a message for one browser (RFC 8291, `aes128gcm`).

The push service forwards the message, but only the browser can read it. The
service still sees the length. So every message gets the same length first.
"""

import json
import os
from typing import Final

import http_ece
from cryptography.hazmat.primitives.asymmetric import ec

from app.integrations.web_push.base import (
    PushMessage,
    PushMessageTooLongError,
    PushSubscriptionTarget,
)
from app.integrations.web_push.key_encoding import (
    decode_authentication_secret,
    decode_public_key,
)

# Every message has this length before the encryption. Encrypted it has 2,151
# bytes. All services take 4,096, but Firefox on Android can be limited to 2,744
# (MEMORY D-377).
PADDED_MESSAGE_LENGTH_IN_BYTES: Final = 2_048

_SALT_LENGTH_IN_BYTES: Final = 16


def build_padded_message(message: PushMessage) -> bytes:
    """Write a message as JSON and fill it up to the fixed length.

    The package `http-ece` cannot add padding for `aes128gcm`. So spaces follow
    the JSON text, and the JSON reader of the browser skips them.

    Args:
        message: What the browser shows.

    Returns:
        Exactly `PADDED_MESSAGE_LENGTH_IN_BYTES` bytes.

    Raises:
        PushMessageTooLongError: The JSON text is longer.
    """
    content = json.dumps(
        {"title": message.title, "body": message.body, "url": message.url},
        ensure_ascii=False,
    ).encode()
    if len(content) > PADDED_MESSAGE_LENGTH_IN_BYTES:
        raise PushMessageTooLongError(
            f"A push message has at most {PADDED_MESSAGE_LENGTH_IN_BYTES} bytes."
        )
    return content.ljust(PADDED_MESSAGE_LENGTH_IN_BYTES, b" ")


def encrypt_for_browser(content: bytes, target: PushSubscriptionTarget) -> bytes:
    """Encrypt bytes, so that only the browser of the subscription reads them.

    Args:
        content: The padded message.
        target: The browser, with its two keys.

    Returns:
        The body for the push service. It holds the salt and the new public key
        that the browser needs.

    Raises:
        WebPushKeyError: A key of the browser is broken.
    """
    # Each message has its own salt and its own key pair, so no two messages
    # share an encryption key.
    return encrypt_with_sender_values(
        content,
        browser_public_key=decode_public_key(target.public_key),
        authentication_secret=decode_authentication_secret(
            target.authentication_secret
        ),
        sender_private_key=ec.generate_private_key(ec.SECP256R1()),
        salt=os.urandom(_SALT_LENGTH_IN_BYTES),
    )


def encrypt_with_sender_values(
    content: bytes,
    *,
    browser_public_key: bytes,
    authentication_secret: bytes,
    sender_private_key: ec.EllipticCurvePrivateKey,
    salt: bytes,
) -> bytes:
    """Encrypt bytes with a given key pair and salt.

    Only `encrypt_for_browser` calls it, and the test with the fixed example of
    RFC 8291. Never use a key pair or a salt a second time.

    Args:
        content: The bytes to encrypt.
        browser_public_key: The 65 bytes of the browser key.
        authentication_secret: The 16 bytes of the browser secret.
        sender_private_key: The key pair for this one message.
        salt: 16 random bytes for this one message.

    Returns:
        The encrypted body.
    """
    encrypted_body: bytes = http_ece.encrypt(
        content,
        salt=salt,
        private_key=sender_private_key,
        dh=browser_public_key,
        auth_secret=authentication_secret,
        version="aes128gcm",
    )
    return encrypted_body
