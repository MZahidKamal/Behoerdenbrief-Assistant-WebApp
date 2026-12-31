"""Unit tests: AES-256-GCM with key versions in `core/encryption.py`.

The stored format is key version (1 byte) + nonce + ciphertext + tag
(SECURITY §5.2). Old key versions stay readable (SECURITY §5.3).

The column and file helpers bind each value to its place with the
associated data `column|<table>|<column>|<row uuid>` or
`file|<bucket>|<storage path>` (MEMORY D-122).
"""

import logging
import re
from uuid import UUID

import allure
import pytest

from app.core.config import load_settings
from app.core.encryption import (
    AUTHENTICATION_TAG_LENGTH_IN_BYTES,
    CASE_REFERENCE_HASH_KEY_LENGTH_IN_BYTES,
    IDENTITY_HASH_KEY_LENGTH_IN_BYTES,
    KEY_LENGTH_IN_BYTES,
    NONCE_LENGTH_IN_BYTES,
    REACTIVATION_CODE_HASH_KEY_LENGTH_IN_BYTES,
    DecryptionFailedError,
    EncryptionKeys,
    JsonValue,
    _compute_hmac_sha256_hex,
    _encrypt_bytes_with_nonce,
    build_case_reference_lookup_hash,
    build_identity_hash,
    build_reactivation_code_hash,
    decrypt_bytes,
    decrypt_file_content,
    decrypt_json_column_value,
    decrypt_text_column_value,
    encrypt_bytes,
    encrypt_file_content,
    encrypt_json_column_value,
    encrypt_text_column_value,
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

# Invented places for the column and file helpers (MEMORY D-122).
TEST_TABLE_NAME = "users"
TEST_COLUMN_NAME = "first_name_encrypted"
TEST_ROW_ID = UUID("11111111-1111-4111-8111-111111111111")
OTHER_ROW_ID = UUID("22222222-2222-4222-8222-222222222222")
TEST_BUCKET_NAME = "letters"

# Only ids, like a real path: user id / letter id / random uuid (SECURITY §7).
TEST_STORAGE_PATH = (
    "33333333-3333-4333-8333-333333333333/"
    "44444444-4444-4444-8444-444444444444/"
    "55555555-5555-4555-8555-555555555555"
)

# An invented text that holds Bengali letters, for the UTF-8 checks.
TEST_BENGALI_TEXT = "ফর্মটি পূরণ করুন"

# The rule the identity hash tests check (SECURITY §5.4, MEMORY D-124).
IDENTITY_HASH_STORY = "SECURITY §5.4"

# The rule the case reference hash tests check, with an invented key and
# invented ids (SECURITY §5.6, MEMORY D-382).
CASE_REFERENCE_HASH_STORY = "SECURITY §5.6"
TEST_CASE_REFERENCE_HASH_KEY = bytes([6]) * CASE_REFERENCE_HASH_KEY_LENGTH_IN_BYTES
TEST_CASE_USER_ID = UUID("12345678-1234-5678-1234-567812345678")
TEST_CASE_AUTHORITY_ID = UUID("87654321-4321-8765-4321-876543218765")

# The rule the reactivation code hash tests check, and an invented key for them
# (SECURITY §5.5, MEMORY D-196).
REACTIVATION_CODE_HASH_STORY = "SECURITY §5.5"
TEST_REACTIVATION_CODE_HASH_KEY = (
    bytes([5]) * REACTIVATION_CODE_HASH_KEY_LENGTH_IN_BYTES
)

# Invented identity hash keys. Not real keys.
TEST_IDENTITY_HASH_KEY = bytes([7]) * IDENTITY_HASH_KEY_LENGTH_IN_BYTES
OTHER_TEST_IDENTITY_HASH_KEY = bytes([8]) * IDENTITY_HASH_KEY_LENGTH_IN_BYTES

# An invented, already normalised identity (MEMORY D-123).
TEST_NORMALISED_FIRST_NAME = "anna"
TEST_NORMALISED_LAST_NAME = "mueller"
TEST_NORMALISED_DATE_OF_BIRTH = "1990-05-01"

# An official HMAC-SHA256 test vector, a fixed known answer: RFC 4231,
# section 4.3, Test Case 2. Its key is only 4 bytes, so it tests the pure
# HMAC step, not the 32-byte rule of the settings (MEMORY D-124).
RFC_4231_KEY = b"Jefe"
RFC_4231_MESSAGE = b"what do ya want for nothing?"
RFC_4231_HMAC_SHA256 = (
    "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"
)


def _change_one_byte(value: bytes, position: int) -> bytes:
    # Flip the lowest bit of one byte. This is the smallest possible change.
    changed_value = bytearray(value)
    changed_value[position] ^= 0x01
    return bytes(changed_value)


# The fields that every log record has, taken from a plain record. The
# formatter adds `message` when caplog formats the record, so it is a
# standard field too.
STANDARD_LOG_RECORD_FIELDS = frozenset(
    vars(logging.LogRecord("name", logging.ERROR, "path", 1, "message", None, None))
) | {"message"}


def _get_extra_log_fields(log_record: logging.LogRecord) -> dict[str, object]:
    # Keep only the fields from `extra=...`, so a test can check that the
    # log line holds nothing more than the place (MEMORY D-122).
    return {
        name: value
        for name, value in vars(log_record).items()
        if name not in STANDARD_LOG_RECORD_FIELDS
    }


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


@pytest.mark.parametrize(
    "plaintext",
    ["Erika Mustermann", TEST_BENGALI_TEXT, "Müller-Lüdenscheidt", ""],
    ids=["english", "bengali", "umlauts", "empty_text"],
)
def test_decrypt_text_column_value_returns_text_when_value_comes_from_encrypt(
    plaintext: str,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    encrypted_value = encrypt_text_column_value(
        plaintext,
        TEST_TABLE_NAME,
        TEST_COLUMN_NAME,
        TEST_ROW_ID,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Act
    decrypted_value = decrypt_text_column_value(
        encrypted_value,
        TEST_TABLE_NAME,
        TEST_COLUMN_NAME,
        TEST_ROW_ID,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Assert
    assert decrypted_value == plaintext


def test_encrypt_text_column_value_uses_column_associated_data_when_called() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: the exact format from MEMORY D-122.
    expected_associated_data = (
        f"column|{TEST_TABLE_NAME}|{TEST_COLUMN_NAME}|{TEST_ROW_ID}".encode()
    )

    # Act
    encrypted_value = encrypt_text_column_value(
        TEST_BENGALI_TEXT,
        TEST_TABLE_NAME,
        TEST_COLUMN_NAME,
        TEST_ROW_ID,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Assert: the bytes helper can read it only with exactly this text.
    decrypted_bytes = decrypt_bytes(
        encrypted_value, expected_associated_data, ENCRYPTION_KEYS_WITH_ONE_VERSION
    )
    assert decrypted_bytes == TEST_BENGALI_TEXT.encode()


def test_encrypt_text_column_value_returns_none_when_text_is_none() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    encrypted_value = encrypt_text_column_value(
        None,
        TEST_TABLE_NAME,
        TEST_COLUMN_NAME,
        TEST_ROW_ID,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Assert: an empty column stays empty (MEMORY D-122).
    assert encrypted_value is None


def test_decrypt_text_column_value_returns_none_when_value_is_none() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    decrypted_value = decrypt_text_column_value(
        None,
        TEST_TABLE_NAME,
        TEST_COLUMN_NAME,
        TEST_ROW_ID,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Assert
    assert decrypted_value is None


@pytest.mark.parametrize(
    ("table_name", "column_name", "row_id"),
    [
        ("letters", TEST_COLUMN_NAME, TEST_ROW_ID),
        (TEST_TABLE_NAME, "last_name_encrypted", TEST_ROW_ID),
        (TEST_TABLE_NAME, TEST_COLUMN_NAME, OTHER_ROW_ID),
    ],
    ids=["other_table", "other_column", "other_row"],
)
def test_decrypt_text_column_value_fails_when_place_is_different(
    table_name: str, column_name: str, row_id: UUID
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: like a value copied to another place (SECURITY §5.2).
    encrypted_value = encrypt_text_column_value(
        TEST_BENGALI_TEXT,
        TEST_TABLE_NAME,
        TEST_COLUMN_NAME,
        TEST_ROW_ID,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Act and assert
    with pytest.raises(DecryptionFailedError):
        decrypt_text_column_value(
            encrypted_value,
            table_name,
            column_name,
            row_id,
            ENCRYPTION_KEYS_WITH_ONE_VERSION,
        )


def test_decrypt_text_column_value_logs_only_place_when_decryption_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: a value from another row.
    encrypted_value = encrypt_text_column_value(
        TEST_BENGALI_TEXT,
        TEST_TABLE_NAME,
        TEST_COLUMN_NAME,
        OTHER_ROW_ID,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Act
    with (
        caplog.at_level(logging.ERROR, logger="app.core.encryption"),
        pytest.raises(DecryptionFailedError),
    ):
        decrypt_text_column_value(
            encrypted_value,
            TEST_TABLE_NAME,
            TEST_COLUMN_NAME,
            TEST_ROW_ID,
            ENCRYPTION_KEYS_WITH_ONE_VERSION,
        )

    # Assert: one line with only the place (SECURITY §5.2, MEMORY D-122).
    [log_record] = caplog.records
    assert log_record.levelno == logging.ERROR
    assert _get_extra_log_fields(log_record) == {
        "table_name": TEST_TABLE_NAME,
        "column_name": TEST_COLUMN_NAME,
        "row_id": str(TEST_ROW_ID),
    }

    # Assert: no plaintext, no ciphertext and no key in the logged text.
    assert TEST_BENGALI_TEXT not in caplog.text
    assert encrypted_value.hex() not in caplog.text
    assert repr(encrypted_value) not in caplog.text
    assert TEST_KEY.hex() not in caplog.text


@pytest.mark.parametrize(
    ("table_name", "column_name"),
    [
        ("", TEST_COLUMN_NAME),
        ("users|letters", TEST_COLUMN_NAME),
        (TEST_TABLE_NAME, ""),
        (TEST_TABLE_NAME, "first|name"),
    ],
    ids=["empty_table", "table_with_bar", "empty_column", "column_with_bar"],
)
def test_encrypt_text_column_value_raises_value_error_when_name_is_wrong(
    table_name: str, column_name: str
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act and assert: such names could give two places the same text.
    with pytest.raises(ValueError):
        encrypt_text_column_value(
            TEST_BENGALI_TEXT,
            table_name,
            column_name,
            TEST_ROW_ID,
            ENCRYPTION_KEYS_WITH_ONE_VERSION,
        )


@pytest.mark.parametrize(
    "value",
    [
        [TEST_BENGALI_TEXT, "Antrag bis Freitag senden"],
        {"phone": "030 1234567", "contact_person": "Frau Beispiel", "rooms": [1, 2]},
    ],
    ids=["list", "dict"],
)
def test_decrypt_json_column_value_returns_value_when_value_comes_from_encrypt(
    value: JsonValue,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    encrypted_value = encrypt_json_column_value(
        value,
        "letter_explanations",
        "required_actions_encrypted",
        TEST_ROW_ID,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Act
    decrypted_value = decrypt_json_column_value(
        encrypted_value,
        "letter_explanations",
        "required_actions_encrypted",
        TEST_ROW_ID,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Assert
    assert decrypted_value == value


def test_encrypt_json_column_value_writes_compact_utf8_json_when_value_given() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    encrypted_value = encrypt_json_column_value(
        {"actions": [TEST_BENGALI_TEXT], "count": 1},
        TEST_TABLE_NAME,
        TEST_COLUMN_NAME,
        TEST_ROW_ID,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Assert: real Bengali letters and no spaces (MEMORY D-122).
    assert encrypted_value is not None
    json_text = decrypt_text_column_value(
        encrypted_value,
        TEST_TABLE_NAME,
        TEST_COLUMN_NAME,
        TEST_ROW_ID,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )
    assert json_text == f'{{"actions":["{TEST_BENGALI_TEXT}"],"count":1}}'


def test_encrypt_json_column_value_returns_none_when_value_is_none() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    encrypted_value = encrypt_json_column_value(
        None,
        TEST_TABLE_NAME,
        TEST_COLUMN_NAME,
        TEST_ROW_ID,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Assert
    assert encrypted_value is None


def test_decrypt_json_column_value_returns_none_when_value_is_none() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    decrypted_value = decrypt_json_column_value(
        None,
        TEST_TABLE_NAME,
        TEST_COLUMN_NAME,
        TEST_ROW_ID,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Assert
    assert decrypted_value is None


@pytest.mark.parametrize(
    "file_content",
    [b"%PDF-1.7 invented file content", b""],
    ids=["file", "empty_file"],
)
def test_decrypt_file_content_returns_content_when_value_comes_from_encrypt(
    file_content: bytes,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    encrypted_file_content = encrypt_file_content(
        file_content,
        TEST_BUCKET_NAME,
        TEST_STORAGE_PATH,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Act
    decrypted_file_content = decrypt_file_content(
        encrypted_file_content,
        TEST_BUCKET_NAME,
        TEST_STORAGE_PATH,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Assert
    assert decrypted_file_content == file_content


def test_encrypt_file_content_uses_file_associated_data_when_called() -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: the exact format from MEMORY D-122.
    expected_associated_data = f"file|{TEST_BUCKET_NAME}|{TEST_STORAGE_PATH}".encode()

    # Act
    encrypted_file_content = encrypt_file_content(
        TEST_PLAINTEXT,
        TEST_BUCKET_NAME,
        TEST_STORAGE_PATH,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Assert
    decrypted_bytes = decrypt_bytes(
        encrypted_file_content,
        expected_associated_data,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )
    assert decrypted_bytes == TEST_PLAINTEXT


@pytest.mark.parametrize(
    ("bucket_name", "storage_path"),
    [
        ("replies", TEST_STORAGE_PATH),
        (TEST_BUCKET_NAME, TEST_STORAGE_PATH + "-other"),
    ],
    ids=["other_bucket", "other_path"],
)
def test_decrypt_file_content_fails_when_place_is_different(
    bucket_name: str, storage_path: str
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: like a file copied to another bucket or path (MEMORY D-122).
    encrypted_file_content = encrypt_file_content(
        TEST_PLAINTEXT,
        TEST_BUCKET_NAME,
        TEST_STORAGE_PATH,
        ENCRYPTION_KEYS_WITH_ONE_VERSION,
    )

    # Act and assert
    with pytest.raises(DecryptionFailedError):
        decrypt_file_content(
            encrypted_file_content,
            bucket_name,
            storage_path,
            ENCRYPTION_KEYS_WITH_ONE_VERSION,
        )


def test_decrypt_file_content_logs_only_place_when_decryption_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: a file from another bucket.
    encrypted_file_content = encrypt_file_content(
        TEST_PLAINTEXT, "replies", TEST_STORAGE_PATH, ENCRYPTION_KEYS_WITH_ONE_VERSION
    )

    # Act
    with (
        caplog.at_level(logging.ERROR, logger="app.core.encryption"),
        pytest.raises(DecryptionFailedError),
    ):
        decrypt_file_content(
            encrypted_file_content,
            TEST_BUCKET_NAME,
            TEST_STORAGE_PATH,
            ENCRYPTION_KEYS_WITH_ONE_VERSION,
        )

    # Assert: one line with only the place. The path holds only ids, so it
    # may be logged (SECURITY §7, MEMORY D-122).
    [log_record] = caplog.records
    assert log_record.levelno == logging.ERROR
    assert _get_extra_log_fields(log_record) == {
        "bucket_name": TEST_BUCKET_NAME,
        "storage_path": TEST_STORAGE_PATH,
    }

    # Assert: no plaintext, no ciphertext and no key in the logged text.
    assert TEST_PLAINTEXT.decode() not in caplog.text
    assert encrypted_file_content.hex() not in caplog.text
    assert repr(encrypted_file_content) not in caplog.text
    assert TEST_KEY.hex() not in caplog.text


@pytest.mark.parametrize(
    ("bucket_name", "storage_path"),
    [
        ("", TEST_STORAGE_PATH),
        ("letters|replies", TEST_STORAGE_PATH),
        (TEST_BUCKET_NAME, ""),
    ],
    ids=["empty_bucket", "bucket_with_bar", "empty_path"],
)
def test_encrypt_file_content_raises_value_error_when_place_is_wrong(
    bucket_name: str, storage_path: str
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act and assert
    with pytest.raises(ValueError):
        encrypt_file_content(
            TEST_PLAINTEXT, bucket_name, storage_path, ENCRYPTION_KEYS_WITH_ONE_VERSION
        )


def test_compute_hmac_sha256_hex_returns_rfc_result_when_rfc_vector_is_used() -> None:
    allure.dynamic.story(IDENTITY_HASH_STORY)

    # Act
    hmac_hex = _compute_hmac_sha256_hex(RFC_4231_KEY, RFC_4231_MESSAGE)

    # Assert: exactly the official result, so this really is HMAC-SHA256.
    assert hmac_hex == RFC_4231_HMAC_SHA256


def test_build_identity_hash_returns_hmac_of_joined_parts_when_identity_given() -> None:
    allure.dynamic.story(IDENTITY_HASH_STORY)

    # Arrange: the exact text from SECURITY §5.4, in this order.
    expected_hash = _compute_hmac_sha256_hex(
        TEST_IDENTITY_HASH_KEY, b"anna|mueller|1990-05-01"
    )

    # Act
    identity_hash = build_identity_hash(
        TEST_NORMALISED_FIRST_NAME,
        TEST_NORMALISED_LAST_NAME,
        TEST_NORMALISED_DATE_OF_BIRTH,
        TEST_IDENTITY_HASH_KEY,
    )

    # Assert
    assert identity_hash == expected_hash


def test_build_identity_hash_returns_64_lowercase_hex_characters_when_called() -> None:
    allure.dynamic.story(IDENTITY_HASH_STORY)

    # Act
    identity_hash = build_identity_hash(
        TEST_NORMALISED_FIRST_NAME,
        TEST_NORMALISED_LAST_NAME,
        TEST_NORMALISED_DATE_OF_BIRTH,
        TEST_IDENTITY_HASH_KEY,
    )

    # Assert: the form of the `identity_hash` column (MEMORY D-124).
    assert re.fullmatch(r"[0-9a-f]{64}", identity_hash) is not None


def test_build_identity_hash_returns_same_hash_when_same_identity_given_twice() -> None:
    allure.dynamic.story(IDENTITY_HASH_STORY)

    # Act
    first_hash = build_identity_hash(
        TEST_NORMALISED_FIRST_NAME,
        TEST_NORMALISED_LAST_NAME,
        TEST_NORMALISED_DATE_OF_BIRTH,
        TEST_IDENTITY_HASH_KEY,
    )
    second_hash = build_identity_hash(
        TEST_NORMALISED_FIRST_NAME,
        TEST_NORMALISED_LAST_NAME,
        TEST_NORMALISED_DATE_OF_BIRTH,
        TEST_IDENTITY_HASH_KEY,
    )

    # Assert: the duplicate check needs the same hash for the same person.
    assert first_hash == second_hash


@pytest.mark.parametrize(
    ("first_name", "last_name", "date_of_birth"),
    [
        ("anne", "mueller", "1990-05-01"),
        ("anna", "mueller schmidt", "1990-05-01"),
        ("anna", "mueller", "1990-05-02"),
        ("mueller", "anna", "1990-05-01"),
    ],
    ids=["other_first_name", "other_last_name", "other_date", "names_swapped"],
)
def test_build_identity_hash_returns_other_hash_when_one_part_differs(
    first_name: str, last_name: str, date_of_birth: str
) -> None:
    allure.dynamic.story(IDENTITY_HASH_STORY)

    # Arrange
    original_hash = build_identity_hash(
        TEST_NORMALISED_FIRST_NAME,
        TEST_NORMALISED_LAST_NAME,
        TEST_NORMALISED_DATE_OF_BIRTH,
        TEST_IDENTITY_HASH_KEY,
    )

    # Act
    other_hash = build_identity_hash(
        first_name, last_name, date_of_birth, TEST_IDENTITY_HASH_KEY
    )

    # Assert: the order counts too, so swapped names are another person.
    assert other_hash != original_hash


def test_build_identity_hash_returns_other_hash_when_key_differs() -> None:
    allure.dynamic.story(IDENTITY_HASH_STORY)

    # Act
    first_hash = build_identity_hash(
        TEST_NORMALISED_FIRST_NAME,
        TEST_NORMALISED_LAST_NAME,
        TEST_NORMALISED_DATE_OF_BIRTH,
        TEST_IDENTITY_HASH_KEY,
    )
    other_key_hash = build_identity_hash(
        TEST_NORMALISED_FIRST_NAME,
        TEST_NORMALISED_LAST_NAME,
        TEST_NORMALISED_DATE_OF_BIRTH,
        OTHER_TEST_IDENTITY_HASH_KEY,
    )

    # Assert: without the right key, nobody gets the same hash.
    assert first_hash != other_key_hash


@pytest.mark.parametrize(
    ("first_name", "last_name", "date_of_birth", "part_name", "bad_value"),
    [
        ("", "mueller", "1990-05-01", "first name", ""),
        ("an|na", "mueller", "1990-05-01", "first name", "an|na"),
        ("anna", "", "1990-05-01", "last name", ""),
        ("anna", "muel|ler", "1990-05-01", "last name", "muel|ler"),
        ("anna", "mueller", "", "date of birth", ""),
        ("anna", "mueller", "1990|05|01", "date of birth", "1990|05|01"),
    ],
    ids=[
        "empty_first_name",
        "first_name_with_bar",
        "empty_last_name",
        "last_name_with_bar",
        "empty_date",
        "date_with_bar",
    ],
)
def test_build_identity_hash_raises_value_error_when_part_is_empty_or_has_bar(
    first_name: str,
    last_name: str,
    date_of_birth: str,
    part_name: str,
    bad_value: str,
) -> None:
    allure.dynamic.story(IDENTITY_HASH_STORY)

    # Act
    with pytest.raises(
        ValueError, match=f"The {part_name} must not"
    ) as error_information:
        build_identity_hash(
            first_name, last_name, date_of_birth, TEST_IDENTITY_HASH_KEY
        )

    # Assert: the message names the part, never its value (RULES §7).
    if bad_value:
        assert bad_value not in str(error_information.value)


@pytest.mark.parametrize(
    "date_of_birth",
    [
        "1990-5-1",
        "01.05.1990",
        "19900501",
        "1990-05-01T00:00:00",
        "1990-05-01\n",
        " 1990-05-01",
        "১৯৯০-০৫-০১",
    ],
    ids=[
        "no_leading_zeros",
        "german_form",
        "no_hyphens",
        "with_time",
        "line_break_at_end",
        "space_at_start",
        "bengali_digits",
    ],
)
def test_build_identity_hash_raises_value_error_when_date_form_is_wrong(
    date_of_birth: str,
) -> None:
    allure.dynamic.story(IDENTITY_HASH_STORY)

    # Act and assert: a wrong form would silently give another hash
    # (MEMORY D-124).
    with pytest.raises(ValueError, match="must have the form YYYY-MM-DD"):
        build_identity_hash(
            TEST_NORMALISED_FIRST_NAME,
            TEST_NORMALISED_LAST_NAME,
            date_of_birth,
            TEST_IDENTITY_HASH_KEY,
        )


def test_build_reactivation_code_hash_returns_expected_hmac_when_inputs_are_known() -> (
    None
):
    allure.dynamic.story(REACTIVATION_CODE_HASH_STORY)

    # Arrange: the exact text from SECURITY §5.5: prefix, user id, code.
    expected_hash = _compute_hmac_sha256_hex(
        TEST_REACTIVATION_CODE_HASH_KEY,
        b"reactivation:12345678-1234-5678-1234-567812345678:123456",
    )

    # Act
    code_hash = build_reactivation_code_hash(
        UUID("12345678-1234-5678-1234-567812345678"),
        "123456",
        TEST_REACTIVATION_CODE_HASH_KEY,
    )

    # Assert
    assert code_hash == expected_hash


def test_build_reactivation_code_hash_differs_when_user_id_differs() -> None:
    allure.dynamic.story(REACTIVATION_CODE_HASH_STORY)

    # Act
    first_hash = build_reactivation_code_hash(
        UUID(int=1), "123456", TEST_REACTIVATION_CODE_HASH_KEY
    )
    second_hash = build_reactivation_code_hash(
        UUID(int=2), "123456", TEST_REACTIVATION_CODE_HASH_KEY
    )

    # Assert
    assert first_hash != second_hash


def _build_case_hash(
    reference_value: str,
    user_id: UUID = TEST_CASE_USER_ID,
    authority_id: UUID = TEST_CASE_AUTHORITY_ID,
    case_reference_hash_key: bytes = TEST_CASE_REFERENCE_HASH_KEY,
) -> str:
    return build_case_reference_lookup_hash(
        reference_value,
        user_id=user_id,
        authority_id=authority_id,
        case_reference_hash_key=case_reference_hash_key,
    )


@pytest.mark.parametrize(
    "reference_value",
    [
        "BG-\u00c4/12345",
        "BG-A\u0308/12345",
        "bg-\u00e4/12345",
        " BG-\u00c4 / 123 45\n",
        "BG-\u00c4/123\u00a045",
        "BG-\u00c4/123\u202f45",
        "\tbg-a\u0308/\u20091 2345",
    ],
    ids=[
        "normalised",
        "decomposed_letter",
        "lower_case",
        "spaces_and_line_break",
        "no_break_space",
        "narrow_no_break_space",
        "all_together",
    ],
)
def test_case_reference_hash_gives_the_known_answer(reference_value: str) -> None:
    allure.dynamic.story(CASE_REFERENCE_HASH_STORY)

    # The answer was computed once without our code, over the text
    # `case-reference:<user id>:<authority id>:BG-Ä/12345`. A change of it would
    # make every stored case unfindable.
    assert _build_case_hash(reference_value) == (
        "a7110cd2c0bdc59d8e9de0efd73ae540ddde0f9fe75864fad9f8fb44cd1bdf2f"
    )


@pytest.mark.parametrize(
    "other_value",
    ["12345", "12-345", "12/3450", "012/345", "12/345."],
    ids=["no_slash", "hyphen", "one_digit_more", "leading_zero", "full_stop"],
)
def test_case_reference_hash_keeps_every_other_character(other_value: str) -> None:
    allure.dynamic.story(CASE_REFERENCE_HASH_STORY)

    # "12/345" and "12345" can be two cases (MEMORY D-382).
    assert _build_case_hash(other_value) != _build_case_hash("12/345")


def test_case_reference_hash_differs_for_another_user_authority_or_key() -> None:
    allure.dynamic.story(CASE_REFERENCE_HASH_STORY)

    # Act
    hashes = {
        _build_case_hash("12/345"),
        _build_case_hash("12/345", user_id=UUID(int=1)),
        _build_case_hash("12/345", authority_id=UUID(int=1)),
        _build_case_hash("12/345", case_reference_hash_key=bytes([7]) * 32),
        # The two ids are not interchangeable.
        _build_case_hash(
            "12/345", user_id=TEST_CASE_AUTHORITY_ID, authority_id=TEST_CASE_USER_ID
        ),
    }

    # Assert
    assert len(hashes) == 5


@pytest.mark.parametrize("empty_value", ["", " \t\n\u00a0"], ids=["empty", "spaces"])
def test_case_reference_hash_refuses_an_empty_value(empty_value: str) -> None:
    allure.dynamic.story(CASE_REFERENCE_HASH_STORY)

    # All letters without a number would else land in one case.
    with pytest.raises(ValueError, match="must not be empty"):
        _build_case_hash(empty_value)
