"""The key pair of our server for Web Push, and its tokens (VAPID, RFC 8292).

A subscription belongs to the public key with which the browser created it. A
push service accepts a message for it only with a token of the private key. So
nobody else can send messages to our users, also not with a stolen address.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Final, Self

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import SecretStr

from app.integrations.web_push.key_encoding import (
    WebPushKeyError,
    decode_base64url,
    encode_base64url,
)

if TYPE_CHECKING:
    from app.core.config import Settings

PRIVATE_KEY_LENGTH_IN_BYTES: Final = 32

# RFC 8292 allows at most 24 hours. Each message gets a new token, so a short
# time is enough, also when the clock of the push service is a little wrong.
VAPID_TOKEN_LIFETIME: Final = timedelta(hours=1)

# The contact for the push service: an email address or a web page.
_SUBJECT_PATTERN: Final = re.compile(
    r"mailto:[!-;=?A-~]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+"
    r"|https://[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+(/[!-;=?-~]*)?"
)


def load_vapid_private_key(text: str) -> ec.EllipticCurvePrivateKey:
    """Read the private key of our server.

    Args:
        text: The 32 bytes of the key as base64url.

    Returns:
        The key.

    Raises:
        WebPushKeyError: The text is no private key for P-256.
    """
    key_bytes = decode_base64url(text, PRIVATE_KEY_LENGTH_IN_BYTES)
    try:
        return ec.derive_private_key(int.from_bytes(key_bytes), ec.SECP256R1())
    except ValueError as error:
        raise WebPushKeyError("must be a private key for the curve P-256") from error


def is_vapid_key_pair(public_key: str, private_key: str) -> bool:
    """Tell whether the two keys belong together.

    Args:
        public_key: The public key as base64url.
        private_key: The private key as base64url.

    Returns:
        `True` when the public key is the one of the private key.

    Raises:
        WebPushKeyError: The private key is broken.
    """
    return _write_public_key(load_vapid_private_key(private_key)) == public_key


def is_vapid_subject(text: str) -> bool:
    """Tell whether a contact has the form that every push service accepts.

    Args:
        text: The contact.

    Returns:
        `True` for `mailto:` with an email address, or an `https://` address.
    """
    return _SUBJECT_PATTERN.fullmatch(text) is not None


@dataclass(frozen=True)
class VapidKeys:
    """The checked key pair of our server and its contact.

    Attributes:
        public_key: The public key as base64url. It is not secret: each browser
            gets it.
        private_key: Signs the tokens. Never shown when printed.
        subject: The contact for the push services. Never shown when printed,
            because it can be an email address.
    """

    public_key: str
    private_key: ec.EllipticCurvePrivateKey = field(repr=False)
    subject: str = field(repr=False)

    @classmethod
    def from_settings(cls, settings: Settings) -> Self | None:
        """Take the keys from the checked settings.

        Args:
            settings: The app settings. They have all three values or none.

        Returns:
            The keys, or `None` when push is off.
        """
        if (
            settings.vapid_public_key is None
            or settings.vapid_private_key is None
            or settings.vapid_subject is None
        ):
            return None
        return cls(
            public_key=settings.vapid_public_key,
            private_key=load_vapid_private_key(
                settings.vapid_private_key.get_secret_value()
            ),
            subject=settings.vapid_subject.get_secret_value(),
        )

    def create_authorization_header(self, audience: str, now: datetime) -> str:
        """Sign a new token for one push service.

        Args:
            audience: The origin of the push service, for example
                `https://fcm.googleapis.com`. The token is worthless for every
                other service.
            now: The current time.

        Returns:
            The value of the `Authorization` header (RFC 8292). It is secret.
        """
        token = jwt.encode(
            {
                "aud": audience,
                "exp": int((now + VAPID_TOKEN_LIFETIME).timestamp()),
                "sub": self.subject,
            },
            self.private_key,
            algorithm="ES256",
        )
        return f"vapid t={token}, k={self.public_key}"


def create_vapid_key_texts() -> tuple[str, SecretStr]:
    """Create a new key pair for the settings.

    Returns:
        The public key and the private key, both as base64url.
    """
    private_key = ec.generate_private_key(ec.SECP256R1())
    private_value = private_key.private_numbers().private_value
    return (
        _write_public_key(private_key),
        SecretStr(
            encode_base64url(private_value.to_bytes(PRIVATE_KEY_LENGTH_IN_BYTES))
        ),
    )


def _write_public_key(private_key: ec.EllipticCurvePrivateKey) -> str:
    return encode_base64url(
        private_key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
    )
