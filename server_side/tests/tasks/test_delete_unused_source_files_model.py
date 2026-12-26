"""Random task test: the cleaning job compared with a simple model (T-187).

Files and rows come and go, also in the middle of the job, and the storage
sometimes fails. A file that a row names is never deleted.
"""

import asyncio
import random
from datetime import timedelta
from uuid import UUID

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge import repository, tasks
from app.features.knowledge.models import KnowledgeSource
from app.integrations.storage.base import StorageUnavailableError
from tests.support.knowledge_ingestion import (
    IngestionWorld,
    add_source,
    add_stored_file,
    install_ingestion_world,
)
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("knowledge")]

ONE_DAY = timedelta(hours=24)
RUNS_FOR_EACH_SEED = 25


class _FilesAndRows:
    """The simple model: the row of every path, and the ways to change it."""

    def __init__(
        self, world: IngestionWorld, storage: ObservedStorageAdapter, seed: int
    ) -> None:
        self.random_generator = random.Random(seed)  # noqa: S311  (test data)
        self.rows: dict[str, UUID] = {}
        self._world = world
        self._storage = storage

    def add_file_with_row(self) -> None:
        self._save_row(add_stored_file(self._world, age=timedelta(0)))

    def add_file_without_row(self) -> None:
        add_stored_file(self._world, age=timedelta(0))

    def save_a_late_row(self) -> None:
        unused_paths = sorted(self._storage.list_source_paths() - self.rows.keys())
        if unused_paths:
            self._save_row(self.random_generator.choice(unused_paths))

    def delete_a_row(self) -> None:
        # As after a delete that failed in the storage: the file stays.
        if not self.rows:
            return
        source_id = self.rows.pop(self.random_generator.choice(sorted(self.rows)))

        async def delete_source(session: AsyncSession) -> None:
            await session.execute(
                delete(KnowledgeSource).where(KnowledgeSource.id == source_id)
            )

        asyncio.run(use_own_session(self._world.database_url, delete_source))

    def _save_row(self, storage_path: str) -> None:
        self.rows[storage_path] = add_source(
            self._world, "pdf", storage_path=storage_path
        )

    def change_something(self) -> None:
        change = self.random_generator.choices(
            [
                self.add_file_with_row,
                self.add_file_without_row,
                self.save_a_late_row,
                self.delete_a_row,
            ],
            weights=[5, 1, 1, 3],
        )[0]
        change()


@pytest.mark.parametrize("seed", range(4))
def test_random_cleaning_never_deletes_a_file_that_a_row_names(
    worker_runtime_on_test_database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
    seed: int,
) -> None:
    allure.dynamic.story("SECURITY §7")

    # Arrange
    world = install_ingestion_world(monkeypatch, worker_runtime_on_test_database)
    storage = ObservedStorageAdapter()
    world.storage = storage
    model = _FilesAndRows(world, storage, seed)
    random_generator = model.random_generator

    # The rows as the two looks of the job must find them.
    seen_rows: list[set[str]] = []

    async def change_and_remember_the_rows() -> None:
        if random_generator.random() < 0.4:
            await asyncio.to_thread(model.change_something)
        seen_rows.append(set(model.rows))

    storage.after_list = change_and_remember_the_rows
    real_list_paths = repository.list_storage_paths

    async def list_paths_and_change(
        database_session: AsyncSession, *, among: list[str] | None = None
    ) -> set[str]:
        storage_paths = await real_list_paths(database_session, among=among)
        if among is None:
            await change_and_remember_the_rows()
        return storage_paths

    monkeypatch.setattr(repository, "list_storage_paths", list_paths_and_change)
    deleted_count = 0

    for _ in range(4):
        model.add_file_with_row()
    for _ in range(RUNS_FOR_EACH_SEED):
        # Arrange
        for _ in range(2):
            model.change_something()
        world.clock.move_forward(
            random_generator.choice([timedelta(hours=1), timedelta(hours=13), ONE_DAY])
        )
        storage.is_unavailable = random_generator.random() < 0.1
        storage.is_delete_failing = random_generator.random() < 0.1
        now = world.clock.now()
        files_before = storage.list_source_paths()
        seen_rows.clear()

        # Act
        is_failed = False
        try:
            tasks.delete_unused_source_files.apply(throw=True)
        except StorageUnavailableError:
            is_failed = True

        # Assert: exactly what the simple model says is gone.
        deleted_paths = files_before - storage.list_source_paths()
        assert deleted_paths.isdisjoint(model.rows)
        if is_failed:
            assert deleted_paths == set()
            continue
        first_rows, second_rows = seen_rows
        unused_paths = files_before - first_rows
        is_stopped = len(unused_paths) > 20 or (
            len(files_before) >= 4 and 2 * len(unused_paths) > len(files_before)
        )
        expected_paths = {
            path
            for path in unused_paths - second_rows
            if now - storage.creation_times[path] > ONE_DAY
        }
        assert deleted_paths == (set() if is_stopped else expected_paths)
        deleted_count += len(deleted_paths)

    # Assert: the job has really deleted files, and every row has its file.
    assert deleted_count > 0
    assert model.rows.keys() <= storage.list_source_paths()
