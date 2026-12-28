"""Task tests: retries, the final failure and the options of a background task.

The example task has a real table in the TestDB. `apply(throw=False)` runs a
task in the test like `delay`, and it also runs the retries, without waiting.
"""

import asyncio
import logging
from dataclasses import replace
from typing import ClassVar
from uuid import UUID, uuid4

import allure
import pytest
from celery import Task, states
from pydantic import SecretStr
from sqlalchemy import Integer, func, select, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.core.background_work import BackgroundWorkStoppedError, WorkStopReason
from app.core.database import DatabaseUnavailableError, run_after_commit
from app.core.exceptions import AppException, TemporaryError
from app.worker import background_tasks
from app.worker.background_tasks import create_background_task
from app.worker.celery_app import celery_app
from app.worker.task_base import start_worker_runtime, stop_worker_runtime
from tests.conftest import UNREACHABLE_DATABASE_URL
from tests.support.example_background_work import (
    EXAMPLE_TASK_NAME,
    EXAMPLE_WORK_KIND,
    ExampleWork,
    ExampleWorkRow,
    add_example_work,
    delete_example_work,
    read_example_work,
    register_example_task,
)
from tests.support.worker_runtime import use_own_connection

pytestmark = [allure.feature("server")]

# The rules these tests check.
RETRY_STORY = "RULES §7"
TASK_STORY = "RULES §4.4"
LOG_STORY = "RULES §8"

# Long enough to save a row on the TestDB, short enough for a quick test.
REACHED_TIMEOUT_SECONDS = 1

# An invented text that stands for personal data inside an error.
SECRET_ERROR_TEXT = "Invented Person"  # noqa: S105  (invented)


class ExampleLlmUnavailableError(TemporaryError):
    """A temporary error with its own code, like the LLM integration's."""

    code: ClassVar[str] = "llm_unavailable"


class ExampleBusinessError(AppException):
    """A business error whose code the example table may store."""

    code = "llm_unavailable"
    status = 503
    title = "Invented business problem"


class ExampleOtherBusinessError(AppException):
    """A business error whose code is only for API answers."""

    code = "not_found"
    status = 404
    title = "Invented missing thing"


async def _save_result(session: AsyncSession, work_id: UUID) -> None:
    await session.execute(
        update(ExampleWork)
        .where(ExampleWork.id == work_id)
        .values(result_text="Invented result")
    )


def _run_task(task: Task[[str], None], work_id: UUID) -> str:
    # Gives the state of the last run in Celery's words.
    return task.apply(args=(str(work_id),), throw=False).state


def _read_row(test_database_url: SecretStr, work_id: UUID) -> ExampleWorkRow | None:
    return asyncio.run(read_example_work(test_database_url, work_id))


def _get_app_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.name.startswith("app.")]


def test_background_task_finishes_when_temporary_error_ends(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(RETRY_STORY)

    # Arrange: the first run fails, the second one works.
    work_id = add_example_work(example_work_database)
    calls: list[UUID] = []

    async def fail_once(session: AsyncSession, work_id: UUID) -> None:
        calls.append(work_id)
        await _save_result(session, work_id)
        if len(calls) == 1:
            raise TemporaryError("invented problem")

    # Act
    with register_example_task(celery_app, fail_once) as task:
        state = _run_task(task, work_id)

    # Assert
    assert calls == [work_id, work_id]
    assert state == states.SUCCESS
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="ready",
        error_code=None,
        result_text="Invented result",
        work_start_count=2,
    )


@pytest.mark.parametrize(
    ("error", "expected_error_code"),
    [
        (ExampleLlmUnavailableError("invented problem"), "llm_unavailable"),
        (TemporaryError("invented problem"), "internal_error"),
    ],
    ids=["error with own code", "error without code"],
)
def test_background_task_fails_when_retries_are_used_up(
    example_work_database: SecretStr, error: Exception, expected_error_code: str
) -> None:
    allure.dynamic.story(RETRY_STORY)

    # Arrange
    work_id = add_example_work(example_work_database)
    calls: list[UUID] = []

    async def always_fail(session: AsyncSession, work_id: UUID) -> None:
        calls.append(work_id)
        await _save_result(session, work_id)
        raise error

    # Act
    with register_example_task(celery_app, always_fail) as task:
        _run_task(task, work_id)

    # Assert: the first run and three retries, and no result is saved.
    assert len(calls) == 4
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="failed",
        error_code=expected_error_code,
        result_text=None,
        work_start_count=4,
    )


@pytest.mark.parametrize(
    ("error", "expected_error_code"),
    [
        (ValueError("invented problem"), "internal_error"),
        (ExampleBusinessError(), "llm_unavailable"),
        (ExampleOtherBusinessError(), "internal_error"),
        # Not our time limit, but also not proven to be temporary.
        (TimeoutError("invented problem"), "internal_error"),
    ],
    ids=["unexpected", "business", "business with API code", "timeout"],
)
def test_background_task_does_not_retry_when_error_is_not_temporary(
    example_work_database: SecretStr, error: Exception, expected_error_code: str
) -> None:
    allure.dynamic.story(RETRY_STORY)

    # Arrange
    work_id = add_example_work(example_work_database)
    calls: list[UUID] = []

    async def always_fail(_session: AsyncSession, work_id: UUID) -> None:
        calls.append(work_id)
        raise error

    # Act
    with register_example_task(celery_app, always_fail) as task:
        _run_task(task, work_id)

    # Assert
    assert len(calls) == 1
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="failed", error_code=expected_error_code, result_text=None
    )


def test_background_task_does_not_retry_when_our_time_limit_is_reached(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(RETRY_STORY)

    # Arrange: a long AI task would cost its money again.
    work_id = add_example_work(example_work_database)
    calls: list[UUID] = []

    async def work_forever(_session: AsyncSession, work_id: UUID) -> None:
        calls.append(work_id)
        await asyncio.Event().wait()

    # Act
    with register_example_task(
        celery_app, work_forever, timeout_seconds=REACHED_TIMEOUT_SECONDS
    ) as task:
        _run_task(task, work_id)

    # Assert
    assert len(calls) == 1
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="failed", error_code="internal_error", result_text=None
    )


def test_background_task_retries_when_database_connection_is_lost(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(RETRY_STORY)

    # Arrange: in the first run, Postgres ends the connection of the work.
    work_id = add_example_work(example_work_database)
    calls: list[UUID] = []

    async def lose_connection_once(session: AsyncSession, work_id: UUID) -> None:
        calls.append(work_id)
        if len(calls) == 1:
            result = await session.execute(select(func.pg_backend_pid(type_=Integer)))
            database_process_id = result.scalar_one()

            async def end_connection(connection: AsyncConnection) -> None:
                await connection.execute(
                    select(func.pg_terminate_backend(database_process_id))
                )

            await use_own_connection(example_work_database, end_connection)
        await _save_result(session, work_id)

    # Act
    with register_example_task(celery_app, lose_connection_once) as task:
        _run_task(task, work_id)

    # Assert
    assert len(calls) == 2
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="ready",
        error_code=None,
        result_text="Invented result",
        work_start_count=2,
    )


def test_background_task_logs_and_ends_when_database_is_unreachable(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(RETRY_STORY)

    # Arrange: a runtime whose database never answers. One retry is enough.
    calls: list[UUID] = []

    async def count_call(_session: AsyncSession, work_id: UUID) -> None:
        calls.append(work_id)

    start_worker_runtime(SecretStr(UNREACHABLE_DATABASE_URL))

    # Act
    try:
        with (
            caplog.at_level(logging.INFO, logger="app"),
            register_example_task(
                celery_app, count_call, retry_delays_seconds=(10.0,)
            ) as task,
        ):
            _run_task(task, uuid4())
    finally:
        stop_worker_runtime()

    # Assert: one retry, the failure itself, and that it could not be saved.
    assert calls == []
    assert [record.levelname for record in _get_app_records(caplog)] == [
        "WARNING",
        "ERROR",
        "ERROR",
    ]


def test_failure_function_runs_once_when_retries_are_used_up(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: each run fails with an error of its own.
    work_id = add_example_work(example_work_database)
    errors: list[Exception] = []
    received_errors: list[Exception] = []

    async def always_fail(_session: AsyncSession, _work_id: UUID) -> None:
        errors.append(TemporaryError("invented problem"))
        raise errors[-1]

    async def save_more(session: AsyncSession, work_id: UUID, error: Exception) -> None:
        received_errors.append(error)
        await _save_result(session, work_id)

    # Act
    with register_example_task(
        celery_app, always_fail, failure_function=save_more
    ) as task:
        _run_task(task, work_id)

    # Assert: only the last error, saved together with the status.
    assert len(errors) == 4
    assert received_errors == [errors[-1]]
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="failed",
        error_code="internal_error",
        result_text="Invented result",
        work_start_count=4,
    )


def test_failure_function_does_not_run_when_row_is_deleted(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: the user deletes the item, and then the work fails.
    work_id = add_example_work(example_work_database)
    received_errors: list[Exception] = []

    async def fail_after_delete(_session: AsyncSession, work_id: UUID) -> None:
        await delete_example_work(example_work_database, work_id)
        raise ValueError("invented problem")

    async def save_more(
        _session: AsyncSession, _work_id: UUID, error: Exception
    ) -> None:
        received_errors.append(error)

    # Act
    with register_example_task(
        celery_app, fail_after_delete, failure_function=save_more
    ) as task:
        _run_task(task, work_id)

    # Assert
    assert received_errors == []
    assert _read_row(example_work_database, work_id) is None


def test_background_task_leaves_row_when_failure_function_fails(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange
    work_id = add_example_work(example_work_database)

    async def always_fail(_session: AsyncSession, _work_id: UUID) -> None:
        raise ValueError("invented problem")

    async def refuse_to_save(
        _session: AsyncSession, _work_id: UUID, _error: Exception
    ) -> None:
        raise DatabaseUnavailableError("invented problem of the database")

    # Act
    with register_example_task(
        celery_app, always_fail, failure_function=refuse_to_save
    ) as task:
        _run_task(task, work_id)

    # Assert: status and extra rows come together or not at all.
    row = _read_row(example_work_database, work_id)
    assert row is not None
    assert (row.work_status, row.error_code) == ("processing", None)


def test_background_task_leaves_row_when_failure_cannot_be_saved(
    example_work_database: SecretStr,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(RETRY_STORY)

    # Arrange: the database goes down after the work has failed.
    work_id = add_example_work(example_work_database)

    async def always_fail(_session: AsyncSession, _work_id: UUID) -> None:
        raise ValueError("invented problem")

    async def refuse_to_save(_session: AsyncSession, **_arguments: object) -> None:
        raise DatabaseUnavailableError("invented problem of the database")

    monkeypatch.setattr(background_tasks, "mark_background_work_failed", refuse_to_save)

    # Act
    with (
        caplog.at_level(logging.INFO, logger="app"),
        register_example_task(celery_app, always_fail) as task,
    ):
        _run_task(task, work_id)

    # Assert: the job for stuck work finds the open row. Both errors are logged.
    row = _read_row(example_work_database, work_id)
    assert row is not None
    assert row.work_status in {"queued", "processing"}
    logged_error_types = [
        type(record.exc_info[1])
        for record in _get_app_records(caplog)
        if record.levelname == "ERROR" and record.exc_info
    ]
    assert logged_error_types == [DatabaseUnavailableError, ValueError]


def test_background_task_keeps_ready_when_error_comes_after_commit(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: the work is saved, then a callback is too slow for the limit.
    work_id = add_example_work(example_work_database)

    async def wait_forever() -> None:
        await asyncio.Event().wait()

    async def work_with_slow_callback(session: AsyncSession, work_id: UUID) -> None:
        run_after_commit(session, wait_forever)
        await _save_result(session, work_id)

    # Act
    with register_example_task(
        celery_app, work_with_slow_callback, timeout_seconds=REACHED_TIMEOUT_SECONDS
    ) as task:
        state = _run_task(task, work_id)

    # Assert: the task did fail, but the finished work stays.
    assert state == states.IGNORED
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="ready", error_code=None, result_text="Invented result"
    )


def test_background_task_keeps_final_status_when_service_sets_it(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: a service can end the work as failed itself, together with other
    # rows, for example a transaction that must not be counted.
    work_id = add_example_work(example_work_database)

    async def end_as_failed(session: AsyncSession, work_id: UUID) -> None:
        await session.execute(
            update(ExampleWork)
            .where(ExampleWork.id == work_id)
            .values(work_status="failed", error_code="llm_unavailable")
        )

    # Act
    with register_example_task(celery_app, end_as_failed) as task:
        state = _run_task(task, work_id)

    # Assert
    assert state == states.SUCCESS
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="failed", error_code="llm_unavailable", result_text=None
    )


@pytest.mark.parametrize("work_fails_then", [False, True], ids=["works", "fails"])
def test_background_task_ends_quietly_when_row_is_deleted_during_work(
    example_work_database: SecretStr,
    caplog: pytest.LogCaptureFixture,
    work_fails_then: bool,
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: the user deletes the item while the AI works. A write that needs
    # the row can then fail, for example with a foreign key.
    work_id = add_example_work(example_work_database)
    called_names: list[str] = []

    async def record_callback() -> None:
        called_names.append("callback")

    async def lose_row(session: AsyncSession, work_id: UUID) -> None:
        run_after_commit(session, record_callback)
        await delete_example_work(example_work_database, work_id)
        if work_fails_then:
            raise LookupError("invented problem")

    # Act
    with (
        caplog.at_level(logging.INFO, logger="app"),
        register_example_task(celery_app, lose_row) as task,
    ):
        _run_task(task, work_id)

    # Assert: nothing is saved, no callback runs, and it is no error.
    assert _read_row(example_work_database, work_id) is None
    assert called_names == []
    [record] = _get_app_records(caplog)
    assert record.levelname == "INFO"
    assert vars(record).get("reason") == "row_deleted"


@pytest.mark.parametrize("reason", list(WorkStopReason))
def test_background_task_says_whether_its_result_was_saved(
    reason: WorkStopReason,
    example_work_database: SecretStr,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOG_STORY)
    work_id = add_example_work(example_work_database)

    async def stop(session: AsyncSession, work_id: UUID) -> None:
        raise BackgroundWorkStoppedError(reason)

    with (
        caplog.at_level(logging.INFO, logger="app"),
        register_example_task(celery_app, stop) as task,
    ):
        state = _run_task(task, work_id)

    assert state == states.SUCCESS
    [record] = _get_app_records(caplog)
    assert (record.levelname, record.getMessage()) == (
        "INFO",
        "A background task has saved its result"
        if reason == WorkStopReason.RESULT_SAVED
        else "A background task had nothing to do or to save",
    )
    assert vars(record).get("reason") == reason


def test_background_task_logs_retry_and_failure_without_error_text(
    example_work_database: SecretStr, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(LOG_STORY)

    # Arrange
    work_id = add_example_work(example_work_database)

    async def always_fail(_session: AsyncSession, _work_id: UUID) -> None:
        raise ExampleLlmUnavailableError(SECRET_ERROR_TEXT)

    # Act: Celery's own lines are recorded too.
    with (
        caplog.at_level(logging.INFO),
        register_example_task(celery_app, always_fail) as task,
    ):
        _run_task(task, work_id)

    # Assert: three warnings, then one error.
    *retry_records, failure_record = _get_app_records(caplog)
    assert [record.levelname for record in retry_records] == ["WARNING"] * 3
    for attempt, record in enumerate(retry_records, start=1):
        fields = vars(record)
        assert fields.get("task_name") == EXAMPLE_TASK_NAME
        assert fields.get("work_id") == work_id
        assert fields.get("attempt") == attempt
        assert fields.get("error_type") == "ExampleLlmUnavailableError"
        assert record.exc_info is None

    # Assert: the failure has the traceback of the real error.
    failure_fields = vars(failure_record)
    assert failure_record.levelname == "ERROR"
    assert failure_fields.get("task_name") == EXAMPLE_TASK_NAME
    assert failure_fields.get("work_id") == work_id
    assert failure_fields.get("attempt") == 4
    assert failure_fields.get("error_code") == "llm_unavailable"
    assert isinstance(failure_record.exc_info, tuple)
    assert isinstance(failure_record.exc_info[1], ExampleLlmUnavailableError)

    # Assert: no other line has the error, also not one of Celery's lines.
    for record in caplog.records:
        if record is not failure_record:
            assert SECRET_ERROR_TEXT not in repr(vars(record))


def test_background_task_waits_longer_before_each_retry(
    example_work_database: SecretStr, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(RETRY_STORY)

    # Arrange
    work_id = add_example_work(example_work_database)

    async def always_fail(_session: AsyncSession, _work_id: UUID) -> None:
        raise TemporaryError("invented problem")

    # Act
    with (
        caplog.at_level(logging.INFO, logger="app"),
        register_example_task(celery_app, always_fail) as task,
    ):
        _run_task(task, work_id)

    # Assert: about 10, 20 and 40 seconds, and never exactly, so many tasks
    # that failed together do not all come back together.
    delays = [
        vars(record).get("retry_in_seconds", 0.0)
        for record in _get_app_records(caplog)
        if record.levelname == "WARNING"
    ]
    assert [
        middle * 0.8 <= delay <= middle * 1.2
        for delay, middle in zip(delays, (10, 20, 40), strict=True)
    ] == [True, True, True]
    assert delays != [10, 20, 40]


@pytest.mark.parametrize(
    ("work_fails", "expected_status"),
    [(False, "sent"), (True, "failed")],
    ids=["works", "fails"],
)
def test_background_task_uses_own_statuses_when_table_has_other_words(
    example_work_database: SecretStr, work_fails: bool, expected_status: str
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: like the email of a reply. It goes from `queued` to `sent`, and
    # its table has no column for the error code of the email.
    email_kind = replace(
        EXAMPLE_WORK_KIND,
        running_status="queued",
        done_status="sent",
        error_code_column=None,
    )
    work_id = add_example_work(example_work_database)

    async def send_email(_session: AsyncSession, _work_id: UUID) -> None:
        if work_fails:
            raise ValueError("invented problem")

    # Act
    with register_example_task(celery_app, send_email, work_kind=email_kind) as task:
        _run_task(task, work_id)

    # Assert
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status=expected_status, error_code=None, result_text=None
    )


def test_create_background_task_sets_safe_options() -> None:
    allure.dynamic.story(TASK_STORY)

    # Act
    with register_example_task(celery_app, _save_result, timeout_seconds=1800) as task:
        # Assert: a message is removed only after the work, and it comes back
        # when the process dies. The hard limit leaves time to clean up.
        assert task.acks_late is True
        assert task.reject_on_worker_lost is True
        assert task.ignore_result is True
        assert task.store_errors_even_if_ignored is False
        assert task.time_limit == 1830
        assert task.soft_time_limit is None
        assert task.max_retries == 3


@pytest.mark.parametrize("timeout_seconds", [0, -1, 1801])
def test_create_background_task_refuses_wrong_time_limit(timeout_seconds: int) -> None:
    allure.dynamic.story(TASK_STORY)

    # Act and assert: the mistake is seen when the module is imported.
    with pytest.raises(ValueError, match="timeout_seconds"):
        create_background_task(
            celery_app,
            name=EXAMPLE_TASK_NAME,
            work_kind=EXAMPLE_WORK_KIND,
            service_function=_save_result,
            timeout_seconds=timeout_seconds,
        )
    assert EXAMPLE_TASK_NAME not in celery_app.tasks


def test_create_background_task_refuses_more_retries_than_starts() -> None:
    allure.dynamic.story(RETRY_STORY)

    # Act and assert: six retries need seven starts, but only six are allowed.
    with pytest.raises(ValueError, match="retry_delays_seconds"):
        create_background_task(
            celery_app,
            name=EXAMPLE_TASK_NAME,
            work_kind=EXAMPLE_WORK_KIND,
            service_function=_save_result,
            timeout_seconds=60,
            retry_delays_seconds=(1.0,) * 6,
        )
    assert EXAMPLE_TASK_NAME not in celery_app.tasks


def test_create_background_task_takes_own_retry_delays() -> None:
    allure.dynamic.story(RETRY_STORY)

    # Act
    with register_example_task(
        celery_app, _save_result, retry_delays_seconds=(5.0,)
    ) as task:
        # Assert
        assert task.max_retries == 1
