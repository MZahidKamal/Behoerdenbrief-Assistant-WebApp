"""Shared fixtures for the task tests in this folder.

Task tests are synchronous (`def`, not `async def`), like the tasks themselves
(ARCHITECTURE §9.2).
"""

import asyncio
from collections.abc import Iterator

import pytest
from celery import Celery
from pydantic import SecretStr

from app.worker.celery_app import celery_app
from tests.support.celery_tasks import run_tasks_eagerly
from tests.support.example_background_work import (
    create_example_work_table,
    drop_example_work_table,
)
from tests.support.worker_runtime import use_own_connection


@pytest.fixture
def example_work_database(
    worker_runtime_on_test_database: SecretStr,
) -> Iterator[SecretStr]:
    """Give the TestDB with the example table, and drop the table at the end.

    Args:
        worker_runtime_on_test_database: Starts the runtime of a worker.

    Yields:
        The TestDB URL.
    """
    test_database_url = worker_runtime_on_test_database
    asyncio.run(use_own_connection(test_database_url, create_example_work_table))
    try:
        yield test_database_url
    finally:
        asyncio.run(use_own_connection(test_database_url, drop_example_work_table))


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
