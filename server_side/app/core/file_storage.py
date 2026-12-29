"""Store and read files: personal files encrypted, public sources as they are.

Features use these helpers and never upload with the adapter directly. So a
file with personal data cannot be stored without encryption by mistake: the
encrypted helpers refuse the bucket `sources`, and the helpers for public
sources refuse every other bucket (SECURITY §7, MEMORY D-212).

The helpers also build the paths, so a user file name never becomes a part of
a path (SECURITY §7):

- letters and replies: `<user id>/<letter id>/<random uuid>`
- exports: `<user id>/<random uuid>`
- sources: `<authority id>/<random uuid>`

To delete files, a feature calls `delete_files` of the adapter.

This module is in `core/`, because four features need it and it has no
business logic of one feature. It knows the encryption and the adapter; the
adapter itself knows nothing about encryption (ARCHITECTURE §4.1, §5).
"""

import asyncio
from dataclasses import dataclass, field
from typing import Final
from uuid import UUID, uuid4

from app.core.encryption import (
    EncryptionKeys,
    decrypt_file_content,
    encrypt_file_content,
    have_files_same_content,
    reencrypt_file_content,
)
from app.integrations.storage.base import StorageAdapter, StorageBucket

# The only bucket whose files are not encrypted: public official documents.
PUBLIC_FILE_BUCKET: Final = StorageBucket.SOURCES

# The buckets whose files belong to one letter, so the path has a letter id.
LETTER_FILE_BUCKETS: Final = frozenset({StorageBucket.LETTERS, StorageBucket.REPLIES})


class StorageBucketNotAllowedError(Exception):
    """The helper must not be used with this bucket.

    It is a mistake in our code and not a problem of the storage, so it is
    not temporary and no `AppException`.
    """


async def store_encrypted_file(
    file_content: bytes,
    bucket: StorageBucket,
    *,
    user_id: UUID,
    letter_id: UUID | None,
    storage_adapter: StorageAdapter,
    encryption_keys: EncryptionKeys,
) -> str:
    """Encrypt a file with personal data and store it under a new path.

    The storage is not part of the database transaction. When the transaction
    of the caller fails after this call, the caller deletes the file.

    Args:
        file_content: The original bytes of the file.
        bucket: `letters`, `replies` or `exports`.
        user_id: The user that the file belongs to.
        letter_id: The letter that the file belongs to. `None` for an export,
            because it belongs to no letter.
        storage_adapter: Stores the encrypted bytes.
        encryption_keys: The keys; the current version is used.

    Returns:
        The path of the file in the bucket. The caller saves it in its row.

    Raises:
        StorageBucketNotAllowedError: The bucket is `sources`.
        ValueError: The letter id is missing or not allowed for the bucket.
        StorageAdapterError: The storage refuses the file or cannot be
            reached (`StorageUnavailableError`, temporary).
    """
    storage_path = build_personal_file_path(
        bucket, user_id=user_id, letter_id=letter_id
    )
    await store_encrypted_file_at_path(
        file_content,
        bucket,
        storage_path,
        storage_adapter=storage_adapter,
        encryption_keys=encryption_keys,
    )
    return storage_path


def build_personal_file_path(
    bucket: StorageBucket, *, user_id: UUID, letter_id: UUID | None
) -> str:
    """Build a new path for a file with personal data.

    With it, a caller can save the path in its row before it stores the file
    with `store_encrypted_file_at_path`. So a file never exists without a row
    that names it.

    Args:
        bucket: `letters`, `replies` or `exports`.
        user_id: The user that the file belongs to.
        letter_id: The letter that the file belongs to. `None` for an export,
            because it belongs to no letter.

    Returns:
        The path. Its last part is random, so every call gives a new one.

    Raises:
        StorageBucketNotAllowedError: The bucket is `sources`.
        ValueError: The letter id is missing or not allowed for the bucket.
    """
    _check_bucket_is_encrypted(bucket)

    # A letter or reply without its letter id, or an export with one, is a
    # mistake in our code.
    if bucket in LETTER_FILE_BUCKETS:
        if letter_id is None:
            raise ValueError("A letter or reply file needs a letter id.")
        return f"{user_id}/{letter_id}/{uuid4()}"
    if letter_id is not None:
        raise ValueError("An export has no letter id.")
    return f"{user_id}/{uuid4()}"


async def store_encrypted_file_at_path(
    file_content: bytes,
    bucket: StorageBucket,
    storage_path: str,
    *,
    storage_adapter: StorageAdapter,
    encryption_keys: EncryptionKeys,
) -> None:
    """Encrypt a file with personal data and store it under a given path.

    Args:
        file_content: The original bytes of the file.
        bucket: `letters`, `replies` or `exports`.
        storage_path: The path from `build_personal_file_path`. The encryption
            binds the file to it, so it opens under no other path.
        storage_adapter: Stores the encrypted bytes.
        encryption_keys: The keys; the current version is used.

    Raises:
        StorageBucketNotAllowedError: The bucket is `sources`.
        StorageAdapterError: The storage refuses the file or cannot be
            reached (`StorageUnavailableError`, temporary).
    """
    _check_bucket_is_encrypted(bucket)

    # Encryption of a large file keeps the processor busy, so it runs in a
    # thread and the event loop stays free (RULES §4.3).
    encrypted_content = await asyncio.to_thread(
        encrypt_file_content, file_content, bucket.value, storage_path, encryption_keys
    )
    await storage_adapter.upload_file(bucket, storage_path, encrypted_content)


async def read_encrypted_file(
    bucket: StorageBucket,
    storage_path: str,
    *,
    storage_adapter: StorageAdapter,
    encryption_keys: EncryptionKeys,
) -> bytes:
    """Download a file from `store_encrypted_file` and decrypt it.

    The caller checks before that the file belongs to the user.

    Args:
        bucket: The bucket of the file.
        storage_path: The path from `store_encrypted_file`.
        storage_adapter: Reads the encrypted bytes.
        encryption_keys: The keys; the version in the file picks the key.

    Returns:
        The original bytes of the file.

    Raises:
        StorageBucketNotAllowedError: The bucket is `sources`.
        DecryptionFailedError: The file was changed, or it was stored for
            another path or bucket. It is not temporary.
        StorageAdapterError: The file is missing, or the storage refuses the
            request or cannot be reached (`StorageUnavailableError`, temporary).
    """
    _check_bucket_is_encrypted(bucket)
    encrypted_content = await storage_adapter.download_file(bucket, storage_path)
    return await asyncio.to_thread(
        decrypt_file_content,
        encrypted_content,
        bucket.value,
        storage_path,
        encryption_keys,
    )


@dataclass(frozen=True, kw_only=True)
class ReencryptedFile:
    """A file with its old and its new encryption, before the new one is stored.

    Attributes:
        bucket: The bucket of both paths.
        old_path: Where the file is.
        new_path: Where the copy with the current key goes.
        old_content: The encrypted bytes under the old path.
        new_content: The encrypted bytes for the new path.
    """

    bucket: StorageBucket
    # No part of it is shown: a path holds the id of the user.
    old_path: str = field(repr=False)
    new_path: str = field(repr=False)
    old_content: bytes = field(repr=False)
    new_content: bytes = field(repr=False)


class StoredFileDiffersError(Exception):
    """The storage gave back other content than it was given."""


def build_path_beside(storage_path: str) -> str:
    """Build a new path in the folder of a file.

    Args:
        storage_path: The path of the file.

    Returns:
        A path with the same folder and a new random name.
    """
    folder, _separator, _name = storage_path.rpartition("/")
    return f"{folder}/{uuid4()}"


async def reencrypt_stored_file(
    bucket: StorageBucket,
    old_path: str,
    new_path: str,
    *,
    storage_adapter: StorageAdapter,
    encryption_keys: EncryptionKeys,
) -> ReencryptedFile:
    """Read a file and encrypt it with the current key. It stores nothing.

    Args:
        bucket: The bucket of the file.
        old_path: Where the file is.
        new_path: The path from `build_path_beside`.
        storage_adapter: Reads the encrypted bytes.
        encryption_keys: The keys, with the old one of this file.

    Returns:
        The file with both encryptions.

    Raises:
        StorageBucketNotAllowedError: The bucket is `sources`.
        DecryptionFailedError: The file cannot be read.
        StorageAdapterError: The file is missing, or the storage refuses the
            request or cannot be reached (`StorageUnavailableError`, temporary).
    """
    _check_bucket_is_encrypted(bucket)
    old_content = await storage_adapter.download_file(bucket, old_path)
    new_content = await asyncio.to_thread(
        reencrypt_file_content,
        old_content,
        bucket.value,
        old_path=old_path,
        new_path=new_path,
        encryption_keys=encryption_keys,
    )
    return ReencryptedFile(
        bucket=bucket,
        old_path=old_path,
        new_path=new_path,
        old_content=old_content,
        new_content=new_content,
    )


async def store_reencrypted_file(
    file: ReencryptedFile,
    *,
    storage_adapter: StorageAdapter,
    encryption_keys: EncryptionKeys,
) -> None:
    """Store the copy, read it back and compare it with the old file.

    Args:
        file: The file from `reencrypt_stored_file`.
        storage_adapter: Stores and reads the encrypted bytes.
        encryption_keys: The keys, with the old one of this file.

    Raises:
        DecryptionFailedError: The stored copy cannot be read.
        StoredFileDiffersError: The stored copy has other content.
        StorageAdapterError: The storage refuses the file or cannot be
            reached (`StorageUnavailableError`, temporary).
    """
    await storage_adapter.upload_file(file.bucket, file.new_path, file.new_content)
    stored_content = await storage_adapter.download_file(file.bucket, file.new_path)
    is_same_content = await asyncio.to_thread(
        have_files_same_content,
        {file.old_path: file.old_content, file.new_path: stored_content},
        file.bucket.value,
        encryption_keys,
    )
    if not is_same_content:
        raise StoredFileDiffersError("The stored copy has other content.")


async def store_public_source_file(
    file_content: bytes,
    bucket: StorageBucket,
    *,
    authority_id: UUID,
    storage_adapter: StorageAdapter,
) -> str:
    """Store the PDF of a public official document, without encryption.

    Args:
        file_content: The bytes of the PDF.
        bucket: Only `sources`. The caller names it, so its code shows that
            this file is stored without encryption.
        authority_id: The authority that the source belongs to.
        storage_adapter: Stores the bytes.

    Returns:
        The path of the file in the bucket.

    Raises:
        StorageBucketNotAllowedError: The bucket is not `sources`.
        StorageAdapterError: The storage refuses the file or cannot be
            reached (`StorageUnavailableError`, temporary).
    """
    _check_bucket_is_public(bucket)
    storage_path = f"{authority_id}/{uuid4()}"
    await storage_adapter.upload_file(bucket, storage_path, file_content)
    return storage_path


async def read_public_source_file(
    bucket: StorageBucket, storage_path: str, *, storage_adapter: StorageAdapter
) -> bytes:
    """Download a file from `store_public_source_file`.

    Args:
        bucket: Only `sources`.
        storage_path: The path from `store_public_source_file`.
        storage_adapter: Reads the bytes.

    Returns:
        The bytes of the PDF.

    Raises:
        StorageBucketNotAllowedError: The bucket is not `sources`.
        StorageAdapterError: The file is missing, or the storage refuses the
            request or cannot be reached (`StorageUnavailableError`, temporary).
    """
    _check_bucket_is_public(bucket)
    return await storage_adapter.download_file(bucket, storage_path)


def _check_bucket_is_encrypted(bucket: StorageBucket) -> None:
    if bucket == PUBLIC_FILE_BUCKET:
        raise StorageBucketNotAllowedError(
            "The bucket for public sources is not for encrypted files."
        )


def _check_bucket_is_public(bucket: StorageBucket) -> None:
    if bucket != PUBLIC_FILE_BUCKET:
        raise StorageBucketNotAllowedError(
            "Files with personal data must be stored encrypted."
        )
