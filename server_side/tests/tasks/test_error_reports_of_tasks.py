"""Task tests: which failed task becomes an error report, and what it holds."""

import logging
from collections.abc import Callable
from uuid import UUID

import allure
import pytest
from celery import Celery, Task
from celery.exceptions import Ignore, Reject
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import TemporaryError
from app.core.security import ForbiddenError
from app.worker.celery_app import celery_app
from tests.support.error_reports import run_error_reports
from tests.support.example_background_work import (
    EXAMPLE_TASK_NAME,
    add_example_work,
    register_example_task,
)

pytestmark = [allure.feature("server")]

ERROR_REPORT_STORY = "SECURITY §15"

own_logger = logging.getLogger("app.error_report_test")


def test_report_of_task_holds_no_private_value(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange: the work runs in the event loop thread, writes a line of its own
    # and then fails with a real error of the database.
    work_id = add_example_work(example_work_database)

    async def fail(session: AsyncSession, work_id: UUID) -> None:
        local_value = "marker-local"
        own_logger.error("A page could not be read %s", local_value)
        try:
            await session.execute(
                text("SELECT CAST(:value AS integer)"), {"value": "marker-sql"}
            )
        except Exception as error:
            raise RuntimeError(f"marker-error {work_id}") from error

    # Act
    with (
        run_error_reports("worker") as transport,
        register_example_task(celery_app, fail) as task,
    ):
        result = task.apply(args=(str(work_id),), throw=False)

    # Assert: the line and the failure, each with the task and its id.
    line_event, failure_event = transport.read_events()
    for event in (line_event, failure_event):
        assert event["transaction"] == EXAMPLE_TASK_NAME
        assert event["tags"] == {
            "part": "worker",
            "task_name": EXAMPLE_TASK_NAME,
            "task_id": result.id,
        }
    assert failure_event["exception"]["values"][-1]["type"] == "RuntimeError"
    assert len(failure_event["exception"]["values"]) > 1
    for sent_bytes in transport.sent_bytes:
        assert b"marker" not in sent_bytes
        assert str(work_id).encode() not in sent_bytes


@pytest.mark.parametrize(
    ("failure_count", "report_count"),
    [pytest.param(3, 0, id="retry-works"), pytest.param(4, 1, id="all-tries-fail")],
)
def test_report_is_sent_only_after_last_try(
    example_work_database: SecretStr, failure_count: int, report_count: int
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange: the task has its first try and three retries.
    work_id = add_example_work(example_work_database)
    calls: list[UUID] = []

    async def fail_often(session: AsyncSession, work_id: UUID) -> None:
        calls.append(work_id)
        if len(calls) <= failure_count:
            raise TemporaryError("marker")

    # Act
    with (
        run_error_reports("worker") as transport,
        register_example_task(celery_app, fail_often) as task,
    ):
        task.apply(args=(str(work_id),), throw=False)

    # Assert
    assert len(calls) == 4
    assert len(transport.sent_bytes) == report_count


def test_no_report_is_sent_when_background_task_has_business_error(
    example_work_database: SecretStr,
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    work_id = add_example_work(example_work_database)

    async def refuse(session: AsyncSession, work_id: UUID) -> None:
        raise ForbiddenError

    # Act
    with (
        run_error_reports("worker") as transport,
        register_example_task(celery_app, refuse) as task,
    ):
        task.apply(args=(str(work_id),), throw=False)

    # Assert
    assert transport.sent_bytes == []


def _raise_unexpected_error(task: Task[[str], None]) -> None:
    raise LookupError("marker-error")


def _retry_until_the_end(task: Task[[str], None]) -> None:
    raise task.retry(exc=LookupError("marker-error"), countdown=0, max_retries=2)


def _ignore(task: Task[[str], None]) -> None:
    raise Ignore


def _reject(task: Task[[str], None]) -> None:
    raise Reject("marker-reason")


def _end_normally(task: Task[[str], None]) -> None:
    return


@pytest.mark.parametrize(
    ("end_of_task", "report_count"),
    [
        pytest.param(_raise_unexpected_error, 1, id="unexpected-error"),
        pytest.param(_retry_until_the_end, 1, id="retries-used-up"),
        pytest.param(_ignore, 0, id="ignored"),
        pytest.param(_reject, 0, id="rejected"),
        pytest.param(_end_normally, 0, id="success"),
    ],
)
def test_periodic_task_is_reported_only_when_it_failed(
    end_of_task: Callable[[Task[[str], None]], None], report_count: int
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange: a plain task, like the periodic jobs, in a Celery app of its own.
    own_celery_app = Celery("invented", set_as_current=False)

    @own_celery_app.task(name="app.invented_job", bind=True)
    def run_job(task: Task[[str], None], argument: str) -> None:
        end_of_task(task)

    # Act
    with run_error_reports("worker") as transport:
        run_job.apply(args=("marker-argument",), throw=False)
        own_logger.error("A line after the task")

    # Assert: the line after the task does not name the task any more.
    *task_events, line_event = transport.read_events()
    assert len(task_events) == report_count
    assert line_event["tags"] == {"part": "worker"}
    for event in task_events:
        assert event["transaction"] == "app.invented_job"
        assert event["exception"]["values"][-1]["type"] == "LookupError"
    for sent_bytes in transport.sent_bytes:
        assert b"marker" not in sent_bytes
