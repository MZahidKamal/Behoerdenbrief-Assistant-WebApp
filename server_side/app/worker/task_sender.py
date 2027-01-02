"""Send background tasks from the API with Celery (ARCHITECTURE §4)."""

import asyncio
from typing import Final
from uuid import UUID

from celery import Celery
from kombu.exceptions import OperationalError

from app.core.background_task_sender import BackgroundTaskNotSentError

# How long one network step to Redis may take. Without a limit, a send to a
# Redis that never answers would never end.
SOCKET_TIMEOUT_SECONDS: Final = 3.0

# The default is 2 seconds. The user waits for the answer in this time.
PAUSE_BEFORE_SECOND_TRY_SECONDS: Final = 0.2


class CeleryTaskSender:
    """Puts tasks into the queue in Redis; see `BackgroundTaskSender`.

    Args:
        celery_app: The Celery app with the address of the queue.
        socket_timeout_seconds: How long one network step may take.
    """

    def __init__(
        self,
        celery_app: Celery,
        *,
        socket_timeout_seconds: float = SOCKET_TIMEOUT_SECONDS,
    ) -> None:
        self._celery_app = celery_app
        self._socket_timeout_seconds = socket_timeout_seconds

    async def send_task(self, task_name: str, work_id: UUID | None = None) -> None:
        """Put one task into the queue.

        Args:
            task_name: The full name of the task.
            work_id: The id of the row with the work, or `None` for a job that
                finds its work itself.

        Raises:
            kombu.exceptions.OperationalError: Redis cannot be reached or does
                not answer. The caller has already saved its row, so the
                after-commit hook logs the error (MEMORY D-057).
        """
        # Celery blocks while it sends, so it runs in a thread (RULES §4.3).
        task_arguments = [] if work_id is None else [str(work_id)]
        await asyncio.to_thread(self._send, task_name, task_arguments)

    async def send_task_with_provider_ids(
        self, task_name: str, provider_ids: tuple[str, ...]
    ) -> None:
        """Put one task about an object of an outside service into the queue.

        Args:
            task_name: The full name of the task.
            provider_ids: The checked ids of the outside service.

        Raises:
            BackgroundTaskNotSentError: Redis cannot be reached or does not answer.
        """
        try:
            await asyncio.to_thread(self._send, task_name, list(provider_ids))
        except OperationalError as error:
            raise BackgroundTaskNotSentError(
                "The task could not be put into the queue."
            ) from error

    def _send(self, task_name: str, task_arguments: list[str]) -> None:
        # The limits are only for this connection. In the settings of the app
        # they would also end the long, quiet waiting of the worker.
        with self._celery_app.connection_for_write() as connection:
            connection.transport_options = {
                **(connection.transport_options or {}),
                "socket_timeout": self._socket_timeout_seconds,
                "socket_connect_timeout": self._socket_timeout_seconds,
                "max_retries": 1,
                "interval_start": PAUSE_BEFORE_SECOND_TRY_SECONDS,
            }
            self._celery_app.send_task(
                task_name,
                args=task_arguments,
                connection=connection,
                retry=False,
                ignore_result=True,
            )
