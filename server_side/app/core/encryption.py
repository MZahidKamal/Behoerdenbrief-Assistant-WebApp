"""Encrypt and decrypt data with AES-256-GCM and versioned keys (SECURITY §5.2).

AES-256-GCM is "authenticated encryption". It hides the data, and it also
finds every change: it adds a 16-byte tag, a kind of seal, to the result. If
one bit of the value or of the associated data changes, decryption fails and
gives back nothing.

Every stored value starts with 1 byte: the version of the key that encrypted
it. So a new key can be added, and old values can still be read until they
are encrypted again with the new key (SECURITY §5.3). The stored format is:
key version (1 byte) + nonce (12 bytes) + ciphertext + tag (16 bytes).

This is the only module that may call the crypto library (SECURITY §5.2).
Helpers for columns and files (T-043) come later.
"""

import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Self

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

if TYPE_CHECKING:
    # Only for the type hint of `from_settings`. A normal import would make
    # this module and `config.py` import each other.
    from app.core.config import Settings

# AES-256 needs a key of 256 bits (SECURITY §5.2).
KEY_LENGTH_IN_BYTES = 32

# A 96-bit nonce, new for every encryption (SECURITY §5.2). "Nonce" means
# "number used once": with the same key, it must never repeat.
NONCE_LENGTH_IN_BYTES = 12

# The seal that GCM adds to the end of the ciphertext.
AUTHENTICATION_TAG_LENGTH_IN_BYTES = 16

# The key version is stored in 1 byte at the front (SECURITY §5.2). 0 is not
# used, so a value of only zero bytes never looks valid (MEMORY D-121).
SMALLEST_KEY_VERSION = 1
LARGEST_KEY_VERSION = 255


class DecryptionFailedError(Exception):
    """A value could not be decrypted.

    The value was changed, its key version is unknown, or the key or the
    associated data is wrong. This is not an `AppException`: it means
    something is broken, so it must reach the 500 handler and Sentry
    (MEMORY D-120). The message never holds the value.
    """


@dataclass(frozen=True)
class EncryptionKeys:
    """The encryption keys by version, and the version for new encryption.

    The app builds it with `from_settings`. Tests build it directly with
    invented keys. It cannot be changed after it is built.

    Attributes:
        keys_by_version: The 32-byte keys by version. Old versions stay, so
            old values can still be decrypted. Never shown when printed.
        current_version: The version for new encryption. It must be one of
            the versions in `keys_by_version`.

    Raises:
        ValueError: A version is outside 1 to 255, a key is not 32 bytes
            long, or the current version has no key.
    """

    # `repr=False`: printing this object must never show a key (SECURITY §13).
    keys_by_version: Mapping[int, bytes] = field(repr=False)
    current_version: int

    def __post_init__(self) -> None:
        # The settings check the same rules (MEMORY D-121). We check again,
        # because tests and later code can also build this object directly.
        for version, key in self.keys_by_version.items():
            if not SMALLEST_KEY_VERSION <= version <= LARGEST_KEY_VERSION:
                raise ValueError(
                    f"Each key version must be from {SMALLEST_KEY_VERSION} "
                    f"to {LARGEST_KEY_VERSION}."
                )
            _check_key_length(key)
        if self.current_version not in self.keys_by_version:
            raise ValueError("The current version must be one of the key versions.")

        # Keep a read-only copy, so nobody can change the keys after the check.
        # The class is frozen, so `object.__setattr__` is the only way to set it.
        object.__setattr__(
            self, "keys_by_version", MappingProxyType(dict(self.keys_by_version))
        )

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        """Build the keys from the app settings.

        Args:
            settings: The checked settings with `ENCRYPTION_KEYS` and
                `ENCRYPTION_KEY_CURRENT_VERSION`.

        Returns:
            The keys with their versions and the current version.
        """
        return cls(
            keys_by_version={
                version: key.get_secret_value()
                for version, key in settings.encryption_keys.items()
            },
            current_version=settings.encryption_key_current_version,
        )


def encrypt_bytes(
    plaintext: bytes, associated_data: bytes, encryption_keys: EncryptionKeys
) -> bytes:
    """Encrypt bytes with the current key version and a new random nonce.

    Args:
        plaintext: The bytes to hide.
        associated_data: Bytes that are not hidden, but are bound to the
            result. Decryption works only with exactly the same bytes.
        encryption_keys: The keys; the current version is used.

    Returns:
        The key version (1 byte), the nonce (12 bytes), the ciphertext and
        the tag (16 bytes).
    """
    # New values always use the current key (SECURITY §5.3).
    current_version = encryption_keys.current_version
    key = encryption_keys.keys_by_version[current_version]
    return bytes([current_version]) + _encrypt_bytes_with_key(
        plaintext, associated_data, key
    )


def decrypt_bytes(
    encrypted_value: bytes, associated_data: bytes, encryption_keys: EncryptionKeys
) -> bytes:
    """Decrypt a value from `encrypt_bytes` with the key of its version.

    Args:
        encrypted_value: The stored value, as returned by `encrypt_bytes`.
        associated_data: The same bytes that were used for encryption.
        encryption_keys: The keys; the version in the value picks the key.

    Returns:
        The original bytes.

    Raises:
        DecryptionFailedError: The value is too short, its key version is
            unknown, it was changed, or the associated data is wrong.
    """
    # An empty value has not even a version byte.
    if not encrypted_value:
        raise DecryptionFailedError("The encrypted value is too short.")

    # The first byte names the key that encrypted the value. An old version
    # still works while its key is in ENCRYPTION_KEYS (SECURITY §5.3). The
    # version number is not secret, so the message may show it.
    key_version = encrypted_value[0]
    key = encryption_keys.keys_by_version.get(key_version)
    if key is None:
        raise DecryptionFailedError(f"Unknown key version {key_version}.")

    # A changed version byte picks another key or no key, so it fails too.
    return _decrypt_bytes_with_key(encrypted_value[1:], associated_data, key)


def _encrypt_bytes_with_key(
    plaintext: bytes, associated_data: bytes, key: bytes
) -> bytes:
    # `secrets` uses the random source of the operating system, which is made
    # for security. A random 96-bit nonce does not repeat in practice.
    nonce = secrets.token_bytes(NONCE_LENGTH_IN_BYTES)
    return _encrypt_bytes_with_nonce(plaintext, associated_data, key, nonce)


def _encrypt_bytes_with_nonce(
    plaintext: bytes, associated_data: bytes, key: bytes, nonce: bytes
) -> bytes:
    # Only `_encrypt_bytes_with_key` and the known-answer test call this.
    # Feature code must never choose a nonce, because a repeated nonce breaks GCM.
    _check_key_length(key)
    ciphertext_and_tag = AESGCM(key).encrypt(nonce, plaintext, associated_data)
    return nonce + ciphertext_and_tag


def _decrypt_bytes_with_key(
    value_without_version: bytes, associated_data: bytes, key: bytes
) -> bytes:
    _check_key_length(key)

    # A value shorter than a nonce and a tag cannot come from `encrypt_bytes`.
    minimum_length = NONCE_LENGTH_IN_BYTES + AUTHENTICATION_TAG_LENGTH_IN_BYTES
    if len(value_without_version) < minimum_length:
        raise DecryptionFailedError("The encrypted value is too short.")

    # The nonce is at the front. The library reads ciphertext and tag together.
    nonce = value_without_version[:NONCE_LENGTH_IN_BYTES]
    ciphertext_and_tag = value_without_version[NONCE_LENGTH_IN_BYTES:]

    # The library checks the tag first and gives no plaintext when it is wrong.
    # We raise our own error type, so no library type leaks out (RULES §7).
    try:
        return AESGCM(key).decrypt(nonce, ciphertext_and_tag, associated_data)
    except InvalidTag as error:
        raise DecryptionFailedError(
            "The encrypted value could not be decrypted."
        ) from error


def _check_key_length(key: bytes) -> None:
    # The library also accepts 128-bit and 192-bit keys. We allow only
    # 256 bits (SECURITY §5.2). The message never holds the key.
    if len(key) != KEY_LENGTH_IN_BYTES:
        raise ValueError(f"The key must be {KEY_LENGTH_IN_BYTES} bytes long.")
