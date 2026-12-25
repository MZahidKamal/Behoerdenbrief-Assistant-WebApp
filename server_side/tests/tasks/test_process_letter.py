"""Task tests: the placeholder of `process_letter` (ARCHITECTURE §7.1)."""

import logging

import allure
import pytest

from app.features.letters.tasks import process_letter
from app.worker.background_tasks import get_background_tasks
from app.worker.celery_app import celery_app

pytestmark = [allure.feature("letters")]

TASK_NAME = "app.features.letters.tasks.process_letter"
LETTER_ID = "11111111-2222-4333-8444-555555555555"


def test_process_letter_logs_one_line_with_the_letter_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        process_letter(LETTER_ID)

    # Assert
    [record] = caplog.records
    assert record.levelno == logging.INFO
    assert record.getMessage() == "A letter waits for its processing"
    known_fields = {*vars(logging.makeLogRecord({})), "message", "request_id"}
    fields = {
        name: value for name, value in vars(record).items() if name not in known_fields
    }
    assert fields == {"letter_id": LETTER_ID}


def test_job_for_stuck_work_does_not_know_waiting_letters() -> None:
    allure.dynamic.story("ARCHITECTURE §7.1")

    # Act
    known_names = [task.name for task, _ in get_background_tasks(celery_app)]

    # Assert: the worker knows the task, but the job would end the letters.
    assert process_letter.name == TASK_NAME
    assert TASK_NAME in celery_app.tasks
    assert TASK_NAME not in known_names
