"""Unit tests: AES-256-GCM with key versions in `core/encryption.py`.

The stored format is key version (1 byte) + nonce + ciphertext + tag
(SECURITY §5.2). Old key versions stay readable (SECURITY §5.3).
"""

import allure
import pytest

from app.core.config import load_settings
from app.core.encryption import (
    AUTHENTICATION_TAG_LENGTH_IN_BYTES,
    KEY_LENGTH_IN_BYTES,
    NONCE_LENGTH_IN_BYTES,
    DecryptionFailedError,
    EncryptionKeys,
    _encrypt_bytes_with_nonce,
    decrypt_bytes,
    encrypt_bytes,
)

pytestmark = [allure.feature("server")]

# The rules these tests check. No PRD id applies (RULES §10.3, MEMORY D-119).
ENCRYPTION_STORY = "SECURITY §5.2"
KEY_ROTATION_STORY = "SECURITY §5.3"

# The key version takes 1 byte at the front of every stored value.
KEY_VERSION_LENGTH_IN_BYTES = 1

# Invented values for tests. They are not real keys and not real letters.
TEST_KEY = bytes(range(KEY_LENGTH_IN_BYTES))
OTHER_TEST_KEY = bytes(reversed(range(KEY_LENGTH_IN_BYTES)))
TEST_PLAINTEXT = b"An invented letter text for tests."
TEST_ASSOCIATED_DATA = b"invented associated data"

# Only version 1, as before a key change.
ENCRYPTION_KEYS_WITH_ONE_VERSION = EncryptionKeys(
    keys_by_version={1: TEST_KEY}, current_version=1
)

# After a key change: version 2 is new, version 1 stays for reading.
ENCRYPTION_KEYS_AFTER_KEY_CHANGE = EncryptionKeys(
    keys_by_version={1: TEST_KEY, 2: OTHER_TEST_KEY}, current_version=2
)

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

# The NIST vector without our version byte: nonce + ciphertext + tag.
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

    # Arrange: the official value as we store it, with version 1 in front.
    nist_encryption_keys = EncryptionKeys(
        keys_by_version={1: NIST_KEY}, current_version=1
    )
    stored_value = bytes([1]) + NIST_ENCRYPTED_VALUE

    # Act
    plaintext = decrypt_bytes(stored_value, NIST_ASSOCIATED_DATA, nist_encryption_keys)

    # Assert
    assert plaintext == NIST_PLAINTEXT


@pytest.mark.parametrize("plaintext", [TEST_PLAINTEXT, b""], ids=["text", "empty"])
def test_decrypt_bytes_returns_plaintext_when_value_comes_from_encrypt_bytes(
    plaintext: bytes,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    encrypted_value = encrypt_bytes(
        plaintext, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_WITH_ONE_VERSION
    )

    # Act
    decrypted_value = decrypt_bytes(
        encrypted_value, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_WITH_ONE_VERSION
    )

    # Assert
    assert decrypted_value == plaintext


def test_encrypt_bytes_starts_with_current_version_when_text_given() -> None:
    allure.dynamic.story(KEY_ROTATION_STORY)

    # Act
    encrypted_value = encrypt_bytes(
        TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_AFTER_KEY_CHANGE
    )

    # Assert: new values always use the current version, here 2.
    assert encrypted_value[0] == 2


def test_encrypt_bytes_returns_stored_format_length_when_text_given() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    encrypted_value = encrypt_bytes(
        TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_WITH_ONE_VERSION
    )

    # Assert: version + nonce + ciphertext + tag; the ciphertext of GCM is as
    # long as the plaintext (SECURITY §5.2).
    assert len(encrypted_value) == (
        KEY_VERSION_LENGTH_IN_BYTES
        + NONCE_LENGTH_IN_BYTES
        + len(TEST_PLAINTEXT)
        + AUTHENTICATION_TAG_LENGTH_IN_BYTES
    )


def test_encrypt_bytes_returns_new_value_when_same_input_encrypted_twice() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    first_value = encrypt_bytes(
        TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_WITH_ONE_VERSION
    )
    second_value = encrypt_bytes(
        TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_WITH_ONE_VERSION
    )

    # Assert: a new random nonce each time (the bytes after the version).
    nonce_end = KEY_VERSION_LENGTH_IN_BYTES + NONCE_LENGTH_IN_BYTES
    assert first_value[1:nonce_end] != second_value[1:nonce_end]
    assert first_value != second_value


def test_decrypt_bytes_returns_plaintext_when_value_has_old_key_version() -> None:
    allure.dynamic.story(KEY_ROTATION_STORY)

    # Arrange: a value from before the key change, with version 1.
    old_value = encrypt_bytes(
        TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_WITH_ONE_VERSION
    )

    # Act: version 2 is now current, but version 1 is still there.
    decrypted_value = decrypt_bytes(
        old_value, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_AFTER_KEY_CHANGE
    )

    # Assert
    assert decrypted_value == TEST_PLAINTEXT


@pytest.mark.parametrize(
    "position",
    [
        KEY_VERSION_LENGTH_IN_BYTES,
        KEY_VERSION_LENGTH_IN_BYTES + NONCE_LENGTH_IN_BYTES,
        -1,
    ],
    ids=["nonce", "ciphertext", "tag"],
)
def test_decrypt_bytes_fails_when_one_byte_is_changed(position: int) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    encrypted_value = encrypt_bytes(
        TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_WITH_ONE_VERSION
    )
    changed_value = _change_one_byte(encrypted_value, position)

    # Act and assert
    with pytest.raises(DecryptionFailedError):
        decrypt_bytes(
            changed_value, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_WITH_ONE_VERSION
        )


def test_decrypt_bytes_fails_when_version_byte_is_changed() -> None:
    allure.dynamic.story(KEY_ROTATION_STORY)

    # Arrange: a version 2 value, changed to say version 1. Version 1 exists,
    # so the wrong key is used and the tag check fails.
    encrypted_value = encrypt_bytes(
        TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_AFTER_KEY_CHANGE
    )
    changed_value = bytes([1]) + encrypted_value[1:]

    # Act and assert
    with pytest.raises(DecryptionFailedError):
        decrypt_bytes(
            changed_value, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_AFTER_KEY_CHANGE
        )


def test_decrypt_bytes_fails_when_key_version_is_unknown() -> None:
    allure.dynamic.story(KEY_ROTATION_STORY)

    # Arrange: a version 2 value, but the keys know only version 1, like a
    # key that was removed too early (SECURITY §5.3, step 4).
    encrypted_value = encrypt_bytes(
        TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_AFTER_KEY_CHANGE
    )

    # Act and assert: the message names the version, never the value.
    with pytest.raises(DecryptionFailedError, match="Unknown key version 2"):
        decrypt_bytes(
            encrypted_value, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_WITH_ONE_VERSION
        )


def test_decrypt_bytes_fails_when_associated_data_is_different() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: like a value copied to another row (SECURITY §5.2).
    encrypted_value = encrypt_bytes(
        TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_WITH_ONE_VERSION
    )

    # Act and assert
    with pytest.raises(DecryptionFailedError):
        decrypt_bytes(
            encrypted_value, b"other associated data", ENCRYPTION_KEYS_WITH_ONE_VERSION
        )


def test_decrypt_bytes_fails_when_key_is_different() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: the same version number, but another key behind it.
    encrypted_value = encrypt_bytes(
        TEST_PLAINTEXT, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_WITH_ONE_VERSION
    )
    other_encryption_keys = EncryptionKeys(
        keys_by_version={1: OTHER_TEST_KEY}, current_version=1
    )

    # Act and assert
    with pytest.raises(DecryptionFailedError):
        decrypt_bytes(encrypted_value, TEST_ASSOCIATED_DATA, other_encryption_keys)


@pytest.mark.parametrize(
    "encrypted_value",
    [
        b"",
        bytes([1])
        + bytes(NONCE_LENGTH_IN_BYTES + AUTHENTICATION_TAG_LENGTH_IN_BYTES - 1),
    ],
    ids=["empty", "one_byte_too_short"],
)
def test_decrypt_bytes_fails_when_value_is_too_short(encrypted_value: bytes) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act and assert: an empty value has not even a version byte.
    with pytest.raises(DecryptionFailedError, match="too short"):
        decrypt_bytes(
            encrypted_value, TEST_ASSOCIATED_DATA, ENCRYPTION_KEYS_WITH_ONE_VERSION
        )


@pytest.mark.parametrize(
    ("keys_by_version", "current_version"),
    [
        ({0: TEST_KEY}, 0),
        ({256: TEST_KEY}, 256),
        ({1: bytes(16)}, 1),
        ({1: bytes(33)}, 1),
        ({1: TEST_KEY}, 2),
    ],
    ids=[
        "version_zero",
        "version_too_large",
        "key_aes_128",
        "key_too_long",
        "current_version_without_key",
    ],
)
def test_encryption_keys_raises_value_error_when_keys_are_wrong(
    keys_by_version: dict[int, bytes],
    current_version: int,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act and assert: the same rules as the settings (MEMORY D-121).
    with pytest.raises(ValueError):
        EncryptionKeys(keys_by_version=keys_by_version, current_version=current_version)


def test_encryption_keys_hides_keys_when_printed() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    printed_keys = repr(ENCRYPTION_KEYS_AFTER_KEY_CHANGE)

    # Assert: only the current version is shown, never a key (SECURITY §13).
    assert printed_keys == "EncryptionKeys(current_version=2)"


def test_encryption_keys_keeps_checked_keys_when_original_dict_is_changed() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    original_keys_by_version = {1: TEST_KEY}
    encryption_keys = EncryptionKeys(
        keys_by_version=original_keys_by_version, current_version=1
    )

    # Act: change the dict after the keys were checked.
    original_keys_by_version[1] = OTHER_TEST_KEY

    # Assert: the object kept its own copy of the checked keys.
    assert encryption_keys.keys_by_version[1] == TEST_KEY


def test_encryption_keys_from_settings_returns_keys_when_settings_are_valid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(KEY_ROTATION_STORY)

    # Arrange: two versions in the environment; the other required settings
    # come from `tests/conftest.py`. The base64 texts are of TEST_KEY
    # (bytes 0 to 31) and OTHER_TEST_KEY (bytes 31 down to 0).
    monkeypatch.setenv(
        "ENCRYPTION_KEYS",
        "1:AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=,"
        "2:Hx4dHBsaGRgXFhUUExIREA8ODQwLCgkIBwYFBAMCAQA=",
    )
    monkeypatch.setenv("ENCRYPTION_KEY_CURRENT_VERSION", "2")

    # Act
    encryption_keys = EncryptionKeys.from_settings(load_settings(environment_file=None))

    # Assert
    assert dict(encryption_keys.keys_by_version) == {1: TEST_KEY, 2: OTHER_TEST_KEY}
    assert encryption_keys.current_version == 2
