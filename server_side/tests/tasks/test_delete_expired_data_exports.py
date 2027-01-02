"""Task tests: old data exports lose their files (T-341, PRD H-04, H-06)."""

import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.users import data_export_repository, data_export_service, tasks
from app.features.users.constants import DataExportStatus
from app.features.users.models import SharedIdentityPermission
from app.integrations.storage.base import StorageBucket
from app.worker.task_base import run_async
from tests.factories.data_exports import build_data_export_file
from tests.support.allure_stories import story
from tests.support.data_exports import (
    EXPORT_TIME,
    DataExportWorld,
    install_data_export_world,
    save_empty_account,
)
from tests.support.worker_runtime import GENEROUS_TIMEOUT_SECONDS

pytestmark = [allure.feature("users")]

JOB_STORY = "MEMORY D-371 (hourly job)"
PAUSE_STORY = "MEMORY D-284"
DELETION_STORY = "PRD H-04"

# The trigger writes `updated_at` with the time of the database, so the age of
# an ended export is counted with the real time.
LONG_AGO = datetime.now(UTC) - timedelta(hours=2)


@pytest.fixture
def world(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> DataExportWorld:
    """Put the test storage, clock and keys around the real tasks."""
    return install_data_export_world(monkeypatch, worker_runtime_on_test_database)


def _add_export_with_files(
    world: DataExportWorld,
    user_id: UUID,
    export_status: str,
    *,
    file_count: int = 2,
    **column_values: object,
) -> UUID:
    export_id = world.add_export(user_id, export_status=export_status, **column_values)

    async def save_files(session: AsyncSession) -> None:
        for part_number in range(1, file_count + 1):
            file = build_data_export_file(export_id, part_number)
            session.add(file)
            world.storage.files[StorageBucket.EXPORTS, file.storage_path] = b"part"

    world.use_database(save_files)
    return export_id


def _read_status(world: DataExportWorld, export_id: UUID) -> tuple[str, int]:
    data_export, storage_paths = world.read_export(export_id)
    assert data_export is not None
    return data_export.export_status, len(storage_paths)


@story(JOB_STORY)
def test_only_an_export_whose_time_is_over_loses_its_files(
    world: DataExportWorld,
) -> None:
    """The last moment counts as over. One second earlier does not."""
    over_id = _add_export_with_files(
        world, save_empty_account(world), DataExportStatus.READY, expires_at=EXPORT_TIME
    )
    valid_id = _add_export_with_files(
        world,
        save_empty_account(world),
        DataExportStatus.READY,
        expires_at=EXPORT_TIME + timedelta(seconds=1),
    )

    tasks.delete_expired_data_exports()

    assert _read_status(world, over_id) == ("expired", 0)
    assert _read_status(world, valid_id) == ("ready", 2)
    _, valid_paths = world.read_export(valid_id)
    assert world.list_export_files() == set(valid_paths)
    over_export, _ = world.read_export(over_id)
    assert over_export is not None
    assert over_export.expires_at == EXPORT_TIME


@story(JOB_STORY)
@pytest.mark.parametrize("export_status", ["failed", "expired"])
def test_files_that_were_left_behind_are_deleted_after_an_hour(
    world: DataExportWorld, export_status: str
) -> None:
    """A worker died, or the storage was down when the export ended."""
    old_id = _add_export_with_files(
        world, save_empty_account(world), export_status, updated_at=LONG_AGO
    )
    new_id = _add_export_with_files(world, save_empty_account(world), export_status)

    tasks.delete_expired_data_exports()

    assert _read_status(world, old_id) == (export_status, 0)
    # A worker could still store its last file for this one.
    assert _read_status(world, new_id) == (export_status, 2)
    assert len(world.list_export_files()) == 2


@story(JOB_STORY)
@pytest.mark.parametrize("export_status", ["queued", "processing"])
def test_an_export_in_work_is_never_touched(
    world: DataExportWorld, export_status: str
) -> None:
    """Its next start deletes the files of the start before."""
    export_id = _add_export_with_files(
        world, save_empty_account(world), export_status, updated_at=LONG_AGO
    )

    tasks.delete_expired_data_exports()

    assert _read_status(world, export_id) == (export_status, 2)
    assert len(world.list_export_files()) == 2


@story(JOB_STORY)
def test_the_job_goes_on_when_the_storage_works_again(
    world: DataExportWorld, caplog: pytest.LogCaptureFixture
) -> None:
    """While the storage is down, the status and the rows do not change."""
    export_id = _add_export_with_files(
        world, save_empty_account(world), DataExportStatus.READY, expires_at=EXPORT_TIME
    )
    world.storage.is_unavailable = True

    with caplog.at_level(logging.INFO, logger="app"):
        tasks.delete_expired_data_exports()

    assert _read_status(world, export_id) == ("ready", 2)
    assert "The files of a data export could not be deleted yet" in caplog.messages
    logged_text = " ".join(str(vars(record)) for record in caplog.records)
    assert not [path for path in world.list_export_files() if path in logged_text]

    world.storage.is_unavailable = False
    tasks.delete_expired_data_exports()

    assert _read_status(world, export_id) == ("expired", 0)
    assert world.list_export_files() == set()


@story(JOB_STORY)
def test_a_file_that_is_gone_already_is_no_problem(world: DataExportWorld) -> None:
    """The job died after the delete and before the change of the row."""
    export_id = _add_export_with_files(
        world, save_empty_account(world), DataExportStatus.READY, expires_at=EXPORT_TIME
    )
    world.storage.files.clear()

    tasks.delete_expired_data_exports()

    assert _read_status(world, export_id) == ("expired", 0)


@story(PAUSE_STORY)
@pytest.mark.parametrize(
    ("pause", "expired_count"), [(timedelta(hours=1), 1), (timedelta(days=3), 3)]
)
def test_first_run_after_a_pause_takes_every_export_that_is_over(
    world: DataExportWorld, pause: timedelta, expired_count: int
) -> None:
    """Also exports that ended on an earlier day. A second run changes nothing."""
    export_ids = [
        _add_export_with_files(
            world,
            save_empty_account(world),
            DataExportStatus.READY,
            expires_at=EXPORT_TIME + time_until_end,
        )
        for time_until_end in (
            timedelta(hours=1),
            timedelta(days=1),
            timedelta(days=3),
            timedelta(days=3, seconds=1),
        )
    ]
    world.clock.move_forward(pause)

    tasks.delete_expired_data_exports()
    after_first_run = [_read_status(world, export_id) for export_id in export_ids]
    tasks.delete_expired_data_exports()

    assert after_first_run == [("expired", 0)] * expired_count + [("ready", 2)] * (
        4 - expired_count
    )
    assert after_first_run == [_read_status(world, one_id) for one_id in export_ids]
    assert len(world.list_export_files()) == 2 * (4 - expired_count)


@story(PAUSE_STORY)
def test_run_that_ended_in_the_middle_is_done_by_the_next_run(
    world: DataExportWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second export has lost its files, but its row still says `ready`."""
    first_id, second_id, third_id = (
        _add_export_with_files(
            world,
            save_empty_account(world),
            DataExportStatus.READY,
            expires_at=EXPORT_TIME,
        )
        for _ in range(3)
    )
    set_expired = data_export_repository.set_ready_export_expired

    async def end_at_second_export(session: AsyncSession, export_id: UUID) -> None:
        if export_id == second_id:
            raise RuntimeError("The run ends here.")
        await set_expired(session, export_id)

    with monkeypatch.context() as broken_run:
        broken_run.setattr(
            data_export_repository, "set_ready_export_expired", end_at_second_export
        )
        with pytest.raises(RuntimeError, match="The run ends here"):
            tasks.delete_expired_data_exports()

    assert _read_status(world, first_id) == ("expired", 0)
    assert _read_status(world, second_id) == ("ready", 2)
    assert _read_status(world, third_id) == ("ready", 2)
    assert len(world.list_export_files()) == 2

    tasks.delete_expired_data_exports()

    for export_id in (first_id, second_id, third_id):
        assert _read_status(world, export_id) == ("expired", 0)
    assert world.list_export_files() == set()


@story(PAUSE_STORY)
def test_ended_permissions_of_three_days_are_deleted_together(
    world: DataExportWorld,
) -> None:
    """An email of a deleted permission never stays because of a pause."""

    async def save_permissions(session: AsyncSession) -> None:
        session.add_all(
            SharedIdentityPermission(
                email=f"day-{day}@example.test",
                expires_at=EXPORT_TIME + timedelta(days=day),
            )
            for day in (1, 2, 3, 4)
        )

    async def list_emails(session: AsyncSession) -> list[str]:
        return list(await session.scalars(select(SharedIdentityPermission.email)))

    world.use_database(save_permissions)
    world.clock.move_forward(timedelta(days=3))

    tasks.delete_expired_data_exports()

    assert world.use_database(list_emails) == ["day-4@example.test"]


@story("MEMORY D-375")
def test_the_job_deletes_ended_permissions_also_when_the_exports_fail(
    world: DataExportWorld,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A problem with the exports never keeps an email longer."""

    async def save_permissions(session: AsyncSession) -> None:
        later = EXPORT_TIME + timedelta(seconds=1)
        session.add_all(
            [
                SharedIdentityPermission(email="open@example.test", expires_at=later),
                SharedIdentityPermission(
                    email="over@example.test", expires_at=EXPORT_TIME
                ),
                SharedIdentityPermission(
                    email="used@example.test", expires_at=later, used_at=EXPORT_TIME
                ),
            ]
        )

    async def list_emails(session: AsyncSession) -> list[str]:
        return list(await session.scalars(select(SharedIdentityPermission.email)))

    async def fail(*_arguments: object, **_options: object) -> int:
        raise RuntimeError("An invented problem.")

    world.use_database(save_permissions)
    monkeypatch.setattr(data_export_service, "delete_expired_data_exports", fail)

    with (
        caplog.at_level(logging.INFO, logger="app"),
        pytest.raises(RuntimeError, match="An invented problem"),
    ):
        tasks.delete_expired_data_exports()

    assert world.use_database(list_emails) == ["open@example.test"]
    counts = [vars(record).get("permission_count") for record in caplog.records]
    assert 2 in counts
    assert "@example.test" not in " ".join(str(vars(row)) for row in caplog.records)


def _end_all_exports(world: DataExportWorld, user_id: UUID) -> None:
    async def end_exports(session: AsyncSession) -> None:
        await data_export_service.end_all_exports_of_user(
            session, user_id=user_id, storage_adapter=world.storage, clock=world.clock
        )
        # The files go only after the commit, so a rollback loses nothing.
        assert world.storage.deleted_paths == []

    # It commits, and then it runs the callbacks, as a request does.
    run_async(end_exports, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)


@story(DELETION_STORY)
def test_all_exports_of_one_user_end_with_their_files(world: DataExportWorld) -> None:
    """Open and ready ones end. Another user keeps the own export."""
    user_id, other_user_id = save_empty_account(world), save_empty_account(world)
    ready_id = _add_export_with_files(world, user_id, DataExportStatus.READY)
    open_id = _add_export_with_files(
        world, user_id, DataExportStatus.PROCESSING, file_count=1
    )
    failed_id = _add_export_with_files(
        world, user_id, DataExportStatus.FAILED, file_count=0
    )
    other_id = _add_export_with_files(world, other_user_id, DataExportStatus.READY)

    _end_all_exports(world, user_id)

    assert _read_status(world, ready_id)[0] == "expired"
    assert _read_status(world, open_id)[0] == "expired"
    assert _read_status(world, failed_id)[0] == "failed"
    assert _read_status(world, other_id) == ("ready", 2)
    _, other_paths = world.read_export(other_id)
    assert world.list_export_files() == set(other_paths)


@story(DELETION_STORY)
def test_a_user_without_an_export_is_no_problem(world: DataExportWorld) -> None:
    """The deletion of a letter calls it for every user."""
    user_id = save_empty_account(world)

    _end_all_exports(world, user_id)

    assert world.storage.deleted_paths == []


@story(DELETION_STORY)
def test_the_hourly_job_finishes_when_the_storage_was_down(
    world: DataExportWorld,
) -> None:
    """The user cannot download any more, and the rows still name the files."""
    user_id = save_empty_account(world)
    export_id = _add_export_with_files(world, user_id, DataExportStatus.READY)
    world.storage.is_unavailable = True

    _end_all_exports(world, user_id)

    assert _read_status(world, export_id) == ("expired", 2)
    assert len(world.list_export_files()) == 2
