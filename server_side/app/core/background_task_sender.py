"""The interface to send background work from the API to the worker.

Services get it as a parameter and never import Celery (RULES §4.1). So a test
can put a fake into the app, and no test needs a running Redis.
"""

from typing import Protocol, runtime_checkable
from uuid import UUID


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
