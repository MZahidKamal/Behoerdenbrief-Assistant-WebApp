"""Unit tests that every storage adapter must pass, the real one and the fake.

Each test runs once per adapter, so the fake can never behave differently from
the real adapter. No test uses the network.
"""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import uuid4

import allure
import httpx
import pytest

from app.core.exceptions import TemporaryError
from app.integrations.storage.base import (
    STORAGE_BUCKET_RULES,
    StorageAdapter,
    StorageAdapterError,
    StorageBucket,
    StorageFileAlreadyExistsError,
    StorageFileNotFoundError,
    StorageFileTooLargeError,
    StoragePathInvalidError,
    StorageRequestRefusedError,
    StorageUnavailableError,
    StoredFile,
)
from app.integrations.storage.supabase import SupabaseStorageAdapter
from tests.support.simulated_supabase_storage import SimulatedSupabaseStorage
from tests.support.storage_under_test import (
    SECRET_KEY,
    STORAGE_BUILDERS,
    SUPABASE_URL,
    StorageUnderTest,
)

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
INTERFACE_STORY = "ARCHITECTURE §8"
FILE_STORY = "SECURITY §7"
ERROR_STORY = "RULES §7"

# Invented ids (RULES §10.2).
USER_ID = "5f0c8d2e-3b1a-4c6d-9e7f-1a2b3c4d5e6f"
LETTER_ID = "0b9d6a51-7c2e-4f83-a1d4-6e5f7a8b9c0d"
FILE_ID = "c3a1f7e8-2d4b-4a69-8f05-9b8c7d6e5f4a"
OTHER_FILE_ID = "d4b2a8f9-3e5c-4b7a-9a16-0c9d8e7f6a5b"

PATH = f"{USER_ID}/{LETTER_ID}/{FILE_ID}"
OTHER_PATH = f"{USER_ID}/{LETTER_ID}/{OTHER_FILE_ID}"
SHORT_PATH = f"{USER_ID}/{FILE_ID}"

CONTENT = b"invented stored bytes"
TEN_MEBIBYTES = 10 * 1024 * 1024

# Each path breaks the form of SECURITY §7 in another way.
INVALID_PATHS = {
    "empty": "",
    "one_part": USER_ID,
    "four_parts": f"{PATH}/{FILE_ID}",
    "parent_folder": f"{USER_ID}/../{FILE_ID}",
    "encoded_parent_folder": f"{USER_ID}/%2e%2e/{FILE_ID}",
    "leading_slash": f"/{PATH}",
    "final_slash": f"{PATH}/",
    "double_slash": f"{USER_ID}//{FILE_ID}",
    "backslash": f"{USER_ID}\\{FILE_ID}",
    "upper_case": PATH.upper(),
    "file_name": f"{USER_ID}/{LETTER_ID}/invented-name.pdf",
    "file_extension": f"{PATH}.pdf",
    "query": f"{PATH}?download=1",
    "line_break": f"{PATH}\n",
    "no_hyphens": f"{USER_ID.replace('-', '')}/{FILE_ID}",
}

AdapterCall = Callable[[StorageAdapter, str], Awaitable[object]]

# One call of each adapter method with one path.
METHOD_CALLS: dict[str, AdapterCall] = {
    "upload_file": lambda adapter, path: adapter.upload_file(
        StorageBucket.LETTERS, path, CONTENT
    ),
    "download_file": lambda adapter, path: adapter.download_file(
        StorageBucket.LETTERS, path
    ),
    "delete_files": lambda adapter, path: adapter.delete_files(
        StorageBucket.LETTERS, [path]
    ),
}


@pytest.fixture(params=list(STORAGE_BUILDERS))
def storage(request: pytest.FixtureRequest) -> StorageUnderTest:
    """Give each adapter with an empty storage.

    Args:
        request: Holds the name of the adapter for this run.

    Returns:
        The adapter and the storage behind it.
    """
    return STORAGE_BUILDERS[request.param]()


def test_adapter_has_every_method_of_the_interface(storage: StorageUnderTest) -> None:
    allure.dynamic.story(INTERFACE_STORY)

    assert isinstance(storage.adapter, StorageAdapter)


@pytest.mark.parametrize("bucket", list(StorageBucket))
@pytest.mark.parametrize("path", [PATH, SHORT_PATH])
async def test_upload_file_stores_the_exact_bytes_when_path_is_free(
    storage: StorageUnderTest, bucket: StorageBucket, path: str
) -> None:
    allure.dynamic.story(FILE_STORY)

    await storage.adapter.upload_file(bucket, path, CONTENT)

    assert storage.state.files == {(bucket, path): CONTENT}


@pytest.mark.parametrize(
    "content", [b"", bytes(range(256)) * (TEN_MEBIBYTES // 256)], ids=["empty", "10_mb"]
)
async def test_file_comes_back_equal_and_is_deleted_when_size_is_special(
    storage: StorageUnderTest, content: bytes
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Act
    await storage.adapter.upload_file(StorageBucket.LETTERS, PATH, content)
    downloaded = await storage.adapter.download_file(StorageBucket.LETTERS, PATH)
    await storage.adapter.delete_files(StorageBucket.LETTERS, [PATH])

    # Assert: `==` alone first, because a diff of 10 MB would be very slow.
    is_equal = downloaded == content
    assert is_equal
    assert storage.state.files == {}


async def test_upload_file_keeps_the_old_file_when_path_exists(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange
    storage.state.files[StorageBucket.LETTERS, PATH] = CONTENT

    # Act
    with pytest.raises(StorageFileAlreadyExistsError) as raised:
        await storage.adapter.upload_file(StorageBucket.LETTERS, PATH, b"new bytes")

    # Assert
    assert not isinstance(raised.value, TemporaryError)
    assert storage.state.files == {(StorageBucket.LETTERS, PATH): CONTENT}


async def test_upload_file_stores_a_second_file_when_bucket_differs(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange
    storage.state.files[StorageBucket.LETTERS, PATH] = CONTENT

    # Act
    await storage.adapter.upload_file(StorageBucket.REPLIES, PATH, b"new bytes")

    # Assert
    assert storage.state.files == {
        (StorageBucket.LETTERS, PATH): CONTENT,
        (StorageBucket.REPLIES, PATH): b"new bytes",
    }


@pytest.mark.parametrize("bucket", [StorageBucket.LETTERS, StorageBucket.REPLIES])
async def test_upload_file_accepts_the_largest_file_and_refuses_one_byte_more(
    storage: StorageUnderTest, bucket: StorageBucket
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange
    max_file_bytes = STORAGE_BUCKET_RULES[bucket].max_file_bytes

    # Act
    await storage.adapter.upload_file(bucket, PATH, bytes(max_file_bytes))
    with pytest.raises(StorageFileTooLargeError) as raised:
        await storage.adapter.upload_file(bucket, OTHER_PATH, bytes(max_file_bytes + 1))

    # Assert
    assert not isinstance(raised.value, TemporaryError)
    assert set(storage.state.files) == {(bucket, PATH)}


async def test_download_file_raises_not_found_when_file_is_missing(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange: the same path in another bucket is another file.
    storage.state.files[StorageBucket.REPLIES, PATH] = CONTENT

    # Act
    with pytest.raises(StorageFileNotFoundError) as raised:
        await storage.adapter.download_file(StorageBucket.LETTERS, PATH)

    # Assert
    assert not isinstance(raised.value, TemporaryError)


async def test_download_file_accepts_the_largest_file_and_refuses_one_byte_more(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange
    bucket = StorageBucket.LETTERS
    max_file_bytes = STORAGE_BUCKET_RULES[bucket].max_file_bytes
    storage.state.files[bucket, PATH] = bytes(max_file_bytes)
    storage.state.files[bucket, OTHER_PATH] = bytes(max_file_bytes + 1)

    # Act
    downloaded = await storage.adapter.download_file(bucket, PATH)
    with pytest.raises(StorageFileTooLargeError) as raised:
        await storage.adapter.download_file(bucket, OTHER_PATH)

    # Assert
    assert len(downloaded) == max_file_bytes
    assert not isinstance(raised.value, TemporaryError)


async def test_delete_files_deletes_only_the_given_files_of_the_bucket(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange
    storage.state.files.update(
        {
            (StorageBucket.LETTERS, PATH): CONTENT,
            (StorageBucket.LETTERS, OTHER_PATH): CONTENT,
            (StorageBucket.LETTERS, SHORT_PATH): CONTENT,
            (StorageBucket.REPLIES, PATH): CONTENT,
        }
    )

    # Act
    await storage.adapter.delete_files(StorageBucket.LETTERS, [PATH, OTHER_PATH])

    # Assert
    assert set(storage.state.files) == {
        (StorageBucket.LETTERS, SHORT_PATH),
        (StorageBucket.REPLIES, PATH),
    }


async def test_delete_files_succeeds_when_some_or_all_files_are_missing(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange
    storage.state.files[StorageBucket.LETTERS, PATH] = CONTENT

    # Act: the first call finds one of two files, the second call finds none.
    await storage.adapter.delete_files(StorageBucket.LETTERS, [OTHER_PATH, PATH])
    await storage.adapter.delete_files(StorageBucket.LETTERS, [OTHER_PATH, PATH])

    # Assert
    assert storage.state.files == {}


async def test_delete_files_sends_no_request_when_list_is_empty(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange: every request would fail now.
    storage.state.is_unavailable = True
    storage.state.files[StorageBucket.LETTERS, PATH] = CONTENT

    # Act
    await storage.adapter.delete_files(StorageBucket.LETTERS, [])

    # Assert
    assert storage.state.files == {(StorageBucket.LETTERS, PATH): CONTENT}


@pytest.mark.parametrize("method_name", list(METHOD_CALLS))
async def test_method_raises_temporary_error_when_storage_is_unavailable(
    storage: StorageUnderTest, method_name: str
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    storage.state.is_unavailable = True

    # Act
    with pytest.raises(StorageAdapterError) as raised:
        await METHOD_CALLS[method_name](storage.adapter, PATH)

    # Assert
    assert isinstance(raised.value, StorageUnavailableError)
    assert isinstance(raised.value, TemporaryError)
    assert PATH not in str(raised.value)


@pytest.mark.parametrize("method_name", list(METHOD_CALLS))
async def test_method_raises_lasting_error_when_storage_refuses_the_request(
    storage: StorageUnderTest, method_name: str
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    storage.state.is_refusing_requests = True

    # Act
    with pytest.raises(StorageAdapterError) as raised:
        await METHOD_CALLS[method_name](storage.adapter, PATH)

    # Assert
    assert not isinstance(raised.value, TemporaryError)
    assert isinstance(raised.value, StorageRequestRefusedError)
    assert PATH not in str(raised.value)


@pytest.mark.parametrize("path_name", list(INVALID_PATHS))
@pytest.mark.parametrize("method_name", list(METHOD_CALLS))
async def test_method_refuses_a_path_when_its_form_is_wrong(
    storage: StorageUnderTest, method_name: str, path_name: str
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange: a request would raise another error, so this also proves that
    # the check comes before the request.
    storage.state.is_unavailable = True
    invalid_path = INVALID_PATHS[path_name]

    # Act
    with pytest.raises(StorageAdapterError) as raised:
        await METHOD_CALLS[method_name](storage.adapter, invalid_path)

    # Assert
    assert isinstance(raised.value, StoragePathInvalidError)
    assert not isinstance(raised.value, TemporaryError)
    assert USER_ID not in str(raised.value).lower()


async def test_list_source_files_gives_every_file_of_sources_with_its_time(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange: a path of another form is listed too, and no other bucket.
    created_at = datetime(2026, 5, 4, 3, 2, 1, tzinfo=UTC)
    source_paths = [PATH, SHORT_PATH, ".emptyFolderPlaceholder"]
    for storage_path in source_paths:
        storage.state.files[StorageBucket.SOURCES, storage_path] = CONTENT
        storage.state.creation_times[storage_path] = created_at
    for bucket in set(StorageBucket) - {StorageBucket.SOURCES}:
        storage.state.files[bucket, OTHER_PATH] = CONTENT

    # Act
    stored_files = await storage.adapter.list_source_files()

    # Assert
    assert stored_files == [
        StoredFile(storage_path=storage_path, created_at=created_at)
        for storage_path in sorted(source_paths)
    ]


@pytest.mark.parametrize("file_count", [0, 1, 2, 3, 6, 7])
async def test_list_source_files_reads_every_page_of_the_real_storage(
    file_count: int,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange: three files fit into one answer.
    state = SimulatedSupabaseStorage(SECRET_KEY.get_secret_value())
    state.largest_page_size = 3
    adapter = SupabaseStorageAdapter(
        SUPABASE_URL, SECRET_KEY, httpx.MockTransport(state.handle_request)
    )
    source_paths = [f"{USER_ID}/{uuid4()}" for _ in range(file_count)]
    state.files.update({(StorageBucket.SOURCES, path): b"" for path in source_paths})

    # Act
    stored_files = await adapter.list_source_files()

    # Assert: each file exactly once.
    assert [file.storage_path for file in stored_files] == sorted(source_paths)


@pytest.mark.parametrize(
    ("state_name", "error_type"),
    [
        ("is_unavailable", StorageUnavailableError),
        ("is_refusing_requests", StorageRequestRefusedError),
    ],
)
async def test_list_source_files_raises_when_the_storage_does_not_work(
    storage: StorageUnderTest, state_name: str, error_type: type[StorageAdapterError]
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    setattr(storage.state, state_name, True)

    # Act and assert
    with pytest.raises(error_type):
        await storage.adapter.list_source_files()


async def test_delete_files_deletes_nothing_when_one_path_is_wrong(
    storage: StorageUnderTest,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange
    storage.state.files[StorageBucket.LETTERS, PATH] = CONTENT

    # Act
    with pytest.raises(StoragePathInvalidError):
        await storage.adapter.delete_files(
            StorageBucket.LETTERS, [PATH, INVALID_PATHS["parent_folder"]]
        )

    # Assert
    assert storage.state.files == {(StorageBucket.LETTERS, PATH): CONTENT}
