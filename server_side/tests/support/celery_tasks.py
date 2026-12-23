"""Run Celery tasks inside a test, and a sample task with database work."""

from collections.abc import Iterator
from contextlib import contextmanager

from celery import Celery, Task
from sqlalchemy.ext.asyncio import AsyncSession

from app.worker.task_base import run_async
from tests.factories.authorities import build_authority

SAMPLE_TASK_NAME = "tests.save_example_authority"

# With this name, the sample task fails after it has sent its row.
REFUSED_AUTHORITY_NAME = "Refused Authority"

SAMPLE_TASK_TIMEOUT_SECONDS = 30.0


@contextmanager
def run_tasks_eagerly(celery_app: Celery) -> Iterator[None]:
    """Run each task at once in the calling thread, without worker and Redis.

    An error of a task is raised in the test. The earlier settings come back
    at the end, also after an error.

    Args:
        celery_app: The app whose tasks run in the test.

    Yields:
        Nothing. Inside the `with` block, `delay` runs the task itself.
    """
    earlier_always_eager = celery_app.conf.task_always_eager
    earlier_eager_propagates = celery_app.conf.task_eager_propagates
    celery_app.conf.update(task_always_eager=True, task_eager_propagates=True)
    try:
        yield
    finally:
        celery_app.conf.update(
            task_always_eager=earlier_always_eager,
            task_eager_propagates=earlier_eager_propagates,
        )


@contextmanager
def register_sample_task(celery_app: Celery) -> Iterator[Task[[str], str]]:
    """Add a task that saves one authority, and remove it at the end.

    Args:
        celery_app: The app that gets the task.

    Yields:
        The task. It is built like a real one: a thin wrapper that gives its
        service function to `run_async`.
    """

    async def save_authority(session: AsyncSession, display_name: str) -> str:
        authority = build_authority(display_name=display_name)
        session.add(authority)
        await session.flush()
        if display_name == REFUSED_AUTHORITY_NAME:
            raise ValueError("invented error")
        return str(authority.id)

    # `shared=False`: otherwise Celery adds the task to every app that is
    # created later too (`celery/app/base.py` in Celery 5.7.0).
    @celery_app.task(name=SAMPLE_TASK_NAME, shared=False)
    def save_example_authority(display_name: str) -> str:
        return run_async(
            lambda session: save_authority(session, display_name),
            timeout_seconds=SAMPLE_TASK_TIMEOUT_SECONDS,
        )

    try:
        yield save_example_authority
    finally:
        celery_app.tasks.unregister(SAMPLE_TASK_NAME)
