"""Task tests: `reencrypt_with_current_key` with the TestDB (SECURITY §5.3).

The task, the services and the database are real. Only the storage, the queue
and the keys are test ones. Every check opens the values and files itself.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import repeated_save
from app.core.config import get_settings
from app.core.database import (
    create_database_engine,
    create_session_factory,
    open_own_transaction,
)
from app.core.encryption import EncryptionKeys, encrypt_bytes
from app.features.file_deletion import service as file_deletion_service
from app.features.file_deletion import tasks as file_deletion_tasks
from app.features.letters import service as letters_service
from app.features.letters.key_rotation_service import LETTER_PAGE_FILES
from app.features.letters.models import LetterPage
from app.features.replies.constants import DocumentStatus, GenerationStatus
from app.features.replies.key_rotation_service import REPLY_DOCUMENT_FILES
from app.integrations.storage.base import (
    StorageBucket,
    StorageRequestRefusedError,
    StorageUnavailableError,
)
from app.key_rotation import columns as rotation_columns
from app.key_rotation import files as rotation_files
from app.key_rotation import service as rotation_service
from app.key_rotation.progress import StepResult
from app.key_rotation.service import PartResult
from app.worker import maintenance_tasks
from app.worker.task_base import get_worker_session_factory, run_async
from tests.factories.letters import build_letter_explanation
from tests.factories.replies import build_reply_document
from tests.support.data_exports import (
    encrypt_text,
    save_complete_account,
    save_empty_account,
    save_foreign_account,
    save_letter_with_pages,
)
from tests.support.encrypted_account_rows import FIRST_TEST_KEY
from tests.support.key_rotation import (
    ENCRYPTED_COLUMNS,
    ONLY_NEW_KEY,
    SECOND_TEST_KEY,
    THIRD_TEST_KEY,
    KeyRotationWorld,
    install_key_rotation_world,
    read_final_numbers,
    save_document,
)
from tests.support.manual_clock import ManualClock
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.sessions_at_once import run_second_while_first_is_open

pytestmark = [allure.feature("server")]

ROTATION_STORY = "SECURITY §5.3"
LOG_STORY = "SECURITY §15"

PAGE_CONTENT = b"\xff\xd8 invented page"
ONLY_OLD_KEY = EncryptionKeys(keys_by_version={1: FIRST_TEST_KEY}, current_version=1)


@pytest.fixture
def world(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> KeyRotationWorld:
    """Put the test parts around the real task and the real deletion job."""
    rotation_world = install_key_rotation_world(
        monkeypatch, worker_runtime_on_test_database
    )
    monkeypatch.setattr(
        file_deletion_tasks,
        "build_storage_adapter",
        lambda _settings: rotation_world.storage,
    )
    return rotation_world


def _save_everything(world: KeyRotationWorld) -> UUID:
    # One user with all kinds of data, one other user, and a deleted account.
    user_id = save_complete_account(world)
    save_foreign_account(world)
    save_empty_account(world, account_status="deleted", deleted_at=world.clock.now())
    letter_id = save_letter_with_pages(world, user_id, {1: b""})

    async def save_more(session: AsyncSession) -> None:
        explanation_id, document_id = uuid4(), uuid4()
        table_name = "letter_explanations"
        # An empty text is another thing than no text.
        texts = {
            "summary_encrypted": "",
            "uncertainty_note_encrypted": "এই তারিখ স্পষ্ট নয়।",
            "required_actions_encrypted": '[ {"action" : "\\u0995"} ]',
            "reply_needed_reason_encrypted": "Grüße & Maß",
        }
        session.add(
            build_letter_explanation(
                letter_id,
                id=explanation_id,
                confidence_level="low",
                is_uncertain=True,
                **{
                    column_name: encrypt_text(
                        table_name, column_name, explanation_id, plain_text
                    )
                    for column_name, plain_text in texts.items()
                },
            )
        )
        document = build_reply_document(
            letter_id,
            DocumentStatus.LOCKED,
            id=document_id,
            german_text_encrypted=encrypt_text(
                "reply_documents", "german_text_encrypted", document_id, "Fest"
            ),
        )
        session.add(document)
        assert document.pdf_storage_path is not None
        await world.store_file(
            StorageBucket.REPLIES, document.pdf_storage_path, b"%PDF locked"
        )

    world.use_database(save_more)
    _finish_all_uploads(world)
    return user_id


def _finish_all_uploads(world: KeyRotationWorld) -> None:
    # Without this, a letter of this minute looks like an upload that still runs.
    world.execute("UPDATE letters SET files_stored_at = created_at")


def _save_page(world: KeyRotationWorld, content: bytes = PAGE_CONTENT) -> UUID:
    # Returns the letter. The user has no other letter.
    return save_letter_with_pages(world, save_empty_account(world), {1: content})


def _run_deletion_after(world: KeyRotationWorld, age: timedelta) -> None:
    world.execute(
        "UPDATE pending_file_deletions SET created_at = created_at - "
        "CAST(:age AS interval), not_before = not_before - CAST(:age AS interval)",
        age=age,
    )
    file_deletion_tasks.delete_pending_files.apply(throw=True)


def _assert_only_named_files_are_stored(world: KeyRotationWorld) -> None:
    stored_paths = {storage_path for _bucket, storage_path in world.storage.files}
    assert stored_paths == set(world.read_file_paths().values())


# The full run.


def test_after_a_full_run_only_the_new_key_opens_everything(
    world: KeyRotationWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(ROTATION_STORY)

    # Arrange
    _save_everything(world)
    contents_before = world.open_everything(ONLY_OLD_KEY)
    paths_before = world.read_file_paths()
    assert {place[:2] for place, value in contents_before.items() if value} >= {
        (table_name, column_name)
        for table_name, (_id_column, column_names) in ENCRYPTED_COLUMNS.items()
        for column_name in column_names
    }

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    # Assert: the old key is gone, and every content is the same.
    assert world.open_everything(ONLY_NEW_KEY) == contents_before
    value_count = sum(
        value is not None for value in world.read_encrypted_values().values()
    )
    # The text of a document and its PDF count as one.
    page_count = sum(place[0] == "letter_pages" for place in paths_before)
    assert read_final_numbers(caplog) == (value_count + page_count, 0, 0, "yes")

    # Assert: every file has a new path in its old folder, and the rows know it.
    for place, new_path in world.read_file_paths().items():
        assert new_path != paths_before[place]
        assert new_path.rsplit("/", 1)[0] == paths_before[place].rsplit("/", 1)[0]
    assert world.read_rows("SELECT DISTINCT file_key_version FROM letter_pages") == [
        (2,)
    ]


def test_a_second_run_changes_nothing(
    world: KeyRotationWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(ROTATION_STORY)
    _save_everything(world)
    world.run_all_parts()
    values, paths = world.read_encrypted_values(), world.read_file_paths()
    caplog.clear()

    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    assert world.read_encrypted_values() == values
    assert world.read_file_paths() == paths
    assert read_final_numbers(caplog) == (0, 0, 0, "yes")


def test_no_other_column_changes(world: KeyRotationWorld) -> None:
    allure.dynamic.story(ROTATION_STORY)
    _save_everything(world)
    allowed_changes = {
        "updated_at",
        "storage_path",
        "pdf_storage_path",
        "file_key_version",
    }

    def read_other_columns() -> dict[str, list[Any]]:
        return {
            table_name: sorted(
                str(
                    {
                        name: value
                        for name, value in row[0].items()
                        if name not in allowed_changes
                        and not name.endswith("_encrypted")
                    }
                )
                for row in world.read_rows(
                    f"SELECT to_jsonb(t) FROM {table_name} t"  # noqa: S608
                )
            )
            for table_name in [*ENCRYPTED_COLUMNS, "letter_pages"]
        }

    columns_before = read_other_columns()
    world.run_all_parts()

    # `text_changed_at` is one of them.
    assert "text_changed_at" in columns_before["reply_previews"][0]
    assert read_other_columns() == columns_before


def test_values_of_two_old_keys_get_the_third_one(world: KeyRotationWorld) -> None:
    allure.dynamic.story(ROTATION_STORY)

    # Arrange: the first run left version 2, then another user came with 1.
    _save_page(world)
    world.run_all_parts()
    save_foreign_account(world)
    _finish_all_uploads(world)
    all_keys = {1: FIRST_TEST_KEY, 2: SECOND_TEST_KEY, 3: THIRD_TEST_KEY}
    contents = world.open_everything(
        EncryptionKeys(keys_by_version=all_keys, current_version=1)
    )
    world.encryption_keys = EncryptionKeys(keys_by_version=all_keys, current_version=3)

    # Act
    world.run_all_parts()

    # Assert
    only_third_key = EncryptionKeys(
        keys_by_version={3: THIRD_TEST_KEY}, current_version=3
    )
    assert world.open_everything(only_third_key) == contents


def test_the_way_back_to_an_older_key_changes_higher_versions(
    world: KeyRotationWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(ROTATION_STORY)

    # Arrange: everything has key 2, and then key 1 is the current one again.
    _save_everything(world)
    contents = world.open_everything(ONLY_OLD_KEY)
    world.run_all_parts()
    world.encryption_keys = replace(world.encryption_keys, current_version=1)
    caplog.clear()

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    # Assert
    assert world.open_everything(ONLY_OLD_KEY) == contents
    assert read_final_numbers(caplog)[1:] == (0, 0, "yes")
    assert world.read_rows("SELECT DISTINCT file_key_version FROM letter_pages") == [
        (1,)
    ]


def test_short_parts_give_the_same_result(
    world: KeyRotationWorld,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("MEMORY K-98")
    _save_everything(world)
    contents = world.open_everything(ONLY_OLD_KEY)
    # Every part ends after one small piece of work.
    monkeypatch.setattr(rotation_service, "PART_SECONDS", 0.0)

    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    assert world.run_part_count > 20
    assert world.open_everything(ONLY_NEW_KEY) == contents
    # The text of a document and its PDF count as one.
    expected_count = sum(
        content is not None and place[1] != "pdf_storage_path"
        for place, content in contents.items()
    )
    assert read_final_numbers(caplog) == (expected_count, 0, 0, "yes")


# Problems with one value or one file.


def test_an_unreadable_value_is_counted_and_does_not_stop_the_run(
    world: KeyRotationWorld,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(ROTATION_STORY)

    # Arrange: the row in the middle, and one row in each batch.
    monkeypatch.setattr("app.key_rotation.columns.ROWS_PER_BATCH", 1)
    user_ids = sorted(save_empty_account(world) for _ in range(3))
    broken_id = user_ids[1]
    world.execute(
        "UPDATE users SET first_name_encrypted = '\\x01'::bytea, "
        "last_name_encrypted = ''::bytea WHERE id = :id",
        id=broken_id,
    )

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    # Assert: 3 names and dates of 3 users, without the two broken ones.
    assert read_final_numbers(caplog) == (7, 0, 2, "no")
    values = world.read_encrypted_values()
    assert values["users", "first_name_encrypted", broken_id] == b"\x01"
    for user_id in user_ids:
        date_of_birth = values["users", "date_of_birth_encrypted", user_id]
        assert date_of_birth is not None
        assert date_of_birth[0] == 2
    logged_places = {
        (
            vars(record).get("table_name"),
            vars(record).get("column_name"),
            vars(record).get("row_id"),
        )
        for record in caplog.records
        if record.levelno == logging.ERROR
    }
    assert logged_places == {
        ("users", "first_name_encrypted", str(broken_id)),
        ("users", "last_name_encrypted", str(broken_id)),
    }


def test_a_row_without_any_readable_value_does_not_stop_the_run(
    world: KeyRotationWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(ROTATION_STORY)
    save_empty_account(world)
    world.execute(
        "UPDATE users SET first_name_encrypted = '\\x01'::bytea, "
        "last_name_encrypted = '\\x01'::bytea, "
        "date_of_birth_encrypted = '\\x01'::bytea"
    )

    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    assert read_final_numbers(caplog) == (0, 0, 3, "no")


@pytest.mark.parametrize("problem", ["missing", "broken", "refused"])
def test_an_unreadable_file_is_counted_and_does_not_stop_the_run(
    problem: str,
    world: KeyRotationWorld,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(ROTATION_STORY)

    # Arrange: the first of two pages has the problem.
    letter_id = _save_page(world)
    save_letter_with_pages(world, save_empty_account(world), {1: b"second"})
    [(page_id, bad_path)] = world.read_rows(
        "SELECT id, storage_path FROM letter_pages WHERE letter_id = :id", id=letter_id
    )
    place = (StorageBucket.LETTERS, bad_path)
    if problem == "missing":
        del world.storage.files[place]
    elif problem == "broken":
        world.storage.files[place] = b"\x01 no valid content"
    else:
        download = world.storage.download_file

        async def refuse(bucket: StorageBucket, storage_path: str) -> bytes:
            if storage_path == bad_path:
                raise StorageRequestRefusedError("refused")
            return await download(bucket, storage_path)

        monkeypatch.setattr(world.storage, "download_file", refuse)

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    # Assert: 2 users with 3 values each, and the good page.
    assert read_final_numbers(caplog) == (7, 0, 1, "no")
    paths = world.read_rows(
        "SELECT storage_path, file_key_version FROM letter_pages WHERE id = :id",
        id=page_id,
    )
    assert paths == [(bad_path, None)]
    logged_values = [str(vars(record)) for record in caplog.records]
    assert any(str(page_id) in values for values in logged_values)
    assert not any(bad_path in values for values in logged_values)


@pytest.mark.parametrize("bad_column", ["german_text_encrypted", "pdf_storage_path"])
def test_an_unreadable_document_is_counted_once_with_its_column(
    bad_column: str, world: KeyRotationWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story("MEMORY D-336")

    # Arrange: only the text or only the PDF is broken.
    document_id = save_document(world, _save_page(world))
    old_path = world.read_file_paths()[
        "reply_documents", "pdf_storage_path", document_id
    ]
    if bad_column == "pdf_storage_path":
        world.storage.files[StorageBucket.REPLIES, old_path] = b"\x01 no PDF"
    else:
        world.execute(
            "UPDATE reply_documents SET german_text_encrypted = '\\x01'::bytea"
        )

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    # Assert: 3 values of the user and the page; both parts of the document stay.
    assert read_final_numbers(caplog) == (4, 0, 1, "no")
    assert old_path in world.read_file_paths().values()
    logged_places = {
        (
            vars(record).get("table_name"),
            vars(record).get("column_name"),
            vars(record).get("row_id"),
        )
        for record in caplog.records
        if record.levelno == logging.ERROR
    }
    assert logged_places == {("reply_documents", bad_column, str(document_id))}


@pytest.mark.parametrize("damage", ["refused", "other_content", "unreadable"])
def test_a_copy_that_is_not_good_never_replaces_the_file(
    damage: str,
    world: KeyRotationWorld,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(ROTATION_STORY)
    _save_page(world)
    contents = world.open_everything(ONLY_OLD_KEY)
    paths = world.read_file_paths()

    async def damage_the_copy() -> None:
        if damage == "refused":
            raise StorageRequestRefusedError("The storage is full.")
        [new_place] = [
            place for place in world.storage.files if place[1] not in paths.values()
        ]
        associated_data = f"file|{new_place[0]}|{new_place[1]}".encode()
        world.storage.files[new_place] = (
            b"\x02 no valid content"
            if damage == "unreadable"
            else encrypt_bytes(b"other", associated_data, world.encryption_keys)
        )

    world.storage.after_upload = damage_the_copy

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    # Assert: the 3 values of the user have changed, the file has not.
    assert read_final_numbers(caplog) == (3, 1, 0, "no")
    assert world.read_file_paths() == paths
    page_places = [place for place in contents if place[0] == "letter_pages"]
    both_keys = world.open_everything(world.encryption_keys)
    assert [both_keys[place] for place in page_places] == [PAGE_CONTENT]

    # The bad copy goes away by itself.
    world.storage.after_upload = None
    _run_deletion_after(world, timedelta(minutes=61))
    _assert_only_named_files_are_stored(world)


# The storage or the queue has a problem.


def test_a_storage_that_is_down_stops_the_run_and_loses_nothing(
    world: KeyRotationWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(ROTATION_STORY)
    _save_everything(world)
    contents = world.open_everything(ONLY_OLD_KEY)
    world.storage.is_unavailable = True

    # Act: the first try and three more.
    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    # Assert
    messages = [
        (record.levelname, vars(record).get("error_type"))
        for record in caplog.records
        if record.name == maintenance_tasks.__name__
    ]
    assert messages == [
        ("WARNING", "StorageUnavailableError"),
        ("WARNING", "StorageUnavailableError"),
        ("WARNING", "StorageUnavailableError"),
        ("ERROR", "StorageUnavailableError"),
    ]
    # It says only what is known: the storage is not always the reason.
    assert {
        record.getMessage()
        for record in caplog.records
        if record.name == maintenance_tasks.__name__
        and record.levelno == logging.WARNING
    } == {
        "A part of the change to the current encryption key had a temporary "
        "problem. It will go on later."
    }
    assert world.waiting_messages == []
    assert world.open_everything(world.encryption_keys) == contents

    # The next run goes on.
    world.storage.is_unavailable = False
    world.run_all_parts()
    assert world.open_everything(ONLY_NEW_KEY) == contents


def test_a_short_outage_goes_on_at_the_same_place(
    world: KeyRotationWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(ROTATION_STORY)
    _save_page(world)
    upload_count = 0

    async def fail_first_upload() -> None:
        nonlocal upload_count
        upload_count += 1
        if upload_count == 1:
            raise StorageUnavailableError("down")

    world.storage.after_upload = fail_first_upload

    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    # Assert: the 3 values from before the outage are still in the number.
    assert read_final_numbers(caplog) == (4, 0, 0, "yes")


@pytest.mark.parametrize("function_name", ["count_next_rows", "count_next_file"])
@pytest.mark.parametrize(
    ("limit", "expected_lines"),
    [
        (
            "own",
            [("WARNING", "SaveFailedError")] * 3 + [("ERROR", "SaveFailedError")],
        ),
        ("database", [("ERROR", "DBAPIError")]),
    ],
)
def test_a_count_over_its_time_limit_never_says_yes(
    limit: str,
    expected_lines: list[tuple[str, str]],
    function_name: str,
    world: KeyRotationWorld,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(ROTATION_STORY)

    # Arrange: only the statements of this count are too slow. All values have
    # the new key by then, so a run that ends in a wrong way would say "yes".
    _save_page(world)
    is_count_running = False
    count = getattr(rotation_service, function_name)

    async def count_slowly(*arguments: Any, **named_arguments: Any) -> StepResult:
        nonlocal is_count_running
        is_count_running = True
        try:
            result: StepResult = await count(*arguments, **named_arguments)
        finally:
            is_count_running = False
        return result

    @asynccontextmanager
    async def open_slow_transaction(
        *arguments: Any, **named_arguments: Any
    ) -> AsyncIterator[AsyncSession]:
        async with open_own_transaction(*arguments, **named_arguments) as session:
            if is_count_running:
                if limit == "database":
                    await session.execute(text("SET LOCAL statement_timeout = '200ms'"))
                await session.execute(text("SELECT pg_sleep(30)"))
            yield session

    # Act
    with monkeypatch.context() as patch, caplog.at_level(logging.INFO, logger="app"):
        patch.setattr(rotation_service, function_name, count_slowly)
        patch.setattr(repeated_save, "open_own_transaction", open_slow_transaction)
        # Long enough for the fast statements before the count.
        patch.setattr(repeated_save, "SAVE_TRY_SECONDS", 2.0)
        patch.setattr(repeated_save, "SAVE_PAUSES_SECONDS", ())
        world.run_all_parts()

    # Assert
    lines = [
        (record.levelname, vars(record).get("error_type"))
        for record in caplog.records
        if record.name == maintenance_tasks.__name__
    ]
    assert lines == expected_lines
    assert not any(
        "old_key_can_be_removed" in vars(record) for record in caplog.records
    )
    assert world.waiting_messages == []

    # The next run finds that everything is done.
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()
    assert read_final_numbers(caplog) == (0, 0, 0, "yes")


def test_an_unexpected_error_shows_only_its_type(
    world: KeyRotationWorld,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOG_STORY)

    def fail_to_send(**_arguments: object) -> None:
        raise RuntimeError("redis://secret-address")

    monkeypatch.setattr(rotation_service, "PART_SECONDS", 0.0)
    monkeypatch.setattr(
        maintenance_tasks.reencrypt_with_current_key, "apply_async", fail_to_send
    )

    with caplog.at_level(logging.DEBUG):
        world.run_part()

    [record] = [
        record for record in caplog.records if record.name == maintenance_tasks.__name__
    ]
    assert vars(record).get("error_type") == "RuntimeError"
    assert "secret-address" not in "".join(
        str(vars(record)) for record in caplog.records
    )


def test_a_run_stops_when_another_key_is_current_now(
    world: KeyRotationWorld,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(ROTATION_STORY)
    monkeypatch.setattr(rotation_service, "PART_SECONDS", 0.0)
    world.run_part()
    [message] = world.waiting_messages
    world.waiting_messages.clear()
    world.encryption_keys = EncryptionKeys(
        keys_by_version={2: SECOND_TEST_KEY, 3: THIRD_TEST_KEY}, current_version=3
    )

    with caplog.at_level(logging.INFO, logger="app"):
        world.run_part(message)

    assert world.waiting_messages == []
    [record] = [
        record for record in caplog.records if record.name == maintenance_tasks.__name__
    ]
    assert vars(record).get("error_type") == "CurrentKeyChangedError"


def test_no_log_line_shows_a_path_a_key_or_a_content(
    world: KeyRotationWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(LOG_STORY)
    _save_everything(world)
    paths = set(world.read_file_paths().values())
    world.storage.files.pop((StorageBucket.LETTERS, sorted(paths)[0]), None)

    with caplog.at_level(logging.DEBUG, logger="app"):
        world.run_all_parts()

    paths |= set(world.read_file_paths().values())
    logged_values = "".join(str(vars(record)) for record in caplog.records)
    assert "old_key_can_be_removed" in logged_values
    for storage_path in paths:
        assert storage_path not in logged_values
    for secret in ("Jürgen", "Sehr geehrter", str(FIRST_TEST_KEY), "%PDF"):
        assert secret not in logged_values


# Old files stay for one hour.


def test_an_old_file_stays_for_one_hour_and_then_goes(
    world: KeyRotationWorld,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.4")

    # Arrange
    _save_page(world)
    [old_path] = world.read_file_paths().values()
    world.run_all_parts()
    old_place = (StorageBucket.LETTERS, old_path)

    # Act and assert: a download token still opens it.
    _run_deletion_after(world, timedelta(minutes=0))
    assert old_place in world.storage.files
    _run_deletion_after(world, timedelta(minutes=58))
    assert old_place in world.storage.files

    # Act and assert: 61 minutes in total.
    _run_deletion_after(world, timedelta(minutes=3))
    assert old_place not in world.storage.files
    _assert_only_named_files_are_stored(world)
    assert world.read_rows("SELECT storage_path FROM pending_file_deletions") == []


# A stop at every step.


def _die(*_arguments: object, **_named_arguments: object) -> None:
    raise RuntimeError("The worker is gone.")


@pytest.mark.parametrize(
    ("module", "function_name"),
    [
        (rotation_files, "reencrypt_stored_file"),
        (file_deletion_service, "delete_file_later"),
        (rotation_files, "store_reencrypted_file"),
        ("app.core.file_storage", "have_files_same_content"),
        (rotation_files, "_save_new_row"),
        (file_deletion_service, "keep_new_file"),
    ],
    ids=["read", "remember", "store", "compare", "save", "take_off_the_list"],
)
def test_a_stop_at_any_step_loses_no_file(
    module: Any,
    function_name: str,
    world: KeyRotationWorld,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.9")

    # Arrange
    _save_everything(world)
    contents = world.open_everything(ONLY_OLD_KEY)

    # Act: the worker dies at this step.
    with monkeypatch.context() as patch:
        if isinstance(module, str):
            patch.setattr(f"{module}.{function_name}", _die)
        else:
            patch.setattr(module, function_name, _die)
        world.run_all_parts()

    # Assert: every row still has a file that opens.
    assert world.open_everything(world.encryption_keys) == contents

    # Act and assert: the second run does everything.
    world.run_all_parts()
    assert world.open_everything(ONLY_NEW_KEY) == contents

    # Assert: nothing is left behind.
    _run_deletion_after(world, timedelta(minutes=61))
    _assert_only_named_files_are_stored(world)


def test_a_stop_in_the_last_transaction_changes_nothing(
    world: KeyRotationWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.9")
    _save_page(world)
    contents = world.open_everything(ONLY_OLD_KEY)
    paths = world.read_file_paths()
    delete_file_later = file_deletion_service.delete_file_later

    async def die_for_the_old_file(
        session: AsyncSession, bucket: StorageBucket, storage_path: str
    ) -> None:
        # The new path is saved already, but not committed.
        if storage_path in paths.values():
            raise RuntimeError("The worker is gone.")
        await delete_file_later(session, bucket, storage_path)

    with monkeypatch.context() as patch:
        patch.setattr(file_deletion_service, "delete_file_later", die_for_the_old_file)
        world.run_all_parts()

    assert world.read_file_paths() == paths
    _run_deletion_after(world, timedelta(minutes=61))
    _assert_only_named_files_are_stored(world)
    world.run_all_parts()
    assert world.open_everything(ONLY_NEW_KEY) == contents


# Others work at the same time.


@pytest.mark.parametrize("file_kind", ["page", "document"])
@pytest.mark.parametrize("deletion", ["letter", "account"])
def test_a_deletion_while_the_file_is_stored_leaves_no_file(
    deletion: str,
    file_kind: str,
    world: KeyRotationWorld,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("PRD H-04")

    # Arrange: a letter with one file.
    if file_kind == "page":
        letter_id = _save_page(world)
    else:
        letter_id = save_letter_with_pages(world, save_empty_account(world), {})
        save_document(world, letter_id)
    [(user_id,)] = world.read_rows("SELECT id FROM users")

    async def delete_letter() -> None:
        async with get_worker_session_factory()() as session, session.begin():
            if deletion == "account":
                await letters_service.delete_all_letters_of_user(session, user_id)
                return
            await letters_service.delete_letter(
                session,
                user_id=user_id,
                letter_id=letter_id,
                storage_adapter=world.storage,
                task_sender=RecordedTaskSender(),
                clock=ManualClock(world.clock.now()),
            )

    world.storage.after_upload = delete_letter

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    # Assert: both files wait for the job, which may take them at once.
    assert read_final_numbers(caplog) == (3, 0, 0, "yes")
    assert len(world.storage.files) == 2
    _run_deletion_after(world, timedelta(minutes=0))
    assert world.storage.files == {}


def test_a_file_that_was_replaced_meanwhile_stays_as_it_is(
    world: KeyRotationWorld,
) -> None:
    allure.dynamic.story(ROTATION_STORY)
    _save_page(world)
    [(page_id, old_path)] = world.read_rows("SELECT id, storage_path FROM letter_pages")
    other_path = f"{old_path.rsplit('/', 1)[0]}/{uuid4()}"

    async def replace_page() -> None:
        # The background work cleans an image and gives it a new path.
        world.storage.after_upload = None
        await world.store_file(StorageBucket.LETTERS, other_path, b"cleaned")
        async with get_worker_session_factory()() as session, session.begin():
            page = await session.get_one(LetterPage, page_id)
            page.storage_path = other_path

    world.storage.after_upload = replace_page
    run_async(_change_one_page, timeout_seconds=30)

    # Assert
    assert list(world.read_file_paths().values()) == [other_path]
    _run_deletion_after(world, timedelta(minutes=0))
    assert set(world.storage.files) == {
        (StorageBucket.LETTERS, old_path),
        (StorageBucket.LETTERS, other_path),
    }


def test_a_row_that_a_user_changes_now_is_left_out_and_not_lost(
    world: KeyRotationWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(ROTATION_STORY)
    user_id = save_empty_account(world)
    new_name = encrypt_text("users", "first_name_encrypted", user_id, "Neuer Name")

    async def change_name_while_the_job_runs(session: AsyncSession) -> None:
        await session.execute(
            text("UPDATE users SET first_name_encrypted = :name WHERE id = :id"),
            {"name": new_name, "id": user_id},
        )
        await asyncio.to_thread(world.run_all_parts)

    # Act: the change is committed after the whole run.
    with caplog.at_level(logging.INFO, logger="app"):
        world.use_database(change_name_while_the_job_runs)

    # Assert: nothing waited, and the answer is honest.
    assert read_final_numbers(caplog) == (0, 3, 0, "no")
    world.run_all_parts()
    place = ("users", "first_name_encrypted", user_id)
    assert world.open_everything(ONLY_NEW_KEY)[place] == b"Neuer Name"


def test_a_user_cannot_change_a_row_that_the_job_has_read(
    world: KeyRotationWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(ROTATION_STORY)
    save_empty_account(world)
    reencrypt_row = rotation_columns._reencrypt_row
    error_names: list[str] = []

    async def try_to_change(session: AsyncSession) -> None:
        await session.execute(text("SET LOCAL lock_timeout = '200ms'"))
        await session.execute(text("UPDATE users SET first_name_encrypted = ''"))

    def change_in_the_middle(*arguments: Any) -> Any:
        # Between the read and the save of the job.
        if not error_names:
            try:
                world.use_database(try_to_change)
                error_names.append("no error")
            except DBAPIError as error:
                error_names.append(getattr(error.orig, "sqlstate", "no code"))
        return reencrypt_row(*arguments)

    monkeypatch.setattr(rotation_columns, "_reencrypt_row", change_in_the_middle)

    world.run_all_parts()

    # `lock_not_available`: the user would wait, and then change the new value.
    assert error_names == ["55P03"]


@pytest.mark.parametrize("file_kind", ["page", "document"])
@pytest.mark.parametrize("is_deletion_first", [True, False])
def test_a_deletion_and_the_new_path_wait_for_each_other(
    is_deletion_first: bool, file_kind: str, world: KeyRotationWorld
) -> None:
    allure.dynamic.story("PRD H-04")

    # Arrange
    letter_id = _save_page(world)
    document_id = save_document(world, letter_id)
    [(user_id,)] = world.read_rows("SELECT id FROM users")
    [(page_id,)] = world.read_rows("SELECT id FROM letter_pages")
    files = LETTER_PAGE_FILES if file_kind == "page" else REPLY_DOCUMENT_FILES
    row_id = page_id if file_kind == "page" else document_id
    new_path = f"{user_id}/{letter_id}/{uuid4()}"

    async def swap(session: AsyncSession) -> bool:
        old_row = await files.lock_row(session, row_id)
        if old_row is None:
            return False
        new_row = replace(old_row, storage_path=new_path)
        if old_row.text_encrypted is not None:
            new_row = replace(new_row, text_encrypted=b"\x02" * 40)
        await files.save_new_file(session, old_row, new_row, 2)
        return True

    async def delete(session: AsyncSession) -> bool:
        await letters_service.delete_all_letters_of_user(session, user_id)
        return True

    async def run_both() -> tuple[bool, bool]:
        engine = create_database_engine(world.database_url)
        first, second = (delete, swap) if is_deletion_first else (swap, delete)
        try:
            session_factory = create_session_factory(engine)

            async def run_second() -> bool:
                async with session_factory() as session, session.begin():
                    return await second(session)

            async with session_factory() as first_session:
                await first(first_session)
                return await run_second_while_first_is_open(
                    engine, first_session, run_second(), first_commits=True
                )
        finally:
            await engine.dispose()

    # Act
    second_result, has_waited = asyncio.run(run_both())

    # Assert: the deletion always knows the path that the row has at the end.
    assert has_waited
    assert second_result is not is_deletion_first
    pending_paths = {
        path
        for (path,) in world.read_rows(
            "SELECT storage_path FROM pending_file_deletions"
        )
    }
    assert len(pending_paths) == 2
    assert (new_path in pending_paths) is not is_deletion_first


def test_two_runs_at_the_same_time_destroy_nothing(world: KeyRotationWorld) -> None:
    allure.dynamic.story(ROTATION_STORY)
    _save_everything(world)
    contents = world.open_everything(ONLY_OLD_KEY)

    async def run_twice(_session: AsyncSession) -> list[PartResult]:
        tools = maintenance_tasks.build_key_rotation_tools(get_settings())
        return await asyncio.gather(
            *(rotation_service.run_part(None, tools=tools) for _ in range(2))
        )

    # Act
    results = run_async(run_twice, timeout_seconds=60)

    # Assert: each value was changed by only one of them.
    assert sum(result.progress.changed_count for result in results) == sum(
        content is not None and place[1] != "pdf_storage_path"
        for place, content in contents.items()
    )
    assert world.open_everything(ONLY_NEW_KEY) == contents
    _run_deletion_after(world, timedelta(minutes=61))
    _assert_only_named_files_are_stored(world)


def test_a_lost_answer_of_the_commit_never_deletes_the_new_file(
    world: KeyRotationWorld,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("MEMORY D-346")
    _save_page(world)
    save_new_row = rotation_files._save_new_row

    async def save_twice(*arguments: Any) -> bool:
        # The first commit has worked, but the job does not know it.
        await save_new_row(*arguments)
        return await save_new_row(*arguments)

    monkeypatch.setattr(rotation_files, "_save_new_row", save_twice)

    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    assert read_final_numbers(caplog) == (4, 0, 0, "yes")
    _run_deletion_after(world, timedelta(minutes=61))
    assert len(world.storage.files) == 1
    _assert_only_named_files_are_stored(world)


@pytest.mark.parametrize(("age_minutes", "is_changed"), [(49, True), (51, False)])
def test_a_new_file_that_may_be_deleted_soon_is_not_used(
    age_minutes: int, is_changed: bool, world: KeyRotationWorld
) -> None:
    allure.dynamic.story(ROTATION_STORY)
    _save_page(world)
    paths = world.read_file_paths()

    async def wait_very_long() -> None:
        async with get_worker_session_factory()() as session, session.begin():
            await session.execute(
                text(
                    "UPDATE pending_file_deletions "
                    "SET not_before = not_before - CAST(:age AS interval)"
                ),
                {"age": timedelta(minutes=age_minutes)},
            )

    world.storage.after_upload = wait_very_long

    result = run_async(_change_one_page, timeout_seconds=30)

    assert result.changed_count == int(is_changed)
    assert (world.read_file_paths() != paths) == is_changed


@pytest.mark.parametrize(
    ("age", "is_changed"),
    [(timedelta(minutes=3), False), (timedelta(minutes=5), True)],
    ids=["upload_can_run", "upload_is_dead"],
)
def test_a_page_whose_upload_still_runs_must_wait(
    age: timedelta,
    is_changed: bool,
    world: KeyRotationWorld,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(ROTATION_STORY)

    # A failed upload deletes only the paths that it knows.
    _save_page(world)
    paths = world.read_file_paths()
    world.execute(
        "UPDATE letters SET files_stored_at = NULL, "
        "created_at = now() - CAST(:age AS interval)",
        age=age,
    )

    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    assert (world.read_file_paths() != paths) == is_changed
    assert read_final_numbers(caplog) == (
        (4, 0, 0, "yes") if is_changed else (3, 1, 0, "no")
    )


@pytest.mark.parametrize(
    ("generation_status", "is_changed"),
    [
        (GenerationStatus.QUEUED, False),
        (GenerationStatus.PROCESSING, False),
        (GenerationStatus.FAILED, True),
    ],
)
@pytest.mark.parametrize("starts_later", [False, True])
def test_a_draft_that_is_generated_again_must_wait(
    starts_later: bool,
    generation_status: GenerationStatus,
    is_changed: bool,
    world: KeyRotationWorld,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("MEMORY D-336")

    # Arrange: before the job looks at the draft, or while the PDF is stored.
    document_id = save_document(world, _save_page(world))
    set_status = (
        "UPDATE reply_documents SET generation_status = :status, "
        "error_code = CASE WHEN :status = 'failed' THEN 'internal_error' END"
    )

    async def start_generation() -> None:
        # The page is stored first. Then the job has not found the draft yet.
        buckets = [bucket for bucket, _path in world.storage.files]
        if buckets.count(StorageBucket.REPLIES) < 2:
            return
        async with get_worker_session_factory()() as session, session.begin():
            await session.execute(text(set_status), {"status": generation_status})

    if starts_later:
        world.storage.after_upload = start_generation
    else:
        world.execute(set_status, status=generation_status)

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        world.run_all_parts()

    # Assert: the text and the PDF still fit together.
    place = ("reply_documents", "german_text_encrypted", document_id)
    encrypted_text = world.read_encrypted_values()[place]
    assert encrypted_text is not None
    assert encrypted_text[0] == (2 if is_changed else 1)
    contents = world.open_everything(world.encryption_keys)
    assert contents[place] == b"Entwurf"
    assert contents["reply_documents", "pdf_storage_path", document_id] == b"%PDF"
    assert read_final_numbers(caplog)[1:] == (
        (0, 0, "yes") if is_changed else (1, 0, "no")
    )
    _run_deletion_after(world, timedelta(minutes=61))
    _assert_only_named_files_are_stored(world)


async def _change_one_page(_session: AsyncSession) -> StepResult:
    tools = maintenance_tasks.build_key_rotation_tools(get_settings())
    return await rotation_files.change_next_file(LETTER_PAGE_FILES, None, tools=tools)
