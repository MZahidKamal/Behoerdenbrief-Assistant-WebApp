"""Encrypt and decrypt data with AES-256-GCM (SECURITY §5.2).

AES-256-GCM is "authenticated encryption". It hides the data, and it also
finds every change: it adds a 16-byte tag, a kind of seal, to the result. If
one bit of the value or of the associated data changes, decryption fails and
gives back nothing.

This is the only module that may call the crypto library (SECURITY §5.2).
Key versions (T-042) and helpers for columns and files (T-043) come later.
"""

import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# AES-256 needs a key of 256 bits (SECURITY §5.2).
KEY_LENGTH_IN_BYTES = 32

# A 96-bit nonce, new for every encryption (SECURITY §5.2). "Nonce" means
# "number used once": with the same key, it must never repeat.
NONCE_LENGTH_IN_BYTES = 12

# The seal that GCM adds to the end of the ciphertext.
AUTHENTICATION_TAG_LENGTH_IN_BYTES = 16


class DecryptionFailedError(Exception):
    """A value could not be decrypted.

    The value was changed, or the key or the associated data is wrong. This is
    not an `AppException`: it means something is broken, so it must reach the
    500 handler and Sentry (MEMORY D-120). The message never holds the value.
    """


def encrypt_bytes(plaintext: bytes, associated_data: bytes, key: bytes) -> bytes:
    """Encrypt bytes with AES-256-GCM and a new random nonce.

    Args:
        plaintext: The bytes to hide.
        associated_data: Bytes that are not hidden, but are bound to the
            result. Decryption works only with exactly the same bytes.
        key: The 32-byte key.

    Returns:
        The nonce (12 bytes), then the ciphertext, then the tag (16 bytes).

    Raises:
        ValueError: The key is not 32 bytes long.
    """
    # `secrets` uses the random source of the operating system, which is made
    # for security. A random 96-bit nonce does not repeat in practice.
    nonce = secrets.token_bytes(NONCE_LENGTH_IN_BYTES)
    return _encrypt_bytes_with_nonce(plaintext, associated_data, key, nonce)


def decrypt_bytes(encrypted_value: bytes, associated_data: bytes, key: bytes) -> bytes:
    """Decrypt a value from `encrypt_bytes` and check its tag.

    Args:
        encrypted_value: The nonce, the ciphertext and the tag, as returned
            by `encrypt_bytes`.
        associated_data: The same bytes that were used for encryption.
        key: The same 32-byte key that was used for encryption.

    Returns:
        The original bytes.

    Raises:
        ValueError: The key is not 32 bytes long.
        DecryptionFailedError: The value is too short or was changed, or the
            key or the associated data is wrong.
    """
    _check_key_length(key)

    # A value shorter than a nonce and a tag cannot come from `encrypt_bytes`.
    minimum_length = NONCE_LENGTH_IN_BYTES + AUTHENTICATION_TAG_LENGTH_IN_BYTES
    if len(encrypted_value) < minimum_length:
        raise DecryptionFailedError("The encrypted value is too short.")

    # The nonce is at the front. The library reads ciphertext and tag together.
    nonce = encrypted_value[:NONCE_LENGTH_IN_BYTES]
    ciphertext_and_tag = encrypted_value[NONCE_LENGTH_IN_BYTES:]

    # The library checks the tag first and gives no plaintext when it is wrong.
    # We raise our own error type, so no library type leaks out (RULES §7).
    try:
        return AESGCM(key).decrypt(nonce, ciphertext_and_tag, associated_data)
    except InvalidTag as error:
        raise DecryptionFailedError(
            "The encrypted value could not be decrypted."
        ) from error


def _encrypt_bytes_with_nonce(
    plaintext: bytes, associated_data: bytes, key: bytes, nonce: bytes
) -> bytes:
    # Only `encrypt_bytes` and the known-answer test call this. Feature code
    # must never choose a nonce, because a repeated nonce breaks GCM.
    _check_key_length(key)
    ciphertext_and_tag = AESGCM(key).encrypt(nonce, plaintext, associated_data)
    return nonce + ciphertext_and_tag


def _check_key_length(key: bytes) -> None:
    # The library also accepts 128-bit and 192-bit keys. We allow only
    # 256 bits (SECURITY §5.2). The message never holds the key.
    if len(key) != KEY_LENGTH_IN_BYTES:
        raise ValueError(f"The key must be {KEY_LENGTH_IN_BYTES} bytes long.")
