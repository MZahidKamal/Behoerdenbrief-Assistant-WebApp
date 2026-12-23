"""Task tests: a sample task with database work, and the eager mode itself."""

import asyncio

import allure
import pytest
from celery import Celery
from pydantic import SecretStr

from app.core.config import get_settings
from app.worker.celery_app import celery_app, create_celery_app
from tests.support.celery_tasks import (
    REFUSED_AUTHORITY_NAME,
    SAMPLE_TASK_NAME,
    register_sample_task,
    run_tasks_eagerly,
)
from tests.support.worker_runtime import read_authority_names

pytestmark = [allure.feature("server")]

# The rule these tests check: task tests in eager mode with the same runtime.
EAGER_TASK_STORY = "ARCHITECTURE §9.2"

EXAMPLE_AUTHORITY_NAME = "Invented Authority of the Sample Task"


def test_sample_task_saves_row_when_run_in_eager_mode(
    eager_celery_app: Celery, worker_runtime_on_test_database: SecretStr
) -> None:
    allure.dynamic.story(EAGER_TASK_STORY)

    # Act: `delay` is what a service calls to start a task.
    with register_sample_task(eager_celery_app) as save_example_authority:
        result = save_example_authority.delay(EXAMPLE_AUTHORITY_NAME)

    # Assert: the task has ended, and another connection sees its row.
    assert result.successful()
    saved_names = asyncio.run(read_authority_names(worker_runtime_on_test_database))
    assert saved_names == [EXAMPLE_AUTHORITY_NAME]


def test_sample_task_raises_error_and_saves_nothing_when_it_fails(
    eager_celery_app: Celery, worker_runtime_on_test_database: SecretStr
) -> None:
    allure.dynamic.story(EAGER_TASK_STORY)

    # Act and assert: the error of the task arrives in the test.
    with (
        register_sample_task(eager_celery_app) as save_example_authority,
        pytest.raises(ValueError, match="invented error"),
    ):
        save_example_authority.delay(REFUSED_AUTHORITY_NAME)

    # Assert
    saved_names = asyncio.run(read_authority_names(worker_runtime_on_test_database))
    assert saved_names == []


def test_sample_task_is_gone_after_use_when_test_fails() -> None:
    allure.dynamic.story(EAGER_TASK_STORY)

    # Act: a failing test leaves the `with` block with an error.
    with pytest.raises(AssertionError), register_sample_task(celery_app):
        assert SAMPLE_TASK_NAME in celery_app.tasks
        raise AssertionError("invented failure")

    # Assert: also an app that is created later does not know the task.
    later_celery_app = create_celery_app(get_settings())
    assert SAMPLE_TASK_NAME not in celery_app.tasks
    assert SAMPLE_TASK_NAME not in later_celery_app.tasks


def test_eager_mode_is_off_again_when_test_fails() -> None:
    allure.dynamic.story(EAGER_TASK_STORY)

    # Act: a failing test leaves the `with` block with an error.
    with pytest.raises(AssertionError), run_tasks_eagerly(celery_app):
        assert celery_app.conf.task_always_eager is True
        assert celery_app.conf.task_eager_propagates is True
        raise AssertionError("invented failure")

    # Assert
    assert celery_app.conf.task_always_eager is False
    assert celery_app.conf.task_eager_propagates is False
