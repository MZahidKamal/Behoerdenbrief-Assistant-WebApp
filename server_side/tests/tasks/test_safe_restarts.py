"""Task tests: a task that comes a second time never does its work twice.

A message can come again after a retry, a crash of the worker or a restart of
stuck work. These tests use two real connections to the TestDB, because the
lock between two runs lives in Postgres.
"""

import asyncio
import logging
import threading
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import partial
from uuid import UUID, uuid4

import allure
import pytest
from celery import Task, states
from pydantic import SecretStr
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import (
    BackgroundWorkStoppedError,
    WorkStopReason,
    claim_background_work,
    do_background_work,
    mark_background_work_failed,
)
from app.core.database import create_database_engine, create_session_factory
from app.worker import background_tasks
from app.worker.celery_app import celery_app
from app.worker.task_base import run_async
from tests.support.example_background_work import (
    EXAMPLE_TIMEOUT_SECONDS,
    EXAMPLE_WORK_KIND,
    ExampleWork,
    ExampleWorkRow,
    add_example_work,
    read_example_work,
    register_example_task,
)

pytestmark = [allure.feature("server")]

# The rule these tests check: every task is safe to run twice.
SAFE_RESTART_STORY = "RULES §4.4"


async def _save_result(session: AsyncSession, work_id: UUID) -> None:
    await session.execute(
        update(ExampleWork)
        .where(ExampleWork.id == work_id)
        .values(result_text="Invented result")
    )


def _run_task(task: Task[[str], None], work_id: UUID) -> str:
    return task.apply(args=(str(work_id),), throw=False).state


def _read_row(test_database_url: SecretStr, work_id: UUID) -> ExampleWorkRow | None:
    return asyncio.run(read_example_work(test_database_url, work_id))


def _get_app_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.name.startswith("app.")]


async def _use_other_session[ResultType](
    test_database_url: SecretStr,
    session_function: Callable[[AsyncSession], Awaitable[ResultType]],
) -> ResultType:
    # Another connection, like the one of a second worker process.
    engine = create_database_engine(test_database_url)
    try:
        async with create_session_factory(engine)() as session, session.begin():
            return await session_function(session)
    finally:
        await engine.dispose()


@pytest.mark.parametrize(
    "ended_status", ["ready", "failed", None], ids=["done", "failed", "gone"]
)
def test_background_task_does_nothing_when_work_has_ended(
    example_work_database: SecretStr,
    caplog: pytest.LogCaptureFixture,
    ended_status: str | None,
) -> None:
    allure.dynamic.story(SAFE_RESTART_STORY)

    # Arrange
    if ended_status is None:
        work_id = uuid4()
    else:
        work_id = add_example_work(
            example_work_database, work_status=ended_status, work_start_count=1
        )
    row_before = _read_row(example_work_database, work_id)
    calls: list[UUID] = []

    async def count_call(_session: AsyncSession, work_id: UUID) -> None:
        calls.append(work_id)

    # Act
    with (
        caplog.at_level(logging.INFO, logger="app"),
        register_example_task(celery_app, count_call) as task,
    ):
        state = _run_task(task, work_id)

    # Assert: no work, no change and no error, only one line that says why.
    assert calls == []
    assert state == states.SUCCESS
    assert _read_row(example_work_database, work_id) == row_before
    [record] = _get_app_records(caplog)
    assert record.levelname == "INFO"
    expected_reason = "row_deleted" if ended_status is None else "work_ended"
    assert vars(record).get("reason") == expected_reason
    assert vars(record).get("work_id") == work_id


def test_background_task_commits_its_start_before_the_work(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(SAFE_RESTART_STORY)

    # Arrange: the work looks at its row like the frontend, from outside.
    work_id = add_example_work(example_work_database)
    rows_during_work: list[ExampleWorkRow | None] = []

    async def look_from_outside(_session: AsyncSession, work_id: UUID) -> None:
        rows_during_work.append(await read_example_work(example_work_database, work_id))

    # Act
    with register_example_task(celery_app, look_from_outside) as task:
        _run_task(task, work_id)

    # Assert: a crash in the work would also be counted.
    assert rows_during_work == [
        ExampleWorkRow(
            work_status="processing",
            error_code=None,
            result_text=None,
            work_start_count=1,
        )
    ]


def test_background_task_does_work_once_when_two_runs_meet(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(SAFE_RESTART_STORY)

    # Arrange: the first run stays in its work until the second run has ended.
    # Events decide the order, so no fixed waiting time is needed.
    work_id = add_example_work(example_work_database)
    calls: list[UUID] = []
    first_run_works = threading.Event()
    second_run_has_ended = threading.Event()

    async def work_slowly(session: AsyncSession, work_id: UUID) -> None:
        calls.append(work_id)
        if len(calls) == 1:
            first_run_works.set()
            await asyncio.to_thread(second_run_has_ended.wait, EXAMPLE_TIMEOUT_SECONDS)
        await _save_result(session, work_id)

    # Act: each run has its own thread and its own connection.
    with (
        register_example_task(celery_app, work_slowly) as task,
        ThreadPoolExecutor(max_workers=1) as executor,
    ):
        first_run = executor.submit(_run_task, task, work_id)
        try:
            assert first_run_works.wait(EXAMPLE_TIMEOUT_SECONDS)
            second_state = _run_task(task, work_id)
        finally:
            second_run_has_ended.set()
        first_state = first_run.result(timeout=EXAMPLE_TIMEOUT_SECONDS)

    # Assert
    assert calls == [work_id]
    assert (first_state, second_state) == (states.SUCCESS, states.SUCCESS)
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="ready", error_code=None, result_text="Invented result"
    )


def test_background_task_starts_again_when_work_was_abandoned(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(SAFE_RESTART_STORY)

    # Arrange: a dead worker left the row, and its lock ended with it.
    work_id = add_example_work(
        example_work_database, work_status="processing", work_start_count=1
    )

    # Act
    with register_example_task(celery_app, _save_result) as task:
        _run_task(task, work_id)

    # Assert
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="ready",
        error_code=None,
        result_text="Invented result",
        work_start_count=2,
    )


def test_background_task_works_when_it_starts_the_sixth_time(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(SAFE_RESTART_STORY)

    # Arrange
    work_id = add_example_work(
        example_work_database, work_status="processing", work_start_count=5
    )

    # Act
    with register_example_task(celery_app, _save_result) as task:
        _run_task(task, work_id)

    # Assert
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="ready",
        error_code=None,
        result_text="Invented result",
        work_start_count=6,
    )


def test_background_task_fails_when_it_starts_the_seventh_time(
    example_work_database: SecretStr, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(SAFE_RESTART_STORY)

    # Arrange: six starts ended in a crash of the worker.
    work_id = add_example_work(
        example_work_database, work_status="processing", work_start_count=6
    )
    calls: list[UUID] = []

    async def count_call(_session: AsyncSession, work_id: UUID) -> None:
        calls.append(work_id)

    # Act
    with (
        caplog.at_level(logging.INFO, logger="app"),
        register_example_task(celery_app, count_call) as task,
    ):
        _run_task(task, work_id)

    # Assert: the message never comes back, and the user can try again.
    assert calls == []
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="failed",
        error_code="internal_error",
        result_text=None,
        work_start_count=6,
    )
    [record] = _get_app_records(caplog)
    assert record.levelname == "ERROR"
    assert vars(record).get("work_id") == work_id
    assert vars(record).get("error_code") == "internal_error"


def test_background_task_retries_when_database_is_too_slow_to_start(
    example_work_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SAFE_RESTART_STORY)

    # Arrange: the first start reaches its short limit. No work has begun, so
    # this limit costs nothing and is temporary.
    work_id = add_example_work(example_work_database)
    claims: list[UUID] = []

    async def claim_slowly_once(session: AsyncSession, **arguments: UUID) -> bool:
        claims.append(work_id)
        if len(claims) == 1:
            await asyncio.Event().wait()
        return await claim_background_work(session, EXAMPLE_WORK_KIND, work_id)

    monkeypatch.setattr(background_tasks, "claim_background_work", claim_slowly_once)
    monkeypatch.setattr(background_tasks, "STATUS_STEP_TIMEOUT_SECONDS", 1.0)

    # Act
    with register_example_task(celery_app, _save_result) as task:
        _run_task(task, work_id)

    # Assert
    assert len(claims) == 2
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="ready", error_code=None, result_text="Invented result"
    )


def test_other_run_cannot_work_or_fail_the_row_while_work_runs(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(SAFE_RESTART_STORY)

    # Arrange: inside the work, a second run tries each of its steps.
    work_id = add_example_work(example_work_database)
    stop_reasons: list[WorkStopReason] = []
    other_calls: list[UUID] = []

    async def count_call(_session: AsyncSession, work_id: UUID) -> None:
        other_calls.append(work_id)

    async def try_all_steps(session: AsyncSession, work_id: UUID) -> None:
        for step in (
            lambda other: claim_background_work(other, EXAMPLE_WORK_KIND, work_id),
            lambda other: do_background_work(
                other, EXAMPLE_WORK_KIND, work_id, count_call
            ),
        ):
            try:
                await _use_other_session(example_work_database, step)
            except BackgroundWorkStoppedError as error:
                stop_reasons.append(error.reason)
        await _use_other_session(
            example_work_database,
            lambda other: mark_background_work_failed(
                other, EXAMPLE_WORK_KIND, work_id, "internal_error"
            ),
        )
        await _save_result(session, work_id)

    # Act
    with register_example_task(celery_app, try_all_steps) as task:
        _run_task(task, work_id)

    # Assert
    assert stop_reasons == [WorkStopReason.OTHER_RUN, WorkStopReason.OTHER_RUN]
    assert other_calls == []
    assert _read_row(example_work_database, work_id) == ExampleWorkRow(
        work_status="ready", error_code=None, result_text="Invented result"
    )


def test_lock_holds_only_for_same_kind_and_same_row(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(SAFE_RESTART_STORY)

    # Arrange: one row can have two kinds of work, for example a reply that is
    # written and later sent by email.
    work_id = add_example_work(example_work_database)
    other_work_id = add_example_work(example_work_database)
    other_kind = replace(EXAMPLE_WORK_KIND, name="other_example_work")
    claims: list[bool] = []

    async def claim_other_work(_session: AsyncSession, work_id: UUID) -> None:
        for kind, id_to_claim in (
            (EXAMPLE_WORK_KIND, other_work_id),
            (other_kind, work_id),
        ):
            claims.append(
                await _use_other_session(
                    example_work_database,
                    partial(claim_background_work, work_kind=kind, work_id=id_to_claim),
                )
            )

    # Act
    with register_example_task(celery_app, claim_other_work) as task:
        _run_task(task, work_id)

    # Assert
    assert claims == [True, True]


@pytest.mark.parametrize(
    ("status", "expected_reason"),
    [
        # Another run finished, and the user asked for the work again. That new
        # request has its own message.
        ("queued", WorkStopReason.WORK_ENDED),
        ("ready", WorkStopReason.WORK_ENDED),
        (None, WorkStopReason.ROW_DELETED),
    ],
    ids=["asked again", "done", "gone"],
)
def test_do_background_work_stops_when_row_changed_after_the_claim(
    example_work_database: SecretStr,
    status: str | None,
    expected_reason: WorkStopReason,
) -> None:
    allure.dynamic.story(SAFE_RESTART_STORY)

    # Arrange
    if status is None:
        work_id = uuid4()
    else:
        work_id = add_example_work(example_work_database, work_status=status)
    calls: list[UUID] = []

    async def count_call(_session: AsyncSession, work_id: UUID) -> None:
        calls.append(work_id)

    # Act
    with pytest.raises(BackgroundWorkStoppedError) as error_info:
        run_async(
            lambda session: do_background_work(
                session, EXAMPLE_WORK_KIND, work_id, count_call
            ),
            timeout_seconds=EXAMPLE_TIMEOUT_SECONDS,
        )

    # Assert
    assert error_info.value.reason == expected_reason
    assert calls == []


def test_work_start_count_is_never_empty_and_starts_at_zero(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Act: a service that saves new work does not name the count.
    work_id = add_example_work(example_work_database)

    # Assert
    row = _read_row(example_work_database, work_id)
    assert row is not None
    assert row.work_start_count == 0
    assert ExampleWork.__table__.c.work_start_count.nullable is False
