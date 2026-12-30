"""The browser side of Web Push for tests: a subscription and its decryption.

The decryption is written out from RFC 8188 and RFC 8291. It does not use the
package that encrypts, so a mistake there is found. All keys are made new for
each test.
"""

import base64
import os

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.integrations.web_push.base import PushSubscriptionTarget

EXAMPLE_ENDPOINT_URL = "https://fcm.googleapis.com/fcm/send/invented-device"


def write_base64url(value: bytes) -> str:
    """Write bytes as a browser does it.

    Args:
        value: The bytes.

    Returns:
        The base64url text without `=`.
    """
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def read_base64url(text: str) -> bytes:
    """Read a base64url text without `=`.

    Args:
        text: The text.

    Returns:
        The bytes.
    """
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def write_point(public_key: ec.EllipticCurvePublicKey) -> bytes:
    """Write a public key as an uncompressed point.

    Args:
        public_key: The key.

    Returns:
        The 65 bytes.
    """
    return public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


def _derive(key: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    return HKDF(hashes.SHA256(), length=length, salt=salt, info=info).derive(key)


class BrowserSubscription:
    """One subscription of an invented browser.

    Args:
        private_key: The key pair of the browser. `None` makes a new one.
        authentication_secret: 16 bytes. `None` makes new ones.
    """

    def __init__(
        self,
        private_key: ec.EllipticCurvePrivateKey | None = None,
        authentication_secret: bytes | None = None,
    ) -> None:
        self.private_key = private_key or ec.generate_private_key(ec.SECP256R1())
        self.secret = authentication_secret or os.urandom(16)

    def build_target(
        self, endpoint_url: str = EXAMPLE_ENDPOINT_URL
    ) -> PushSubscriptionTarget:
        """Give the values that the browser sends to our server.

        Args:
            endpoint_url: The address of the push service.

        Returns:
            The address and the two keys.
        """
        return PushSubscriptionTarget(
            endpoint_url=endpoint_url,
            public_key=write_base64url(write_point(self.private_key.public_key())),
            authentication_secret=write_base64url(self.secret),
        )

    def decrypt(self, body: bytes) -> bytes:
        """Decrypt the body of a push request, as the browser does it.

        Args:
            body: Salt, record size, key length, sender key and the record.

        Returns:
            The plain content without the mark at its end.
        """
        salt, key_length = body[:16], body[20]
        sender_key = body[21 : 21 + key_length]
        record = body[21 + key_length :]
        shared_secret = self.private_key.exchange(
            ec.ECDH(),
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender_key),
        )
        browser_key = write_point(self.private_key.public_key())
        input_key = _derive(
            shared_secret,
            self.secret,
            b"WebPush: info\x00" + browser_key + sender_key,
            32,
        )
        content_key = _derive(
            input_key, salt, b"Content-Encoding: aes128gcm\x00", length=16
        )
        nonce = _derive(input_key, salt, b"Content-Encoding: nonce\x00", length=12)
        padded_content = AESGCM(content_key).decrypt(nonce, record, None)
        # `2` marks the end of the last record; zeros may follow it.
        content, _, _ = padded_content.rstrip(b"\x00").rpartition(b"\x02")
        return content
