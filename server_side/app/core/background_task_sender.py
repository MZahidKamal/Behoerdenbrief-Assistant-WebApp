"""The interface to send background work from the API to the worker.

Services get it as a parameter and never import Celery (RULES §4.1). So a test
can put a fake into the app, and no test needs a running Redis.
"""

from typing import Protocol, runtime_checkable
from uuid import UUID


class BackgroundTaskNotSentError(Exception):
    """A task is not in the queue, because the queue cannot be reached."""


@runtime_checkable
class BackgroundTaskSender(Protocol):
    """Sends the task for one row of the database, or a job without a row."""

    async def send_task(self, task_name: str, work_id: UUID | None = None) -> None:
        """Put one task into the queue.

        Call it only after the commit of the row, for example with
        `run_after_commit`. The task gets only the id (RULES §4.4).

        Args:
            task_name: The full name of the task.
            work_id: The id of the row with the work. `None` for a job that
                finds its work itself; it then gets no argument.
        """
        ...

    async def send_task_with_provider_ids(
        self, task_name: str, provider_ids: tuple[str, ...]
    ) -> None:
        """Put one task about an object of an outside service into the queue.

        There is no row for this work yet. So the caller must know whether the task
        is in the queue.

        Args:
            task_name: The full name of the task.
            provider_ids: The ids of the outside service, already checked. Never a
                content, because Redis would keep it.

        Raises:
            BackgroundTaskNotSentError: The queue cannot be reached.
        """
        ...
