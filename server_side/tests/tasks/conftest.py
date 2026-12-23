"""Shared fixtures for the task tests in this folder.

Task tests are synchronous (`def`, not `async def`), like the tasks themselves
(ARCHITECTURE §9.2).
"""

from collections.abc import Iterator

import pytest
from celery import Celery
from pydantic import SecretStr

from app.worker.celery_app import celery_app
from tests.support.celery_tasks import run_tasks_eagerly


@pytest.fixture
def eager_celery_app(worker_runtime_on_test_database: SecretStr) -> Iterator[Celery]:
    """Give the Celery app in eager mode, with the runtime on the empty TestDB.

    `delay` runs a task at once in the test, on the same event loop thread as
    in a real worker process. An error of the task is raised in the test.

    Args:
        worker_runtime_on_test_database: Starts the runtime and stops it after
            the test.

    Yields:
        The app of the worker, with all its tasks.
    """
    with run_tasks_eagerly(celery_app):
        yield celery_app
