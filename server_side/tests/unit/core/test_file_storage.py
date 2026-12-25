"""Unit tests for the encrypted file storage in `app/core/file_storage.py`.

Every test runs with the fake adapter and with the real adapter in front of a
simulated Supabase. No test uses the network.
"""

import logging
import re
import threading
from collections.abc import Awaitable, Callable
from uuid import UUID

import allure
import pytest

from app.core import file_storage
from app.core.encryption import (
    DecryptionFailedError,
    EncryptionKeys,
    decrypt_file_content,
    encrypt_file_content,
)
from app.core.exceptions import TemporaryError
from app.core.file_storage import (
    StorageBucketNotAllowedError,
    build_personal_file_path,
    read_encrypted_file,
    read_public_source_file,
    store_encrypted_file,
    store_encrypted_file_at_path,
    store_public_source_file,
)
from app.integrations.storage.base import (
    StorageBucket,
    StorageFileNotFoundError,
    StorageUnavailableError,
)
from tests.support.storage_under_test import STORAGE_BUILDERS, StorageUnderTest

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
ENCRYPTION_STORY = "SECURITY §5.2"
FILE_STORY = "SECURITY §7"
THREAD_STORY = "RULES §4.3"

# Invented ids, keys and content (RULES §10.2).
USER_ID = UUID("5f0c8d2e-3b1a-4c6d-9e7f-1a2b3c4d5e6f")
LETTER_ID = UUID("0b9d6a51-7c2e-4f83-a1d4-6e5f7a8b9c0d")
AUTHORITY_ID = UUID("e7c4b3a2-1f0e-4d9c-8b7a-6f5e4d3c2b1a")
OLD_KEYS = EncryptionKeys(keys_by_version={1: b"\x01" * 32}, current_version=1)
KEYS = EncryptionKeys(
    keys_by_version={1: b"\x01" * 32, 2: b"\x02" * 32}, current_version=2
)
CONTENT = b"Invented letter page of an invented person"
TEN_MEBIBYTES = 10 * 1024 * 1024

# Key version (1), nonce (12) and tag (16) (SECURITY §5.2).
ENCRYPTION_OVERHEAD_IN_BYTES = 29

UUID_4 = "[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"

# Each encrypted bucket with the letter id that it needs, and its folder.
ENCRYPTED_BUCKETS = [
    (StorageBucket.LETTERS, LETTER_ID, f"{USER_ID}/{LETTER_ID}"),
    (StorageBucket.REPLIES, LETTER_ID, f"{USER_ID}/{LETTER_ID}"),
    (StorageBucket.EXPORTS, None, f"{USER_ID}"),
]


@pytest.fixture(params=list(STORAGE_BUILDERS))
def storage(request: pytest.FixtureRequest) -> StorageUnderTest:
    """Give each adapter with an empty storage.

    Args:
        request: Holds the name of the adapter for this run.

    Returns:
        The adapter and the storage behind it.
    """
    return STORAGE_BUILDERS[request.param]()


async def _store_letter_page(
    storage: StorageUnderTest,
    file_content: bytes = CONTENT,
    encryption_keys: EncryptionKeys = KEYS,
) -> str:
    return await store_encrypted_file(
        file_content,
        StorageBucket.LETTERS,
        user_id=USER_ID,
        letter_id=LETTER_ID,
        storage_adapter=storage.adapter,
        encryption_keys=encryption_keys,
    )


async def _read_file(
    storage: StorageUnderTest,
    storage_path: str,
    bucket: StorageBucket = StorageBucket.LETTERS,
    encryption_keys: EncryptionKeys = KEYS,
) -> bytes:
    return await read_encrypted_file(
        bucket,
        storage_path,
        storage_adapter=storage.adapter,
        encryption_keys=encryption_keys,
    )


@pytest.mark.parametrize(("bucket", "letter_id", "folder"), ENCRYPTED_BUCKETS)
async def test_store_encrypted_file_builds_the_path_of_its_bucket(
    storage: StorageUnderTest,
    bucket: StorageBucket,
    letter_id: UUID | None,
    folder: str,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Act
    storage_path = await store_encrypted_file(
        CONTENT,
        bucket,
        user_id=USER_ID,
        letter_id=letter_id,
        storage_adapter=storage.adapter,
        encryption_keys=KEYS,
    )

    # Assert
    assert re.fullmatch(f"{folder}/{UUID_4}", storage_path) is not None
    assert list(storage.state.files) == [(bucket, storage_path)]


@pytest.mark.parametrize(("bucket", "letter_id", "folder"), ENCRYPTED_BUCKETS)
async def test_store_encrypted_file_never_stores_the_original_bytes(
    storage: StorageUnderTest,
    bucket: StorageBucket,
    letter_id: UUID | None,
    folder: str,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    await store_encrypted_file(
        CONTENT,
        bucket,
        user_id=USER_ID,
        letter_id=letter_id,
        storage_adapter=storage.adapter,
        encryption_keys=KEYS,
    )

    # Assert: version byte of the current key, and nothing readable.
    [stored_bytes] = storage.state.files.values()
    assert CONTENT not in stored_bytes
    assert b"Invented" not in stored_bytes
    assert len(stored_bytes) == len(CONTENT) + ENCRYPTION_OVERHEAD_IN_BYTES
    assert stored_bytes[0] == 2


@pytest.mark.parametrize(
    "content",
    [b"", CONTENT, bytes(range(256)) * (TEN_MEBIBYTES // 256)],
    ids=["empty", "small", "10_mb"],
)
async def test_read_encrypted_file_gives_the_original_bytes(
    storage: StorageUnderTest, content: bytes
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    storage_path = await _store_letter_page(storage, content)
    read_content = await _read_file(storage, storage_path)

    # Assert: a plain bool, because a diff of 10 MB would be very slow.
    is_equal = read_content == content
    assert is_equal


async def test_same_content_gives_other_bytes_and_paths_when_stored_twice(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Act
    first_path = await _store_letter_page(storage)
    second_path = await _store_letter_page(storage)

    # Assert
    first_bytes, second_bytes = storage.state.files.values()
    assert first_path != second_path
    assert first_bytes != second_bytes


async def test_read_encrypted_file_opens_a_file_with_an_older_key_version(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story("SECURITY §5.3")

    # Arrange: stored before the new key was added.
    storage_path = await _store_letter_page(storage, encryption_keys=OLD_KEYS)

    # Act
    read_content = await _read_file(storage, storage_path)

    # Assert
    assert storage.state.files[StorageBucket.LETTERS, storage_path][0] == 1
    assert read_content == CONTENT


# The position of the changed byte: version, nonce, ciphertext and tag.
@pytest.mark.parametrize("position", [0, 1, 13, -1])
async def test_read_encrypted_file_fails_when_one_byte_was_changed(
    storage: StorageUnderTest, position: int
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    storage_path = await _store_letter_page(storage)
    changed_bytes = bytearray(storage.state.files[StorageBucket.LETTERS, storage_path])
    changed_bytes[position] ^= 1
    storage.state.files[StorageBucket.LETTERS, storage_path] = bytes(changed_bytes)

    # Act
    with pytest.raises(DecryptionFailedError) as raised:
        await _read_file(storage, storage_path)

    # Assert
    assert not isinstance(raised.value, TemporaryError)


async def test_read_encrypted_file_fails_when_file_is_under_another_path(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: the file of one letter lies under the path of another one.
    first_path = await _store_letter_page(storage)
    second_path = await _store_letter_page(storage, b"another invented page")
    storage.state.files[StorageBucket.LETTERS, second_path] = storage.state.files[
        StorageBucket.LETTERS, first_path
    ]

    # Act and assert
    with pytest.raises(DecryptionFailedError):
        await _read_file(storage, second_path)


async def test_read_encrypted_file_fails_when_file_is_in_another_bucket(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: the same path in another bucket.
    storage_path = await _store_letter_page(storage)
    storage.state.files[StorageBucket.REPLIES, storage_path] = storage.state.files[
        StorageBucket.LETTERS, storage_path
    ]

    # Act and assert
    with pytest.raises(DecryptionFailedError):
        await _read_file(storage, storage_path, StorageBucket.REPLIES)


async def test_failed_decryption_logs_no_content_and_no_key(
    storage: StorageUnderTest, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange: a stored file that was never encrypted.
    storage_path = f"{USER_ID}/{LETTER_ID}/{AUTHORITY_ID}"
    storage.state.files[StorageBucket.LETTERS, storage_path] = CONTENT

    # Act
    with (
        caplog.at_level(logging.DEBUG, logger="app"),
        pytest.raises(DecryptionFailedError) as raised,
    ):
        await _read_file(storage, storage_path)

    # Assert: one line, with only the place of the file (MEMORY D-122).
    [record] = caplog.records
    assert record.levelno == logging.ERROR
    assert "Invented" not in str(vars(record)) + repr(raised.value)
    assert repr(KEYS.keys_by_version[2]) not in str(vars(record))


EncryptedCall = Callable[[StorageUnderTest], Awaitable[object]]

# A storage error passes through both directions of the helper.
STORE_AND_READ_CALLS: dict[str, EncryptedCall] = {
    "store": lambda storage: _store_letter_page(storage),
    "read": lambda storage: _read_file(
        storage, f"{USER_ID}/{LETTER_ID}/{AUTHORITY_ID}"
    ),
}


@pytest.mark.parametrize("call_name", list(STORE_AND_READ_CALLS))
async def test_encrypted_file_helper_passes_on_an_unavailable_storage(
    storage: StorageUnderTest, call_name: str
) -> None:
    allure.dynamic.story("RULES §7")

    # Arrange
    storage.state.is_unavailable = True

    # Act and assert
    with pytest.raises(StorageUnavailableError):
        await STORE_AND_READ_CALLS[call_name](storage)


async def test_read_encrypted_file_passes_on_a_missing_file(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story("RULES §7")

    with pytest.raises(StorageFileNotFoundError):
        await STORE_AND_READ_CALLS["read"](storage)


async def test_store_encrypted_file_refuses_the_bucket_for_public_files(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Act
    with pytest.raises(StorageBucketNotAllowedError):
        await store_encrypted_file(
            CONTENT,
            StorageBucket.SOURCES,
            user_id=USER_ID,
            letter_id=None,
            storage_adapter=storage.adapter,
            encryption_keys=KEYS,
        )

    # Assert
    assert storage.state.files == {}


async def test_read_encrypted_file_refuses_the_bucket_for_public_files(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange: a request would raise another error.
    storage.state.is_unavailable = True

    # Act and assert
    with pytest.raises(StorageBucketNotAllowedError):
        await _read_file(storage, f"{AUTHORITY_ID}/{LETTER_ID}", StorageBucket.SOURCES)


@pytest.mark.parametrize(
    ("bucket", "letter_id"),
    [
        (StorageBucket.LETTERS, None),
        (StorageBucket.REPLIES, None),
        (StorageBucket.EXPORTS, LETTER_ID),
    ],
)
async def test_store_encrypted_file_refuses_a_wrong_letter_id(
    storage: StorageUnderTest, bucket: StorageBucket, letter_id: UUID | None
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Act
    with pytest.raises(ValueError, match="letter id"):
        await store_encrypted_file(
            CONTENT,
            bucket,
            user_id=USER_ID,
            letter_id=letter_id,
            storage_adapter=storage.adapter,
            encryption_keys=KEYS,
        )

    # Assert
    assert storage.state.files == {}


@pytest.mark.parametrize(("bucket", "letter_id", "folder"), ENCRYPTED_BUCKETS)
async def test_file_is_stored_encrypted_under_a_path_built_before(
    storage: StorageUnderTest,
    bucket: StorageBucket,
    letter_id: UUID | None,
    folder: str,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: the path is known before anything is stored.
    storage_path = build_personal_file_path(
        bucket, user_id=USER_ID, letter_id=letter_id
    )
    assert re.fullmatch(f"{folder}/{UUID_4}", storage_path) is not None
    assert storage.state.files == {}

    # Act
    await store_encrypted_file_at_path(
        CONTENT,
        bucket,
        storage_path,
        storage_adapter=storage.adapter,
        encryption_keys=KEYS,
    )

    # Assert
    [stored_file] = storage.state.files.items()
    assert stored_file[0] == (bucket, storage_path)
    assert CONTENT not in stored_file[1]
    assert await _read_file(storage, storage_path, bucket) == CONTENT


def test_build_personal_file_path_gives_a_new_path_each_time() -> None:
    allure.dynamic.story(FILE_STORY)

    # Act
    paths = {
        build_personal_file_path(
            StorageBucket.LETTERS, user_id=USER_ID, letter_id=LETTER_ID
        )
        for _ in range(20)
    }

    # Assert
    assert len(paths) == 20


def test_build_personal_file_path_refuses_the_bucket_for_public_files() -> None:
    allure.dynamic.story(FILE_STORY)

    with pytest.raises(StorageBucketNotAllowedError):
        build_personal_file_path(StorageBucket.SOURCES, user_id=USER_ID, letter_id=None)


async def test_store_at_path_refuses_the_bucket_for_public_files(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Act
    with pytest.raises(StorageBucketNotAllowedError):
        await store_encrypted_file_at_path(
            CONTENT,
            StorageBucket.SOURCES,
            f"{AUTHORITY_ID}/{LETTER_ID}",
            storage_adapter=storage.adapter,
            encryption_keys=KEYS,
        )

    # Assert
    assert storage.state.files == {}


async def test_public_source_file_is_stored_as_it_is(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Act
    storage_path = await store_public_source_file(
        CONTENT,
        StorageBucket.SOURCES,
        authority_id=AUTHORITY_ID,
        storage_adapter=storage.adapter,
    )
    read_content = await read_public_source_file(
        StorageBucket.SOURCES, storage_path, storage_adapter=storage.adapter
    )

    # Assert
    assert re.fullmatch(f"{AUTHORITY_ID}/{UUID_4}", storage_path) is not None
    assert storage.state.files == {(StorageBucket.SOURCES, storage_path): CONTENT}
    assert read_content == CONTENT


@pytest.mark.parametrize(
    "bucket", [StorageBucket.LETTERS, StorageBucket.REPLIES, StorageBucket.EXPORTS]
)
async def test_public_source_helpers_refuse_every_bucket_for_personal_data(
    storage: StorageUnderTest, bucket: StorageBucket
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Act
    with pytest.raises(StorageBucketNotAllowedError):
        await store_public_source_file(
            CONTENT, bucket, authority_id=AUTHORITY_ID, storage_adapter=storage.adapter
        )
    with pytest.raises(StorageBucketNotAllowedError):
        await read_public_source_file(
            bucket, f"{AUTHORITY_ID}/{LETTER_ID}", storage_adapter=storage.adapter
        )

    # Assert
    assert storage.state.files == {}


async def test_encryption_and_decryption_run_outside_the_event_loop_thread(
    storage: StorageUnderTest, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(THREAD_STORY)

    # Arrange: note the thread of each call and then do the real work.
    thread_ids: list[int] = []

    def _encrypt(
        file_content: bytes, bucket_name: str, storage_path: str, keys: EncryptionKeys
    ) -> bytes:
        thread_ids.append(threading.get_ident())
        return encrypt_file_content(file_content, bucket_name, storage_path, keys)

    def _decrypt(
        file_content: bytes, bucket_name: str, storage_path: str, keys: EncryptionKeys
    ) -> bytes:
        thread_ids.append(threading.get_ident())
        return decrypt_file_content(file_content, bucket_name, storage_path, keys)

    monkeypatch.setattr(file_storage, "encrypt_file_content", _encrypt)
    monkeypatch.setattr(file_storage, "decrypt_file_content", _decrypt)

    # Act
    storage_path = await _store_letter_page(storage)
    await _read_file(storage, storage_path)

    # Assert
    assert len(thread_ids) == 2
    assert threading.get_ident() not in thread_ids
