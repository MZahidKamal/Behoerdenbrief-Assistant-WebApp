"""Unit tests: AES-256-GCM encryption in `core/encryption.py` (SECURITY §5.2)."""

import allure
import pytest

from app.core.encryption import (
    AUTHENTICATION_TAG_LENGTH_IN_BYTES,
    KEY_LENGTH_IN_BYTES,
    NONCE_LENGTH_IN_BYTES,
    DecryptionFailedError,
    _encrypt_bytes_with_nonce,
    decrypt_bytes,
    encrypt_bytes,
)

pytestmark = [allure.feature("server")]

# The rule these tests check. No PRD id applies (RULES §10.3, MEMORY D-119).
ENCRYPTION_STORY = "SECURITY §5.2"

# Invented values for tests. They are not real keys and not real letters.
TEST_KEY = bytes(range(KEY_LENGTH_IN_BYTES))
OTHER_TEST_KEY = bytes(reversed(range(KEY_LENGTH_IN_BYTES)))
TEST_PLAINTEXT = b"An invented letter text for tests."
TEST_ASSOCIATED_DATA = b"invented associated data"

# An official NIST CAVP test vector, a fixed known answer (MEMORY L-10).
# File gcmEncryptExtIV256.rsp, section [Keylen = 256] [IVlen = 96]
# [PTlen = 128] [AADlen = 128] [Taglen = 128], entry Count = 0. Copied from
# the pyca/cryptography repository, vectors/cryptography_vectors/ciphers/AES/GCM/.
NIST_KEY = bytes.fromhex(
    "92e11dcdaa866f5ce790fd24501f92509aacf4cb8b1339d50c9c1240935dd08b"
)
NIST_NONCE = bytes.fromhex("ac93a1a6145299bde902f21a")
NIST_PLAINTEXT = bytes.fromhex("2d71bcfa914e4ac045b2aa60955fad24")
NIST_ASSOCIATED_DATA = bytes.fromhex("1e0889016f67601c8ebea4943bc23ad6")
NIST_CIPHERTEXT = bytes.fromhex("8995ae2e6df3dbf96fac7b7137bae67f")
NIST_AUTHENTICATION_TAG = bytes.fromhex("eca5aa77d51d4a0a14d9c51e1da474ab")

# The stored form of the NIST vector: nonce + ciphertext + tag.
NIST_ENCRYPTED_VALUE = NIST_NONCE + NIST_CIPHERTEXT + NIST_AUTHENTICATION_TAG


def _change_one_byte(value: bytes, position: int) -> bytes:
    # Flip the lowest bit of one byte. This is the smallest possible change.
    changed_value = bytearray(value)
    changed_value[position] ^= 0x01
    return bytes(changed_value)


def test_encrypt_bytes_with_nonce_returns_nist_result_when_nist_vector_used() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    encrypted_value = _encrypt_bytes_with_nonce(
        NIST_PLAINTEXT, NIST_ASSOCIATED_DATA, NIST_KEY, NIST_NONCE
    )

    # Assert: exactly the official result, so this really is AES-256-GCM.
    assert encrypted_value == NIST_ENCRYPTED_VALUE


def test_decrypt_bytes_returns_nist_plaintext_when_nist_vector_is_used() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    plaintext = decrypt_bytes(NIST_ENCRYPTED_VALUE, NIST_ASSOCIATED_DATA, NIST_KEY)

    # Assert
    assert plaintext == NIST_PLAINTEXT


@pytest.mark.parametrize("plaintext", [TEST_PLAINTEXT, b""], ids=["text", "empty"])
def test_decrypt_bytes_returns_plaintext_when_value_comes_from_encrypt_bytes(
    plaintext: bytes,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    encrypted_value = encrypt_bytes(plaintext, TEST_ASSOCIATED_DATA, TEST_KEY)

    # Act
    decrypted_value = decrypt_bytes(encrypted_value, TEST_ASSOCIATED_DATA, TEST_KEY)

    # Assert
    assert decrypted_value == plaintext


def test_encrypt_bytes_returns_nonce_ciphertext_and_tag_when_text_given() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    encrypted_value = encrypt_bytes(TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, TEST_KEY)

    # Assert: GCM's ciphertext is as long as the plaintext (SECURITY §5.2).
    assert len(encrypted_value) == (
        NONCE_LENGTH_IN_BYTES + len(TEST_PLAINTEXT) + AUTHENTICATION_TAG_LENGTH_IN_BYTES
    )


def test_encrypt_bytes_returns_new_value_when_same_input_encrypted_twice() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    first_value = encrypt_bytes(TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, TEST_KEY)
    second_value = encrypt_bytes(TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, TEST_KEY)

    # Assert: a new random nonce each time, so nonce and ciphertext differ.
    assert first_value[:NONCE_LENGTH_IN_BYTES] != second_value[:NONCE_LENGTH_IN_BYTES]
    assert first_value != second_value


@pytest.mark.parametrize(
    "position",
    [0, NONCE_LENGTH_IN_BYTES, -1],
    ids=["nonce", "ciphertext", "tag"],
)
def test_decrypt_bytes_fails_when_one_byte_is_changed(position: int) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    encrypted_value = encrypt_bytes(TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, TEST_KEY)
    changed_value = _change_one_byte(encrypted_value, position)

    # Act and assert
    with pytest.raises(DecryptionFailedError):
        decrypt_bytes(changed_value, TEST_ASSOCIATED_DATA, TEST_KEY)


def test_decrypt_bytes_fails_when_associated_data_is_different() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: like a value copied to another row (SECURITY §5.2).
    encrypted_value = encrypt_bytes(TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, TEST_KEY)

    # Act and assert
    with pytest.raises(DecryptionFailedError):
        decrypt_bytes(encrypted_value, b"other associated data", TEST_KEY)


def test_decrypt_bytes_fails_when_key_is_different() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    encrypted_value = encrypt_bytes(TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, TEST_KEY)

    # Act and assert
    with pytest.raises(DecryptionFailedError):
        decrypt_bytes(encrypted_value, TEST_ASSOCIATED_DATA, OTHER_TEST_KEY)


@pytest.mark.parametrize(
    "value_length",
    [0, NONCE_LENGTH_IN_BYTES + AUTHENTICATION_TAG_LENGTH_IN_BYTES - 1],
    ids=["empty", "one_byte_too_short"],
)
def test_decrypt_bytes_fails_when_value_is_too_short(value_length: int) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act and assert
    with pytest.raises(DecryptionFailedError):
        decrypt_bytes(bytes(value_length), TEST_ASSOCIATED_DATA, TEST_KEY)


@pytest.mark.parametrize("key_length", [16, 31, 33], ids=["aes_128", "short", "long"])
def test_encrypt_bytes_raises_value_error_when_key_is_not_32_bytes(
    key_length: int,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act and assert: a 16-byte key would silently give AES-128.
    with pytest.raises(ValueError, match="32 bytes"):
        encrypt_bytes(TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, bytes(key_length))


@pytest.mark.parametrize("key_length", [16, 31, 33], ids=["aes_128", "short", "long"])
def test_decrypt_bytes_raises_value_error_when_key_is_not_32_bytes(
    key_length: int,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    encrypted_value = encrypt_bytes(TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, TEST_KEY)

    # Act and assert
    with pytest.raises(ValueError, match="32 bytes"):
        decrypt_bytes(encrypted_value, TEST_ASSOCIATED_DATA, bytes(key_length))
