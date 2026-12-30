"""Task tests: the job for a new key reads each table in windows (SECURITY §5.3).

One statement looks at a few rows only, so a very large table cannot block the
end of a run. No row may get lost at the edge of a window.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.key_rotation import FoundFile, RotatedFiles, find_window_end
from app.features.letters import repository as letters_repository
from app.features.letters.key_rotation_service import LETTER_PAGE_FILES
from app.features.replies.key_rotation_service import REPLY_DOCUMENT_FILES
from app.key_rotation import columns as rotation_columns
from app.key_rotation import files as rotation_files
from app.key_rotation.progress import StepResult
from app.worker import maintenance_tasks
from app.worker.task_base import run_async
from tests.support.data_exports import (
    encrypt_text,
    save_empty_account,
    save_letter_with_pages,
)
from tests.support.key_rotation import (
    ONLY_NEW_KEY,
    KeyRotationWorld,
    install_key_rotation_world,
    read_final_numbers,
    save_document,
)

pytestmark = [allure.feature("server"), allure.story("SECURITY §5.3")]

ROWS_PER_WINDOW = "app.core.key_rotation.ROWS_PER_WINDOW"
ROWS_PER_BATCH = "app.key_rotation.columns.ROWS_PER_BATCH"

# A user without an address has three encrypted values.
VALUES_PER_USER = 3


@pytest.fixture
def world(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> KeyRotationWorld:
    """Put the test parts around the real task."""
    return install_key_rotation_world(monkeypatch, worker_runtime_on_test_database)


def _save_account(world: KeyRotationWorld, number: int) -> UUID:
    # The number decides the place in the order of the ids.
    user_id = UUID(int=number)
    texts = {
        "first_name_encrypted": "Rahim",
        "last_name_encrypted": "Uddin",
        "date_of_birth_encrypted": "1990-05-17",
    }
    return save_empty_account(
        world,
        id=user_id,
        **{
            column_name: encrypt_text("users", column_name, user_id, plain_text)
            for column_name, plain_text in texts.items()
        },
    )


def _give_new_key(world: KeyRotationWorld, user_ids: list[UUID]) -> None:
    # The job looks only at the first byte, so the rest can be invented.
    world.execute(
        "UPDATE users SET first_name_encrypted = '\\x02'::bytea, "
        "last_name_encrypted = '\\x02'::bytea, "
        "date_of_birth_encrypted = '\\x02'::bytea WHERE id = ANY(:ids)",
        ids=user_ids,
    )


def _walk(step: Callable[..., Awaitable[StepResult]], *arguments: Any) -> StepResult:
    # Calls one step until no row is left, as `run_part` does. Returns the sums.
    async def walk(_session: AsyncSession) -> StepResult:
        tools = maintenance_tasks.build_key_rotation_tools(get_settings())
        named_arguments: dict[str, Any] = (
            {"tools": tools}
            if step in (rotation_files.change_next_file, rotation_files.count_next_file)
            else {
                "session_factory": tools.session_factory,
                "encryption_keys": tools.encryption_keys,
            }
        )
        changed_count = still_old_count = unreadable_count = 0
        after_id: UUID | None = None
        for _ in range(100):
            result = await step(*arguments, after_id, **named_arguments)
            changed_count += result.changed_count
            still_old_count += result.still_old_count
            unreadable_count += result.unreadable_count
            if result.last_id is None:
                return StepResult(
                    changed_count=changed_count,
                    still_old_count=still_old_count,
                    unreadable_count=unreadable_count,
                )
            assert after_id is None or result.last_id > after_id
            after_id = result.last_id
        raise AssertionError("The step has no end.")

    return run_async(walk, timeout_seconds=60)


def _get_users_table() -> rotation_columns.EncryptedTable:
    [users_table] = [
        table
        for table in rotation_columns.list_encrypted_tables()
        if table.table.name == "users"
    ]
    return users_table


@pytest.mark.parametrize(
    "old_places",
    [[], [4], [0], [0, 1, 2, 3, 4], [1, 2]],
    ids=["none", "last", "first", "all", "middle"],
)
@pytest.mark.parametrize(
    ("rows_per_window", "rows_per_batch"),
    [(1, 25), (2, 25), (2, 1), (4, 25), (5, 2), (5, 5), (6, 25)],
)
def test_every_old_value_is_changed_for_every_window(
    rows_per_window: int,
    rows_per_batch: int,
    old_places: list[int],
    world: KeyRotationWorld,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Arrange: windows without any old row are among them.
    monkeypatch.setattr(ROWS_PER_WINDOW, rows_per_window)
    monkeypatch.setattr(ROWS_PER_BATCH, rows_per_batch)
    user_ids = [_save_account(world, number) for number in range(1, 6)]
    new_ids = [
        user_id for place, user_id in enumerate(user_ids) if place not in old_places
    ]
    _give_new_key(world, new_ids)

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    # Assert
    expected_count = len(old_places) * VALUES_PER_USER
    assert read_final_numbers(caplog) == (expected_count, 0, 0, "yes")
    contents = world.open_everything(ONLY_NEW_KEY)
    for place in old_places:
        name = contents["users", "first_name_encrypted", user_ids[place]]
        assert name == b"Rahim"


def test_empty_tables_end_the_run(
    world: KeyRotationWorld, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    assert read_final_numbers(caplog) == (0, 0, 0, "yes")


@pytest.mark.parametrize("rows_per_batch", [1, 2, 25])
@pytest.mark.parametrize("rows_per_window", [1, 2, 3, 5, 6])
def test_a_value_that_stays_old_is_counted_once_for_every_window(
    rows_per_window: int,
    rows_per_batch: int,
    world: KeyRotationWorld,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange: every row stays old, and one value of each cannot be read.
    monkeypatch.setattr(ROWS_PER_WINDOW, rows_per_window)
    monkeypatch.setattr(ROWS_PER_BATCH, rows_per_batch)
    for number in range(1, 6):
        _save_account(world, number)
    world.execute("UPDATE users SET last_name_encrypted = '\\x01'::bytea")

    # Act
    result = _walk(rotation_columns.count_next_rows, _get_users_table())

    # Assert
    assert result == StepResult(still_old_count=10, unreadable_count=5)


@pytest.mark.parametrize("old_places", [[], [4], [0, 1, 2, 3, 4], [1, 3]])
@pytest.mark.parametrize("rows_per_window", [1, 2, 5, 6])
@pytest.mark.parametrize("file_kind", ["page", "document"])
def test_every_old_file_is_found_for_every_window(
    file_kind: str,
    rows_per_window: int,
    old_places: list[int],
    world: KeyRotationWorld,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    monkeypatch.setattr(ROWS_PER_WINDOW, rows_per_window)
    files = _save_files(world, file_kind, count=5)
    row_ids = _read_row_ids(world, files)
    _set_new_version(
        world,
        files,
        [row_id for place, row_id in enumerate(row_ids) if place not in old_places],
    )

    # Act
    counted_before = _walk(rotation_files.count_next_file, files)
    changed = _walk(rotation_files.change_next_file, files)
    counted_after = _walk(rotation_files.count_next_file, files)

    # Assert
    assert counted_before == StepResult(still_old_count=len(old_places))
    assert changed == StepResult(changed_count=len(old_places))
    assert counted_after == StepResult()


@pytest.mark.parametrize("file_kind", ["page", "document"])
def test_one_search_for_a_file_looks_at_one_window_only(
    file_kind: str, world: KeyRotationWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange: only the last of five rows is old.
    monkeypatch.setattr(ROWS_PER_WINDOW, 2)
    files = _save_files(world, file_kind, count=5)
    row_ids = _read_row_ids(world, files)
    _set_new_version(world, files, row_ids[:4])

    async def search(after_id: UUID | None) -> FoundFile:
        async def find(session: AsyncSession) -> FoundFile:
            return await files.find_next(session, 2, after_id)

        return await asyncio.to_thread(world.use_database, find)

    async def search_all() -> list[FoundFile]:
        return [
            await search(after_id)
            for after_id in (None, row_ids[1], row_ids[3], row_ids[4])
        ]

    # Act
    first, second, third, last = asyncio.run(search_all())

    # Assert: the old row is not found before its window.
    assert first == FoundFile(last_id=row_ids[1], old_file=None)
    assert second == FoundFile(last_id=row_ids[3], old_file=None)
    assert third.last_id == row_ids[4]
    assert third.old_file is not None
    assert third.old_file.row.row_id == row_ids[4]
    assert last == FoundFile(last_id=None, old_file=None)


@pytest.mark.parametrize("step_name", ["change_next_rows", "count_next_rows"])
def test_one_step_looks_at_one_window_of_rows_only(
    step_name: str, world: KeyRotationWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange: only the last of three rows is old.
    monkeypatch.setattr(ROWS_PER_WINDOW, 2)
    user_ids = [_save_account(world, number) for number in range(1, 4)]
    _give_new_key(world, user_ids[:2])
    tools = maintenance_tasks.build_key_rotation_tools(get_settings())

    async def run_step(_session: AsyncSession) -> StepResult:
        result: StepResult = await getattr(rotation_columns, step_name)(
            _get_users_table(),
            None,
            session_factory=tools.session_factory,
            encryption_keys=tools.encryption_keys,
        )
        return result

    # Act and assert
    assert run_async(run_step, timeout_seconds=30) == StepResult(last_id=user_ids[1])


@pytest.mark.parametrize("step_name", ["change_next_rows", "count_next_rows"])
def test_a_row_that_is_added_during_the_run_is_not_skipped(
    step_name: str, world: KeyRotationWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange: directly after a window is chosen, one row comes into it and one
    # comes directly behind it.
    monkeypatch.setattr(ROWS_PER_WINDOW, 2)
    for number in (10, 20, 30, 40):
        _save_account(world, number)
    new_numbers = {UUID(int=20): (15, 25), UUID(int=40): (35, 45)}

    async def add_rows_after_the_choice(*arguments: Any) -> UUID | None:
        window_end = await find_window_end(*arguments)
        if window_end is not None:
            for number in new_numbers.pop(window_end, ()):
                await asyncio.to_thread(_save_account, world, number)
        return window_end

    monkeypatch.setattr(rotation_columns, "find_window_end", add_rows_after_the_choice)

    # Act
    result = _walk(getattr(rotation_columns, step_name), _get_users_table())

    # Assert: all 8 rows, each once.
    assert result.changed_count + result.still_old_count == 8 * VALUES_PER_USER
    assert new_numbers == {}


def test_a_page_that_is_added_during_the_run_is_not_skipped(
    world: KeyRotationWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange: like the test above, for the files.
    monkeypatch.setattr(ROWS_PER_WINDOW, 2)
    for number in (10, 20, 30, 40):
        _save_page_with_id(world, number)
    # A found file starts the next window directly behind it.
    new_numbers = {UUID(int=20): (15,), UUID(int=40): (45,)}

    async def add_pages_after_the_choice(*arguments: Any) -> UUID | None:
        window_end = await find_window_end(*arguments)
        if window_end is not None:
            for number in new_numbers.pop(window_end, ()):
                await asyncio.to_thread(_save_page_with_id, world, number)
        return window_end

    monkeypatch.setattr(
        letters_repository, "find_window_end", add_pages_after_the_choice
    )

    # Act
    result = _walk(rotation_files.change_next_file, LETTER_PAGE_FILES)

    # Assert
    assert result == StepResult(changed_count=6)
    assert new_numbers == {}


def _save_page_with_id(world: KeyRotationWorld, number: int) -> None:
    letter_id = save_letter_with_pages(world, save_empty_account(world), {1: b"page"})
    world.execute(
        "UPDATE letter_pages SET id = :id WHERE letter_id = :letter_id",
        id=UUID(int=number),
        letter_id=letter_id,
    )
    _finish_all_uploads(world)


def _finish_all_uploads(world: KeyRotationWorld) -> None:
    # Without this, a letter of this minute looks like an upload that still runs.
    world.execute("UPDATE letters SET files_stored_at = created_at")


def _save_files(world: KeyRotationWorld, file_kind: str, *, count: int) -> RotatedFiles:
    user_id = save_empty_account(world)
    for _ in range(count):
        if file_kind == "page":
            save_letter_with_pages(world, user_id, {1: b"page"})
        else:
            save_document(world, save_letter_with_pages(world, user_id, {}))
    _finish_all_uploads(world)
    return LETTER_PAGE_FILES if file_kind == "page" else REPLY_DOCUMENT_FILES


def _read_row_ids(world: KeyRotationWorld, files: RotatedFiles) -> list[UUID]:
    # Only the two table names of the app are in the text.
    query = f"SELECT id FROM {files.table_name} ORDER BY id"  # noqa: S608
    return [row_id for (row_id,) in world.read_rows(query)]


def _set_new_version(
    world: KeyRotationWorld, files: RotatedFiles, row_ids: list[UUID]
) -> None:
    change = (
        "file_key_version = 2"
        if files is LETTER_PAGE_FILES
        else "german_text_encrypted = '\\x02'::bytea"
    )
    world.execute(
        f"UPDATE {files.table_name} SET {change} WHERE id = ANY(:ids)",  # noqa: S608
        ids=row_ids,
    )
