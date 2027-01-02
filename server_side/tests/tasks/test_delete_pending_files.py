"""Task tests: `delete_pending_files` with the TestDB (ARCHITECTURE §7.4).

The task, the service and the database are real. Only the storage is a fake.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from uuid import uuid4

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import create_database_engine, create_session_factory
from app.features.file_deletion import repository, service, tasks
from app.integrations.storage.base import (
    StorageBucket,
    StorageRequestRefusedError,
    StorageUnavailableError,
)
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.pending_files import make_pending_files_older, read_pending_files
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("file_deletion")]

DELETION_STORY = "ARCHITECTURE §7.4"
LATE_FILE_STORY = "MEMORY K-112"
LOG_STORY = "SECURITY §15"

FOLDER = "11111111-1111-4111-8111-111111111111/22222222-2222-4222-8222-222222222222"
PAGE = f"{FOLDER}/33333333-3333-4333-8333-333333333333"
PDF = f"{FOLDER}/44444444-4444-4444-8444-444444444444"


def _build_paths(count: int) -> list[str]:
    return [f"{FOLDER}/{uuid4()}" for _ in range(count)]


@dataclass
class DeletionWorld:
    """The parts around the task, and what is saved."""

    database_url: SecretStr
    storage: ObservedStorageAdapter = field(default_factory=ObservedStorageAdapter)

    def run[ResultType](
        self, function: Callable[[AsyncEngine], Awaitable[ResultType]]
    ) -> ResultType:
        """Run a function with its own engine.

        Args:
            function: Gets the engine.

        Returns:
            The result of the function.
        """

        async def run_with_engine() -> ResultType:
            engine = create_database_engine(self.database_url)
            try:
                return await function(engine)
            finally:
                await engine.dispose()

        return asyncio.run(run_with_engine())

    def add(self, *paths: str, bucket: StorageBucket = StorageBucket.LETTERS) -> None:
        """Save rows that wait, together with their files.

        Args:
            *paths: The places of the files.
            bucket: The bucket of the files.
        """

        async def save(session: AsyncSession) -> None:
            await repository.add_pending_files(session, bucket, paths)

        asyncio.run(use_own_session(self.database_url, save))
        self.store(*paths, bucket=bucket)

    def store(self, *paths: str, bucket: StorageBucket = StorageBucket.LETTERS) -> None:
        """Store files.

        Args:
            *paths: The places of the files.
            bucket: The bucket of the files.
        """
        for path in paths:
            asyncio.run(self.storage.upload_file(bucket, path, b"invented"))

    def make_older(self, age: timedelta) -> None:
        """Move the start of all rows into the past.

        Args:
            age: How much older they become.
        """
        self.run(lambda engine: make_pending_files_older(engine, age))

    def read_rows(self) -> set[tuple[str, str]]:
        """Read which files wait.

        Returns:
            The bucket and the path of each file.
        """
        return self.run(read_pending_files)

    def run_task(self) -> None:
        """Run the real task in this thread."""
        tasks.delete_pending_files.apply(throw=True)


@pytest.fixture
def world(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> DeletionWorld:
    """Put the fake storage behind the real task."""
    deletion_world = DeletionWorld(worker_runtime_on_test_database)
    monkeypatch.setattr(
        tasks, "build_storage_adapter", lambda _settings: deletion_world.storage
    )
    return deletion_world


def test_young_files_are_deleted_once_and_their_rows_stay(world: DeletionWorld) -> None:
    allure.dynamic.story(DELETION_STORY)
    world.add(PAGE)
    world.add(PDF, bucket=StorageBucket.REPLIES)

    world.run_task()
    world.run_task()

    # The second run has nothing to do yet.
    assert world.storage.files == {}
    assert sorted(world.storage.deleted_paths) == [PAGE, PDF]
    assert world.read_rows() == {("letters", PAGE), ("replies", PDF)}


@pytest.mark.parametrize(
    ("age", "is_row_kept"),
    [(timedelta(minutes=59), True), (timedelta(minutes=61), False)],
    ids=["under_one_hour", "over_one_hour"],
)
def test_a_file_that_comes_late_is_deleted_after_one_hour(
    age: timedelta, is_row_kept: bool, world: DeletionWorld
) -> None:
    allure.dynamic.story(LATE_FILE_STORY)

    # Arrange: an upload that was still running stores the file again.
    world.add(PAGE)
    world.run_task()
    world.store(PAGE)
    world.make_older(age)

    # Act
    world.run_task()

    # Assert
    assert ((StorageBucket.LETTERS, PAGE) in world.storage.files) == is_row_kept
    assert world.read_rows() == ({("letters", PAGE)} if is_row_kept else set())


@pytest.mark.parametrize("pause", [timedelta(hours=3), timedelta(days=3)])
def test_an_old_row_that_was_never_deleted_needs_one_run(
    world: DeletionWorld, pause: timedelta
) -> None:
    allure.dynamic.story(DELETION_STORY)

    # The queue and the hourly job were down for a while.
    world.add(PAGE)
    world.make_older(pause)

    world.run_task()

    assert world.storage.files == {}
    assert world.read_rows() == set()


def test_a_missing_file_is_no_error(world: DeletionWorld) -> None:
    allure.dynamic.story(DELETION_STORY)
    world.add(PAGE)
    world.storage.files.clear()
    world.make_older(timedelta(hours=2))

    world.run_task()

    assert world.read_rows() == set()


def test_rows_stay_while_the_storage_is_down(
    world: DeletionWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(DELETION_STORY)

    # Arrange
    world.add(PAGE)
    world.make_older(timedelta(hours=2))
    world.storage.is_delete_failing = True

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        world.run_task()

    # Assert: the next run does it.
    assert world.read_rows() == {("letters", PAGE)}
    assert (StorageBucket.LETTERS, PAGE) in world.storage.files
    logged_values = "".join(str(vars(record)) for record in caplog.records)
    assert "StorageUnavailableError" in logged_values
    assert PAGE not in logged_values

    world.storage.is_delete_failing = False
    world.run_task()
    assert world.storage.files == {}
    assert world.read_rows() == set()


@pytest.mark.parametrize(
    ("error", "expected_call_count"),
    [(StorageRequestRefusedError("refused"), 2), (StorageUnavailableError("down"), 1)],
    ids=["refused", "unavailable"],
)
def test_only_an_outage_stops_the_run(
    error: Exception, expected_call_count: int, world: DeletionWorld
) -> None:
    allure.dynamic.story(DELETION_STORY)

    # Arrange: the first bucket fails, the second one would work.
    world.add(PAGE)
    world.add(PDF, bucket=StorageBucket.REPLIES)
    call_count = 0

    async def fail_first_call() -> None:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise error

    world.storage.before_delete = fail_first_call

    # Act
    world.run_task()

    # Assert
    assert call_count == expected_call_count
    assert (StorageBucket.LETTERS, PAGE) in world.storage.files
    is_pdf_left = (StorageBucket.REPLIES, PDF) in world.storage.files
    assert is_pdf_left == (expected_call_count == 1)


def test_a_worker_that_dies_after_the_file_leaves_the_row(
    world: DeletionWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.9")

    # Arrange: the worker ends between the storage and the database.
    world.add(PAGE)
    world.make_older(timedelta(hours=2))

    async def die(*_arguments: object, **_named_arguments: object) -> None:
        raise RuntimeError("The worker is gone.")

    with monkeypatch.context() as patch:
        patch.setattr(repository, "finish_deletions", die)
        with pytest.raises(RuntimeError):
            world.run_task()
    assert world.storage.files == {}
    assert world.read_rows() == {("letters", PAGE)}

    # Act
    world.run_task()

    # Assert
    assert world.read_rows() == set()


def test_all_batches_are_deleted_in_one_run(
    world: DeletionWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(DELETION_STORY)
    monkeypatch.setattr(service, "PENDING_FILES_PER_BATCH", 2)
    paths = _build_paths(5)
    world.add(*paths)

    world.run_task()

    assert sorted(world.storage.deleted_paths) == sorted(paths)
    assert world.storage.files == {}


def test_two_runs_at_once_never_block_each_other(world: DeletionWorld) -> None:
    allure.dynamic.story("MEMORY D-228")
    world.add(*_build_paths(300))
    world.make_older(timedelta(hours=2))

    async def run_twice(engine: AsyncEngine) -> list[int]:
        session_factory = create_session_factory(engine)
        return await asyncio.gather(
            *(
                service.delete_pending_files(session_factory, world.storage)
                for _ in range(2)
            )
        )

    # Each run finds the files, or the other one has already done the work.
    assert max(world.run(run_twice)) == 300
    assert world.read_rows() == set()


def test_without_rows_the_storage_is_never_asked(
    world: DeletionWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(LOG_STORY)
    world.store(PAGE)

    with caplog.at_level(logging.INFO, logger="app"):
        world.run_task()

    assert world.storage.deleted_paths == []
    assert len(world.storage.files) == 1
    [record] = [record for record in caplog.records if record.name == tasks.__name__]
    assert vars(record).get("deleted_file_count") == 0


def test_the_same_file_twice_gives_one_row_without_an_error(
    world: DeletionWorld,
) -> None:
    allure.dynamic.story(DELETION_STORY)

    # An error text of Postgres would show the path.
    world.add(PAGE, PDF)
    world.storage.files.clear()
    world.add(PAGE)

    assert world.read_rows() == {("letters", PAGE), ("letters", PDF)}
