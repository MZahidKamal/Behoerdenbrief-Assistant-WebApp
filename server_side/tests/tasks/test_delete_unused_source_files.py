"""Task tests: delete the stored PDFs that no knowledge source names (T-187).

The task and the TestDB are real. The storage is a fake, and a test can do
something in the middle of the job, for example save a source.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta
from uuid import uuid4

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge import repository, tasks
from app.integrations.storage.base import StorageBucket, StorageUnavailableError
from tests.support.knowledge_ingestion import (
    IngestionWorld,
    add_source,
    add_stored_file,
    install_ingestion_world,
)
from tests.support.observed_storage_adapter import ObservedStorageAdapter

pytestmark = [allure.feature("knowledge")]

FILE_STORY = "SECURITY §7"
LOGGING_STORY = "RULES §8"

ONE_DAY = timedelta(hours=24)
ONE_SECOND = timedelta(seconds=1)
OLD = timedelta(days=3)


@pytest.fixture
def world(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> IngestionWorld:
    """Give the fakes around the real task, on the empty TestDB."""
    return install_ingestion_world(monkeypatch, worker_runtime_on_test_database)


@pytest.fixture
def storage(world: IngestionWorld) -> ObservedStorageAdapter:
    """Give the storage that the task uses.

    Args:
        world: The fakes around the task.

    Returns:
        The storage, without files.
    """
    observed_storage = ObservedStorageAdapter()
    world.storage = observed_storage
    return observed_storage


def _add_file_with_row(world: IngestionWorld, *, age: timedelta = OLD) -> str:
    storage_path = add_stored_file(world, age=age)
    add_source(world, "pdf", storage_path=storage_path)
    return storage_path


def _run_job() -> None:
    tasks.delete_unused_source_files.apply(throw=True)


def test_file_without_a_row_is_deleted_only_after_24_hours(
    world: IngestionWorld, storage: ObservedStorageAdapter
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange
    add_stored_file(world, age=ONE_DAY + ONE_SECOND)
    young_path = add_stored_file(world, age=ONE_DAY)

    # Act
    _run_job()

    # Assert
    assert storage.list_source_paths() == {young_path}


@pytest.mark.parametrize(
    ("pause", "deleted_count"), [(timedelta(hours=1), 1), (timedelta(days=3), 3)]
)
def test_first_run_after_a_pause_takes_every_old_file(
    world: IngestionWorld,
    storage: ObservedStorageAdapter,
    pause: timedelta,
    deleted_count: int,
) -> None:
    allure.dynamic.story("MEMORY D-284")

    # Arrange: the age at the last run. The last two come during the pause of
    # three days, and only the first of them is older than a day at its end.
    unused_paths = [
        add_stored_file(world, age=timedelta(hours=hours))
        for hours in (23.5, 0, -47, -49)
    ]
    named_paths = {_add_file_with_row(world) for _ in range(4)}
    _run_job()
    assert storage.list_source_paths() == named_paths | set(unused_paths)

    # Act
    world.clock.move_forward(pause)
    _run_job()
    after_first_run = storage.list_source_paths()
    _run_job()

    # Assert: a second run changes nothing.
    assert after_first_run == named_paths | set(unused_paths[deleted_count:])
    assert storage.list_source_paths() == after_first_run


def test_file_that_a_row_names_stays_at_every_age(
    world: IngestionWorld, storage: ObservedStorageAdapter
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange
    named_paths = {
        _add_file_with_row(world, age=age) for age in (timedelta(0), OLD, 100 * OLD)
    }
    add_stored_file(world, age=OLD)

    # Act
    _run_job()

    # Assert
    assert storage.list_source_paths() == named_paths


def test_files_of_other_buckets_are_never_deleted(
    world: IngestionWorld, storage: ObservedStorageAdapter
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange: the same old path in every bucket, and no row names it.
    storage_path = add_stored_file(world, age=OLD)
    other_buckets = set(StorageBucket) - {StorageBucket.SOURCES}
    for bucket in other_buckets:
        storage.files[bucket, storage_path] = b"invented letter"

    # Act
    _run_job()

    # Assert
    assert set(storage.files) == {(bucket, storage_path) for bucket in other_buckets}


@pytest.mark.parametrize(
    "storage_path",
    [
        ".emptyFolderPlaceholder",
        "5f0c8d2e-3b1a-4c6d-9e7f-1a2b3c4d5e6f/.emptyFolderPlaceholder",
        "5f0c8d2e-3b1a-4c6d-9e7f-1a2b3c4d5e6f/merkblatt.pdf",
    ],
)
def test_file_with_another_form_of_path_is_never_deleted(
    world: IngestionWorld, storage: ObservedStorageAdapter, storage_path: str
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange: a person has put this file there. It does not stop the job.
    add_stored_file(world, age=OLD, storage_path=storage_path)
    add_stored_file(world, age=OLD)

    # Act
    _run_job()

    # Assert
    assert storage.list_source_paths() == {storage_path}


@pytest.mark.parametrize(
    ("named_count", "unused_count", "is_stopped"),
    [
        # Under four files, the share says nothing.
        (0, 3, False),
        (0, 4, True),
        # Exactly the half is allowed, and one file more is not.
        (2, 2, False),
        (1, 3, True),
        (2, 3, True),
        # At most 20 files, also when they are a small share.
        (22, 20, False),
        (22, 21, True),
    ],
)
def test_too_many_files_without_a_row_stop_the_cleaning(
    world: IngestionWorld,
    storage: ObservedStorageAdapter,
    caplog: pytest.LogCaptureFixture,
    named_count: int,
    unused_count: int,
    is_stopped: bool,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange
    named_paths = {_add_file_with_row(world) for _ in range(named_count)}
    unused_paths = {add_stored_file(world, age=OLD) for _ in range(unused_count)}

    # Act
    with caplog.at_level(logging.ERROR, logger="app"):
        _run_job()

    # Assert: all or nothing, with one line that has the numbers.
    assert storage.list_source_paths() == (
        named_paths | unused_paths if is_stopped else named_paths
    )
    assert [
        (vars(record).get("file_count"), vars(record).get("unused_file_count"))
        for record in caplog.records
    ] == ([(named_count + unused_count, unused_count)] if is_stopped else [])


def test_young_files_without_a_row_count_for_the_brake_too(
    world: IngestionWorld, storage: ObservedStorageAdapter
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange: only one of three files without a row is old enough.
    _add_file_with_row(world)
    add_stored_file(world, age=OLD)
    for _ in range(2):
        add_stored_file(world, age=timedelta(0))

    # Act
    _run_job()

    # Assert
    assert len(storage.list_source_paths()) == 4


def test_nothing_is_deleted_when_the_storage_cannot_list_its_files(
    world: IngestionWorld, storage: ObservedStorageAdapter
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange: the storage goes down at the end of the list.
    storage_path = add_stored_file(world, age=OLD)

    async def fail() -> None:
        raise StorageUnavailableError("invented problem")

    storage.after_list = fail

    # Act
    with pytest.raises(StorageUnavailableError):
        _run_job()

    # Assert
    assert storage.list_source_paths() == {storage_path}


def _run_after_the_first_look_at_the_rows(
    monkeypatch: pytest.MonkeyPatch, action: Callable[[], Awaitable[None]]
) -> None:
    # The first look asks for all rows, and the second one only for some.
    real_function = repository.list_storage_paths

    async def list_paths_and_act(
        database_session: AsyncSession, *, among: list[str] | None = None
    ) -> set[str]:
        storage_paths = await real_function(database_session, among=among)
        if among is None:
            await action()
        return storage_paths

    monkeypatch.setattr(repository, "list_storage_paths", list_paths_and_act)


def test_file_stays_when_its_row_is_saved_during_the_job(
    world: IngestionWorld,
    storage: ObservedStorageAdapter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange: one of two old files gets its row after the first look.
    late_path = add_stored_file(world, age=OLD)
    add_stored_file(world, age=OLD)

    async def save_row() -> None:
        await asyncio.to_thread(add_source, world, "pdf", storage_path=late_path)

    _run_after_the_first_look_at_the_rows(monkeypatch, save_row)

    # Act
    _run_job()

    # Assert
    assert storage.list_source_paths() == {late_path}


def test_files_are_listed_before_the_rows_are_read(
    world: IngestionWorld, storage: ObservedStorageAdapter
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange: the third file gets its row at the end of the list. A job that
    # has read the rows before sees three of four files without a row and stops.
    named_path = _add_file_with_row(world)
    late_path = add_stored_file(world, age=OLD)
    for _ in range(2):
        add_stored_file(world, age=OLD)

    async def save_row() -> None:
        await asyncio.to_thread(add_source, world, "pdf", storage_path=late_path)

    storage.after_list = save_row

    # Act
    _run_job()

    # Assert
    assert storage.list_source_paths() == {named_path, late_path}


def test_failed_delete_is_done_by_the_next_run(
    world: IngestionWorld, storage: ObservedStorageAdapter
) -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange
    add_stored_file(world, age=OLD)
    named_path = _add_file_with_row(world)
    storage.is_delete_failing = True

    # Act and assert
    with pytest.raises(StorageUnavailableError):
        _run_job()
    assert len(storage.list_source_paths()) == 2

    # Act and assert
    storage.is_delete_failing = False
    _run_job()
    assert storage.list_source_paths() == {named_path}


@pytest.mark.parametrize("is_stopped", [False, True])
def test_cleaning_job_logs_only_numbers(
    world: IngestionWorld,
    storage: ObservedStorageAdapter,
    caplog: pytest.LogCaptureFixture,
    is_stopped: bool,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    storage_paths = [
        add_stored_file(world, age=OLD, storage_path=f"{uuid4()}/{uuid4()}")
        for _ in range(5 if is_stopped else 2)
    ]

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        _run_job()

    # Assert
    assert len(storage.list_source_paths()) == (5 if is_stopped else 0)
    [record] = [record for record in caplog.records if "file_count" in vars(record)]
    assert vars(record).get("unused_file_count") == len(storage_paths)
    logged_text = " ".join(
        f"{record.getMessage()} {vars(record)}" for record in caplog.records
    )
    for storage_path in storage_paths:
        for path_part in storage_path.split("/"):
            assert path_part not in logged_text
