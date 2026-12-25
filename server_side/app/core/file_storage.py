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
from typing import Final
from uuid import UUID, uuid4

from app.core.encryption import (
    EncryptionKeys,
    decrypt_file_content,
    encrypt_file_content,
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
