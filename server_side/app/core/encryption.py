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
Repositories use the column helpers, and file storage uses the file helpers.
They build the associated data in one fixed way (MEMORY D-122):
`column|<table>|<column>|<row uuid>` and `file|<bucket>|<storage path>`.

The identity hash for the duplicate check is here too (SECURITY §5.4,
MEMORY D-124): HMAC-SHA256 of the normalised first name, last name and
date of birth, joined with `|`. An HMAC is a hash that needs a secret
key, so nobody without the key can test guesses of names against it.
"""

import hashlib
import hmac
import json
import logging
import re
import secrets
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Self, overload
from uuid import UUID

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

# Separates the parts of the associated data (MEMORY D-122). Table, column
# and bucket names never contain it, so the text can be read only one way.
ASSOCIATED_DATA_SEPARATOR = "|"

# The identity hash key is 32 bytes, the output length of SHA-256
# (MEMORY D-124). The settings check it; this module only defines it.
IDENTITY_HASH_KEY_LENGTH_IN_BYTES = 32

# The reactivation code hash key is 32 bytes, the output length of SHA-256
# (MEMORY D-196). The settings check it; this module only defines it.
REACTIVATION_CODE_HASH_KEY_LENGTH_IN_BYTES = 32

# The case reference hash key is 32 bytes, the output length of SHA-256
# (MEMORY D-382). The settings check it; this module only defines it.
CASE_REFERENCE_HASH_KEY_LENGTH_IN_BYTES = 32

# Joins first name, last name and date of birth (SECURITY §5.4).
IDENTITY_PART_SEPARATOR = "|"

# Starts the hashed text of a reactivation code, so it can never give the same
# text as another HMAC use (SECURITY §5.5, MEMORY D-196).
REACTIVATION_CODE_HASH_PREFIX = "reactivation:"

# The same for a case reference (SECURITY §5.6).
CASE_REFERENCE_HASH_PREFIX = "case-reference:"

# The form of `normalise_date_of_birth`: YYYY-MM-DD. `[0-9]`, not `\d`,
# because `\d` also matches digits of other scripts (MEMORY D-124).
DATE_OF_BIRTH_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

logger = logging.getLogger(__name__)

# Any value that JSON can hold. Lists and dicts can hold more JSON values.
type JsonValue = (
    dict[str, JsonValue] | list[JsonValue] | str | int | float | bool | None
)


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


@overload
def encrypt_text_column_value(
    plaintext: str,
    table_name: str,
    column_name: str,
    row_id: UUID,
    encryption_keys: EncryptionKeys,
) -> bytes: ...
@overload
def encrypt_text_column_value(
    plaintext: None,
    table_name: str,
    column_name: str,
    row_id: UUID,
    encryption_keys: EncryptionKeys,
) -> None: ...
def encrypt_text_column_value(
    plaintext: str | None,
    table_name: str,
    column_name: str,
    row_id: UUID,
    encryption_keys: EncryptionKeys,
) -> bytes | None:
    """Encrypt a text value for a `*_encrypted` column.

    Args:
        plaintext: The text to hide, or `None` for an empty column.
        table_name: The table of the column, for example `users`.
        column_name: The column, for example `first_name_encrypted`.
        row_id: The id of the row that holds the value.
        encryption_keys: The keys; the current version is used.

    Returns:
        The encrypted value, or `None` when `plaintext` is `None`.

    Raises:
        ValueError: The table or column name is empty or contains `|`.
    """
    # An empty column stays empty (MEMORY D-122).
    if plaintext is None:
        return None

    associated_data = _build_column_associated_data(table_name, column_name, row_id)
    return encrypt_bytes(plaintext.encode("utf-8"), associated_data, encryption_keys)


@overload
def decrypt_text_column_value(
    encrypted_value: bytes,
    table_name: str,
    column_name: str,
    row_id: UUID,
    encryption_keys: EncryptionKeys,
) -> str: ...
@overload
def decrypt_text_column_value(
    encrypted_value: None,
    table_name: str,
    column_name: str,
    row_id: UUID,
    encryption_keys: EncryptionKeys,
) -> None: ...
def decrypt_text_column_value(
    encrypted_value: bytes | None,
    table_name: str,
    column_name: str,
    row_id: UUID,
    encryption_keys: EncryptionKeys,
) -> str | None:
    """Decrypt a value from `encrypt_text_column_value`.

    Args:
        encrypted_value: The stored value, or `None` for an empty column.
        table_name: The same table as for encryption.
        column_name: The same column as for encryption.
        row_id: The same row id as for encryption.
        encryption_keys: The keys; the version in the value picks the key.

    Returns:
        The original text, or `None` when `encrypted_value` is `None`.

    Raises:
        ValueError: The table or column name is empty or contains `|`.
        DecryptionFailedError: The value was changed, or it belongs to
            another table, column or row.
    """
    if encrypted_value is None:
        return None

    plaintext = _decrypt_column_bytes(
        encrypted_value, table_name, column_name, row_id, encryption_keys
    )
    return plaintext.decode("utf-8")


def encrypt_json_column_value(
    value: JsonValue,
    table_name: str,
    column_name: str,
    row_id: UUID,
    encryption_keys: EncryptionKeys,
) -> bytes | None:
    """Encrypt a JSON value (a list or dict) for a `*_encrypted` column.

    `None` means an empty column, so a JSON `null` alone is never stored.

    Args:
        value: The value to hide, or `None` for an empty column.
        table_name: The table of the column, for example `letter_explanations`.
        column_name: The column, for example `required_actions_encrypted`.
        row_id: The id of the row that holds the value.
        encryption_keys: The keys; the current version is used.

    Returns:
        The encrypted value, or `None` when `value` is `None`.

    Raises:
        ValueError: The table or column name is empty or contains `|`.
    """
    if value is None:
        return None

    # Real UTF-8 instead of `\u` codes and no spaces keep Bengali text
    # small (MEMORY D-122).
    json_text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return encrypt_text_column_value(
        json_text, table_name, column_name, row_id, encryption_keys
    )


def decrypt_json_column_value(
    encrypted_value: bytes | None,
    table_name: str,
    column_name: str,
    row_id: UUID,
    encryption_keys: EncryptionKeys,
) -> JsonValue:
    """Decrypt a value from `encrypt_json_column_value`.

    Args:
        encrypted_value: The stored value, or `None` for an empty column.
        table_name: The same table as for encryption.
        column_name: The same column as for encryption.
        row_id: The same row id as for encryption.
        encryption_keys: The keys; the version in the value picks the key.

    Returns:
        The original JSON value, or `None` when `encrypted_value` is `None`.

    Raises:
        ValueError: The table or column name is empty or contains `|`.
        DecryptionFailedError: The value was changed, or it belongs to
            another table, column or row.
    """
    if encrypted_value is None:
        return None

    json_text = decrypt_text_column_value(
        encrypted_value, table_name, column_name, row_id, encryption_keys
    )

    # `json.loads` has no exact return type. The value passed the GCM check,
    # so it is the JSON text that we wrote ourselves.
    decoded_value: JsonValue = json.loads(json_text)
    return decoded_value


def reencrypt_column_value(
    encrypted_value: bytes,
    table_name: str,
    column_name: str,
    row_id: UUID,
    encryption_keys: EncryptionKeys,
) -> bytes:
    """Encrypt the value of a column again, with the current key.

    It works on the plain bytes and never reads them as text or JSON, so the
    content stays the same byte for byte (SECURITY §5.3).

    Args:
        encrypted_value: The stored value.
        table_name: The same table as for encryption.
        column_name: The same column as for encryption.
        row_id: The same row id as for encryption.
        encryption_keys: The keys, with the old one of this value.

    Returns:
        The new value. It was opened again and compared with the old one.

    Raises:
        ValueError: The table or column name is empty or contains `|`.
        DecryptionFailedError: The old value cannot be read, or the new one
            does not give the same bytes.
    """
    plaintext = _decrypt_column_bytes(
        encrypted_value, table_name, column_name, row_id, encryption_keys
    )
    associated_data = _build_column_associated_data(table_name, column_name, row_id)
    new_value = encrypt_bytes(plaintext, associated_data, encryption_keys)
    if decrypt_bytes(new_value, associated_data, encryption_keys) != plaintext:
        raise DecryptionFailedError("The new value has other content.")
    return new_value


def encrypt_file_content(
    file_content: bytes,
    bucket_name: str,
    storage_path: str,
    encryption_keys: EncryptionKeys,
) -> bytes:
    """Encrypt a file before it is uploaded to storage (SECURITY §5.2).

    Args:
        file_content: The bytes of the file.
        bucket_name: The bucket, for example `letters`.
        storage_path: The generated path in the bucket (SECURITY §7).
        encryption_keys: The keys; the current version is used.

    Returns:
        The encrypted file content.

    Raises:
        ValueError: The bucket name is empty or contains `|`, or the path
            is empty.
    """
    associated_data = _build_file_associated_data(bucket_name, storage_path)
    return encrypt_bytes(file_content, associated_data, encryption_keys)


def decrypt_file_content(
    encrypted_file_content: bytes,
    bucket_name: str,
    storage_path: str,
    encryption_keys: EncryptionKeys,
) -> bytes:
    """Decrypt a file from `encrypt_file_content` after download.

    Args:
        encrypted_file_content: The bytes from storage.
        bucket_name: The same bucket as for encryption.
        storage_path: The same path as for encryption.
        encryption_keys: The keys; the version in the value picks the key.

    Returns:
        The original file content.

    Raises:
        ValueError: The bucket name is empty or contains `|`, or the path
            is empty.
        DecryptionFailedError: The file was changed, or it belongs to
            another bucket or path.
    """
    associated_data = _build_file_associated_data(bucket_name, storage_path)

    # Log only the bucket and the path. The path holds only ids, never a
    # user file name (SECURITY §5.2, §7, MEMORY D-122).
    try:
        return decrypt_bytes(encrypted_file_content, associated_data, encryption_keys)
    except DecryptionFailedError:
        logger.error(
            "A file could not be decrypted.",
            extra={"bucket_name": bucket_name, "storage_path": storage_path},
        )
        raise


def reencrypt_file_content(
    encrypted_file_content: bytes,
    bucket_name: str,
    *,
    old_path: str,
    new_path: str,
    encryption_keys: EncryptionKeys,
) -> bytes:
    """Encrypt a file again, with the current key and for its new path.

    It logs nothing. The caller logs the row of the file and never its path.

    Args:
        encrypted_file_content: The bytes from storage.
        bucket_name: The bucket of both paths.
        old_path: The path that the file was encrypted for.
        new_path: The path under which the result will be stored.
        encryption_keys: The keys, with the old one of this file.

    Returns:
        The new encrypted content.

    Raises:
        ValueError: The bucket name is empty or contains `|`, or a path is
            empty.
        DecryptionFailedError: The file cannot be read.
    """
    plaintext = decrypt_bytes(
        encrypted_file_content,
        _build_file_associated_data(bucket_name, old_path),
        encryption_keys,
    )
    return encrypt_file_content(plaintext, bucket_name, new_path, encryption_keys)


def have_files_same_content(
    encrypted_file_contents: Mapping[str, bytes],
    bucket_name: str,
    encryption_keys: EncryptionKeys,
) -> bool:
    """Tell whether encrypted files have the same plain content.

    It logs nothing, like `reencrypt_file_content`.

    Args:
        encrypted_file_contents: The bytes from storage by their path.
        bucket_name: The bucket of all paths.
        encryption_keys: The keys; the version in each file picks the key.

    Returns:
        `True` when all contents are equal byte for byte.

    Raises:
        ValueError: The bucket name is empty or contains `|`, or a path is
            empty.
        DecryptionFailedError: A file cannot be read.
    """
    plaintexts = {
        decrypt_bytes(
            content,
            _build_file_associated_data(bucket_name, storage_path),
            encryption_keys,
        )
        for storage_path, content in encrypted_file_contents.items()
    }
    return len(plaintexts) <= 1


def build_identity_hash(
    normalised_first_name: str,
    normalised_last_name: str,
    normalised_date_of_birth: str,
    identity_hash_key: bytes,
) -> str:
    """Build the identity hash for the duplicate check (SECURITY §5.4).

    The parts must already be normalised (MEMORY D-123). The same person
    always gives the same hash with the same key.

    Args:
        normalised_first_name: The result of `normalise_name` for the
            first name.
        normalised_last_name: The result of `normalise_name` for the last
            name.
        normalised_date_of_birth: The result of `normalise_date_of_birth`,
            in the form `YYYY-MM-DD`.
        identity_hash_key: The key from the settings
            (`identity_hash_key.get_secret_value()`). The settings already
            checked its length.

    Returns:
        HMAC-SHA256 as lowercase hex, always 64 characters (MEMORY D-124).

    Raises:
        ValueError: A part is empty or contains `|`, or the date of birth
            is not in the form `YYYY-MM-DD`. The message names the part,
            never its value.
    """
    # A `|` inside a part could make two people give the same text:
    # "a|b" + "c" and "a" + "b|c" both give "a|b|c" (MEMORY D-124).
    # An empty part would make the identity weaker.
    named_parts = (
        ("first name", normalised_first_name),
        ("last name", normalised_last_name),
        ("date of birth", normalised_date_of_birth),
    )
    for part_name, part in named_parts:
        if not part or IDENTITY_PART_SEPARATOR in part:
            raise ValueError(
                f"The {part_name} must not be empty or contain "
                f"'{IDENTITY_PART_SEPARATOR}'."
            )

    # A wrong date form would not fail. It would silently give another
    # hash, and the duplicate check would miss the person (MEMORY D-124).
    # `fullmatch` checks the whole text; a pattern with `$` would still
    # accept a line break at the end.
    if DATE_OF_BIRTH_PATTERN.fullmatch(normalised_date_of_birth) is None:
        raise ValueError("The date of birth must have the form YYYY-MM-DD.")

    # The order is fixed: first name | last name | date of birth
    # (SECURITY §5.4). A change would make all stored hashes useless.
    identity_text = IDENTITY_PART_SEPARATOR.join(
        (normalised_first_name, normalised_last_name, normalised_date_of_birth)
    )
    return _compute_hmac_sha256_hex(identity_hash_key, identity_text.encode("utf-8"))


def build_reactivation_code_hash(
    user_id: UUID, reactivation_code: str, reactivation_code_hash_key: bytes
) -> str:
    """Build the stored hash of a reactivation code (SECURITY §5.5).

    The text `reactivation:<user_id>:<code>` binds the code to its account
    (MEMORY D-196). The user id is a UUID in its fixed text form and the code
    comes last, so two different pairs never give the same text.

    Args:
        user_id: The id of the deleted account that asked for the code.
        reactivation_code: The code that the email sends.
        reactivation_code_hash_key: The key from the settings
            (`reactivation_code_hash_key.get_secret_value()`). The settings
            already checked its length.

    Returns:
        HMAC-SHA256 as lowercase hex, always 64 characters.
    """
    hashed_text = f"{REACTIVATION_CODE_HASH_PREFIX}{user_id}:{reactivation_code}"
    return _compute_hmac_sha256_hex(
        reactivation_code_hash_key, hashed_text.encode("utf-8")
    )


def normalise_case_reference_value(reference_value: str) -> str:
    """Bring a reference number into the form that identifies its case.

    Two numbers with the same form are the same case. Nobody stores or shows
    this form: the user sees the number as it is printed.

    Args:
        reference_value: The number as the header has it.

    Returns:
        The number in NFC, without white space and in upper case.
    """
    # `split` without an argument knows every white space of Unicode, for
    # example the no-break space that a PDF often has inside a number.
    return "".join(unicodedata.normalize("NFC", reference_value).split()).upper()


def build_case_reference_lookup_hash(
    reference_value: str,
    *,
    user_id: UUID,
    authority_id: UUID,
    case_reference_hash_key: bytes,
) -> str:
    """Build the hash that finds a case by its reference number (SECURITY §5.6).

    The text is `case-reference:<user_id>:<authority_id>:<normalised value>`.
    Both ids are UUIDs in their fixed text form and the value comes last, so
    two different inputs never give the same text. The same number of another
    user or at another authority gives another hash.

    The value is normalised here, so nobody can forget it: NFC, all white space
    removed, upper case. Every other character stays, because "12/345" and
    "12345" can be two cases (MEMORY D-382).

    Args:
        reference_value: The number as the header has it.
        user_id: The owner of the case.
        authority_id: The authority of the case.
        case_reference_hash_key: The key from the settings
            (`case_reference_hash_key.get_secret_value()`). The settings
            already checked its length.

    Returns:
        HMAC-SHA256 as lowercase hex, always 64 characters.

    Raises:
        ValueError: The value has only white space. The message never shows it.
    """
    normalised_value = normalise_case_reference_value(reference_value)
    if not normalised_value:
        raise ValueError("The reference value must not be empty.")
    hashed_text = (
        f"{CASE_REFERENCE_HASH_PREFIX}{user_id}:{authority_id}:{normalised_value}"
    )
    return _compute_hmac_sha256_hex(
        case_reference_hash_key, hashed_text.encode("utf-8")
    )


def _decrypt_column_bytes(
    encrypted_value: bytes,
    table_name: str,
    column_name: str,
    row_id: UUID,
    encryption_keys: EncryptionKeys,
) -> bytes:
    associated_data = _build_column_associated_data(table_name, column_name, row_id)

    # Log only where the value is, never the value (SECURITY §5.2). The
    # error goes on to the 500 handler and Sentry (MEMORY D-120).
    try:
        return decrypt_bytes(encrypted_value, associated_data, encryption_keys)
    except DecryptionFailedError:
        logger.error(
            "A column value could not be decrypted.",
            extra={
                "table_name": table_name,
                "column_name": column_name,
                "row_id": str(row_id),
            },
        )
        raise


def _build_column_associated_data(
    table_name: str, column_name: str, row_id: UUID
) -> bytes:
    # The prefix keeps column values and files apart (MEMORY D-122).
    _check_associated_data_name(table_name)
    _check_associated_data_name(column_name)
    parts = ("column", table_name, column_name, str(row_id))
    return ASSOCIATED_DATA_SEPARATOR.join(parts).encode("utf-8")


def _build_file_associated_data(bucket_name: str, storage_path: str) -> bytes:
    # The path is the last part, so a `|` inside it cannot confuse the
    # reading. It still must not be empty.
    _check_associated_data_name(bucket_name)
    if not storage_path:
        raise ValueError("The storage path must not be empty.")
    parts = ("file", bucket_name, storage_path)
    return ASSOCIATED_DATA_SEPARATOR.join(parts).encode("utf-8")


def _check_associated_data_name(name: str) -> None:
    # An empty name or a `|` inside a name would let two different places
    # give the same associated data.
    if not name or ASSOCIATED_DATA_SEPARATOR in name:
        raise ValueError("A name in the associated data must not be empty or hold '|'.")


def _compute_hmac_sha256_hex(key: bytes, message: bytes) -> str:
    # The pure HMAC step, without the project rules. The RFC 4231
    # known-answer test checks this helper with its own short key, so it
    # does not check the key length; the settings do that (MEMORY D-124).
    return hmac.new(key, message, hashlib.sha256).hexdigest()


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
