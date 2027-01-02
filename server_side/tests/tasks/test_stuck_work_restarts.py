"""Task tests: the periodic job sends the task of stuck background work again.

The job runs on real rows in the TestDB. Most tests only record what it sends.
The others let the sent task run at once, so they see how the row ends.
"""

import asyncio
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from uuid import UUID

import allure
import pytest
from celery import Task
from pydantic import SecretStr
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import (
    BackgroundWorkKind,
    StuckWork,
    do_background_work,
    prepare_stuck_work_restarts,
)
from app.worker import maintenance_tasks
from app.worker.celery_app import celery_app
from app.worker.maintenance_tasks import restart_stuck_background_work
from tests.support.celery_tasks import run_tasks_eagerly
from tests.support.example_background_work import (
    EXAMPLE_WORK_KIND,
    ExampleWork,
    ExampleWorkRow,
    add_old_example_works,
    delete_example_work,
    read_example_work,
    read_example_work_age,
    register_example_task,
)
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("server")]

# The rules these tests check.
STUCK_WORK_STORY = "RULES §4.4"
LOG_STORY = "RULES §8"

# Work is stuck when nobody changed its row for 15 minutes.
STUCK_AGE_MINUTES = 16
YOUNG_AGE_MINUTES = 14

# Like the email of a reply: its table has no status for running work.
EMAIL_KIND = replace(
    EXAMPLE_WORK_KIND,
    running_status="queued",
    done_status="sent",
    error_code_column=None,
)
# Like a knowledge source: its table has other words.
KNOWLEDGE_KIND = replace(
    EXAMPLE_WORK_KIND, waiting_status="pending", done_status="indexed"
)


async def _save_result(session: AsyncSession, work_id: UUID) -> None:
    await session.execute(
        update(ExampleWork)
        .where(ExampleWork.id == work_id)
        .values(result_text="Invented result")
    )


def _read_row(test_database_url: SecretStr, work_id: UUID) -> ExampleWorkRow | None:
    return asyncio.run(read_example_work(test_database_url, work_id))


def _read_age(test_database_url: SecretStr, work_id: UUID) -> timedelta:
    return asyncio.run(read_example_work_age(test_database_url, work_id))


def _record_sent_ids(
    monkeypatch: pytest.MonkeyPatch, task: Task[[str], None]
) -> list[UUID]:
    # The task is not sent to Redis. The list fills while the job runs.
    sent_ids: list[UUID] = []

    def record_id(work_id_text: str) -> None:
        sent_ids.append(UUID(work_id_text))

    monkeypatch.setattr(task, "delay", record_id)
    return sent_ids


def _get_app_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.name.startswith("app.")]


@pytest.mark.parametrize(
    ("work_kind", "status", "start_count"),
    [
        (EXAMPLE_WORK_KIND, "queued", 0),
        (EXAMPLE_WORK_KIND, "processing", 2),
        (EMAIL_KIND, "queued", 1),
        (KNOWLEDGE_KIND, "pending", 0),
        (KNOWLEDGE_KIND, "processing", 1),
    ],
    ids=["queued", "processing", "email", "pending", "other words"],
)
def test_job_sends_stuck_work_again_and_keeps_its_status(
    example_work_database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
    work_kind: BackgroundWorkKind,
    status: str,
    start_count: int,
) -> None:
    allure.dynamic.story(STUCK_WORK_STORY)

    # Arrange
    [work_id] = add_old_example_works(
        example_work_database,
        STUCK_AGE_MINUTES,
        work_status=status,
        work_start_count=start_count,
    )

    # Act
    with register_example_task(celery_app, _save_result, work_kind=work_kind) as task:
        sent_ids = _record_sent_ids(monkeypatch, task)
        restart_stuck_background_work()

    # Assert: only the start of the task changes the status and the count.
    assert sent_ids == [work_id]
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status=status,
        error_code=None,
        result_text=None,
        work_start_count=start_count,
    )


@pytest.mark.parametrize("status", ["queued", "processing"])
def test_job_leaves_young_work_alone(
    example_work_database: SecretStr, monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    allure.dynamic.story(STUCK_WORK_STORY)

    # Arrange: the old row shows that the job did run.
    _, old_work_id = add_old_example_works(
        example_work_database, YOUNG_AGE_MINUTES, STUCK_AGE_MINUTES, work_status=status
    )

    # Act
    with register_example_task(celery_app, _save_result) as task:
        sent_ids = _record_sent_ids(monkeypatch, task)
        restart_stuck_background_work()

    # Assert
    assert sent_ids == [old_work_id]


@pytest.mark.parametrize(
    ("work_kind", "ended_status"),
    [
        (EXAMPLE_WORK_KIND, "ready"),
        (EXAMPLE_WORK_KIND, "failed"),
        (EMAIL_KIND, "sent"),
        (KNOWLEDGE_KIND, "indexed"),
    ],
    ids=["ready", "failed", "sent", "indexed"],
)
def test_job_leaves_ended_work_alone(
    example_work_database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
    work_kind: BackgroundWorkKind,
    ended_status: str,
) -> None:
    allure.dynamic.story(STUCK_WORK_STORY)

    # Arrange: the open row shows that the job did run.
    add_old_example_works(
        example_work_database, STUCK_AGE_MINUTES, work_status=ended_status
    )
    [open_work_id] = add_old_example_works(
        example_work_database, STUCK_AGE_MINUTES, work_status=work_kind.waiting_status
    )

    # Act
    with register_example_task(celery_app, _save_result, work_kind=work_kind) as task:
        sent_ids = _record_sent_ids(monkeypatch, task)
        restart_stuck_background_work()

    # Assert
    assert sent_ids == [open_work_id]


def test_job_leaves_work_alone_while_another_run_does_it(
    example_work_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(STUCK_WORK_STORY)

    # Arrange: two old rows. Another connection works on the first one, for
    # longer than 15 minutes. The job runs in the middle of this work.
    working_id, abandoned_id = add_old_example_works(
        example_work_database,
        STUCK_AGE_MINUTES,
        STUCK_AGE_MINUTES,
        work_status="processing",
        work_start_count=1,
    )

    async def run_job_during_work(_session: AsyncSession, _work_id: UUID) -> None:
        await asyncio.to_thread(restart_stuck_background_work)

    async def do_long_work(session: AsyncSession) -> None:
        await do_background_work(
            session, EXAMPLE_WORK_KIND, working_id, run_job_during_work
        )

    # Act
    with register_example_task(celery_app, _save_result) as task:
        sent_ids = _record_sent_ids(monkeypatch, task)
        asyncio.run(use_own_session(example_work_database, do_long_work))

    # Assert
    assert sent_ids == [abandoned_id]


def test_first_job_after_a_pause_sends_old_and_new_stuck_work(
    example_work_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("MEMORY D-284")

    # Arrange: stuck since three days, since an hour and since a minute.
    three_days, one_hour = 3 * 24 * 60, 60
    work_ids = add_old_example_works(
        example_work_database, three_days, one_hour, STUCK_AGE_MINUTES
    )

    # Act
    with register_example_task(celery_app, _save_result) as task:
        sent_ids = _record_sent_ids(monkeypatch, task)
        restart_stuck_background_work()
        restart_stuck_background_work()

    # Assert: each one once, and the oldest first.
    assert sent_ids == list(work_ids)


def test_second_job_right_after_the_first_sends_nothing(
    example_work_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(STUCK_WORK_STORY)

    # Arrange
    [work_id] = add_old_example_works(example_work_database, STUCK_AGE_MINUTES)

    # Act
    with register_example_task(celery_app, _save_result) as task:
        sent_ids = _record_sent_ids(monkeypatch, task)
        restart_stuck_background_work()
        restart_stuck_background_work()

    # Assert: the 15 minutes of this row begin again.
    assert sent_ids == [work_id]
    assert _read_age(example_work_database, work_id) < timedelta(minutes=1)


def test_job_sends_the_message_after_its_commit(
    example_work_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("RULES §4.2")

    # Arrange: at each send, look at the row from outside. A thread of its own
    # does it, so this works wherever the job sends its message.
    [work_id] = add_old_example_works(example_work_database, STUCK_AGE_MINUTES)
    ages_at_send: list[timedelta] = []

    def look_from_outside(work_id_text: str) -> None:
        with ThreadPoolExecutor(max_workers=1) as executor:
            age = executor.submit(
                _read_age, example_work_database, UUID(work_id_text)
            ).result()
        ages_at_send.append(age)

    # Act
    with register_example_task(celery_app, _save_result) as task:
        monkeypatch.setattr(task, "delay", look_from_outside)
        restart_stuck_background_work()

    # Assert: the change of the job is already visible to everybody.
    assert len(ages_at_send) == 1
    assert ages_at_send[0] < timedelta(minutes=1)
    assert _read_age(example_work_database, work_id) < timedelta(minutes=1)


def test_two_jobs_at_the_same_time_send_each_row_once(
    example_work_database: SecretStr,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(STUCK_WORK_STORY)

    # Arrange: the first job has chosen its rows and has not committed yet. In
    # this moment, the second job runs from its start to its end.
    work_ids = add_old_example_works(example_work_database, 30, 20)

    async def choose_rows_beside_second_job(session: AsyncSession) -> list[StuckWork]:
        stuck_works = await prepare_stuck_work_restarts(session, EXAMPLE_WORK_KIND)
        await asyncio.to_thread(restart_stuck_background_work)
        return stuck_works

    # Act
    with (
        caplog.at_level(logging.INFO, logger="app"),
        register_example_task(celery_app, _save_result) as task,
    ):
        sent_by_second_job = _record_sent_ids(monkeypatch, task)
        chosen_by_first_job = asyncio.run(
            use_own_session(example_work_database, choose_rows_beside_second_job)
        )

    # Assert: the second job did not wait and had no error.
    assert [stuck_work.work_id for stuck_work in chosen_by_first_job] == work_ids
    assert sent_by_second_job == []
    assert _get_app_records(caplog) == []


def test_job_sends_the_100_oldest_rows_first(
    example_work_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(STUCK_WORK_STORY)

    # Arrange: 101 rows. The youngest one was saved first.
    work_ids = add_old_example_works(example_work_database, *range(20, 121))
    oldest_first = work_ids[::-1]

    # Act
    with register_example_task(celery_app, _save_result) as task:
        sent_ids = _record_sent_ids(monkeypatch, task)
        restart_stuck_background_work()
        sent_by_first_run = list(sent_ids)
        restart_stuck_background_work()

    # Assert: the next run takes the rest.
    assert sent_by_first_run == oldest_first[:100]
    assert sent_ids == oldest_first


def test_job_goes_on_with_next_kind_when_one_kind_fails(
    example_work_database: SecretStr,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(STUCK_WORK_STORY)

    # Arrange: the kind that comes first has a problem in the database.
    [work_id] = add_old_example_works(example_work_database, STUCK_AGE_MINUTES)
    broken_kind = replace(EXAMPLE_WORK_KIND, name="broken_work")
    prepared_kinds: list[str] = []

    async def fail_for_broken_kind(
        session: AsyncSession, work_kind: BackgroundWorkKind
    ) -> list[StuckWork]:
        prepared_kinds.append(work_kind.name)
        if work_kind is broken_kind:
            raise LookupError("invented problem")
        return await prepare_stuck_work_restarts(session, work_kind)

    monkeypatch.setattr(
        maintenance_tasks, "prepare_stuck_work_restarts", fail_for_broken_kind
    )

    # Act: an error that leaves the job is kept for the asserts.
    job_error: Exception | None = None
    with (
        caplog.at_level(logging.ERROR, logger="app"),
        register_example_task(
            celery_app,
            _save_result,
            work_kind=broken_kind,
            task_name="tests.do_broken_work",
        ),
        register_example_task(celery_app, _save_result) as task,
    ):
        sent_ids = _record_sent_ids(monkeypatch, task)
        try:
            restart_stuck_background_work()
        except LookupError as error:
            job_error = error

    # Assert: the kinds of the app itself come before the two of this test.
    assert prepared_kinds[-2:] == ["broken_work", "example_work"]
    assert sent_ids == [work_id]
    assert job_error is None
    [record] = _get_app_records(caplog)
    assert record.levelname == "ERROR"
    assert vars(record).get("work_kind") == "broken_work"
    assert isinstance(record.exc_info, tuple)
    assert isinstance(record.exc_info[1], LookupError)


def test_job_logs_one_error_when_redis_is_down(
    example_work_database: SecretStr, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(STUCK_WORK_STORY)

    # Arrange: in the tests, nothing listens at the address of the task queue,
    # so a real send fails.
    work_ids = add_old_example_works(example_work_database, 30, 20)

    # Act
    with (
        caplog.at_level(logging.INFO, logger="app"),
        register_example_task(celery_app, _save_result),
    ):
        restart_stuck_background_work()

    # Assert: one error, and no line says that a row was restarted.
    [record] = _get_app_records(caplog)
    assert record.levelname == "ERROR"
    assert vars(record).get("work_kind") == "example_work"

    # Assert: both rows stay open and are found again after 15 minutes.
    for work_id in work_ids:
        assert _read_row(example_work_database, work_id) == ExampleWorkRow(
            work_status="queued",
            error_code=None,
            result_text=None,
            work_start_count=0,
        )
        assert _read_age(example_work_database, work_id) < timedelta(minutes=1)


def test_restarted_work_really_runs_and_ends_ready(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(STUCK_WORK_STORY)

    # Arrange: the first start ended with its worker.
    [work_id] = add_old_example_works(
        example_work_database,
        STUCK_AGE_MINUTES,
        work_status="processing",
        work_start_count=1,
    )

    # Act
    with (
        register_example_task(celery_app, _save_result),
        run_tasks_eagerly(celery_app),
    ):
        restart_stuck_background_work()

    # Assert
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="ready",
        error_code=None,
        result_text="Invented result",
        work_start_count=2,
    )


def test_restarted_work_fails_when_it_was_started_six_times(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(STUCK_WORK_STORY)

    # Arrange
    [work_id] = add_old_example_works(
        example_work_database,
        STUCK_AGE_MINUTES,
        work_status="processing",
        work_start_count=6,
    )

    # Act
    with (
        register_example_task(celery_app, _save_result),
        run_tasks_eagerly(celery_app),
    ):
        restart_stuck_background_work()

    # Assert: so restarts end, and the user can ask for the work again.
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="failed",
        error_code="internal_error",
        result_text=None,
        work_start_count=6,
    )


def test_restarted_work_ends_quietly_when_row_is_deleted_before_start(
    example_work_database: SecretStr,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(STUCK_WORK_STORY)

    # Arrange: the user deletes the item after the commit of the job.
    [work_id] = add_old_example_works(example_work_database, STUCK_AGE_MINUTES)

    def delete_row_and_run(task: Task[[str], None]) -> Callable[[str], None]:
        def run_after_deletion(work_id_text: str) -> None:
            asyncio.run(delete_example_work(example_work_database, UUID(work_id_text)))
            task.apply(args=(work_id_text,), throw=False)

        return run_after_deletion

    # Act
    with (
        caplog.at_level(logging.INFO, logger="app"),
        register_example_task(celery_app, _save_result) as task,
    ):
        monkeypatch.setattr(task, "delay", delete_row_and_run(task))
        restart_stuck_background_work()

    # Assert: no error, only the line of the task and the line of the job.
    assert _read_row(example_work_database, work_id) is None
    task_record, job_record = _get_app_records(caplog)
    assert task_record.levelname == "INFO"
    assert vars(task_record).get("reason") == "row_deleted"
    assert job_record.levelname == "WARNING"


def test_job_logs_one_warning_per_restarted_row(
    example_work_database: SecretStr,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(LOG_STORY)

    # Arrange
    older_id, younger_id = add_old_example_works(
        example_work_database, 40, 20, work_start_count=3
    )

    # Act
    with (
        caplog.at_level(logging.INFO, logger="app"),
        register_example_task(celery_app, _save_result) as task,
    ):
        _record_sent_ids(monkeypatch, task)
        restart_stuck_background_work()

    # Assert: ids, words and numbers only. All other fields are Python's own.
    records = _get_app_records(caplog)
    assert [record.levelname for record in records] == ["WARNING", "WARNING"]
    standard_fields = set(vars(logging.makeLogRecord({}))) | {"message"}
    logged_fields = [
        {
            name: value
            for name, value in vars(record).items()
            if name not in standard_fields
        }
        for record in records
    ]
    assert logged_fields == [
        {
            "work_kind": "example_work",
            "work_id": work_id,
            "old_status": "queued",
            "start_count": 3,
            "age_minutes": age_minutes,
        }
        for work_id, age_minutes in ((older_id, 40), (younger_id, 20))
    ]


def test_job_logs_nothing_when_no_work_is_stuck(
    example_work_database: SecretStr, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(LOG_STORY)

    # Arrange
    add_old_example_works(example_work_database, YOUNG_AGE_MINUTES)

    # Act
    with (
        caplog.at_level(logging.INFO, logger="app"),
        register_example_task(celery_app, _save_result),
    ):
        restart_stuck_background_work()

    # Assert
    assert _get_app_records(caplog) == []
