"""A fake task sender that a test can read and break (MEMORY D-178)."""

from collections.abc import Awaitable, Callable
from uuid import UUID

from kombu.exceptions import OperationalError

from app.core.background_task_sender import BackgroundTaskNotSentError


class RecordedTaskSender:
    """Remembers the sent tasks and sends nothing.

    Attributes:
        sent_tasks: The name and the work id of every task, in their order.
        sent_provider_tasks: The name and the ids of every task about an object of
            an outside service.
        is_unavailable: When `True`, every send fails like a send to a Redis
            that is down.
        before_send: Runs before a task is sent, for example to look at the
            database at this moment.
    """

    def __init__(self) -> None:
        self.sent_tasks: list[tuple[str, UUID | None]] = []
        self.sent_provider_tasks: list[tuple[str, tuple[str, ...]]] = []
        self.is_unavailable = False
        self.before_send: Callable[[], Awaitable[None]] | None = None

    async def send_task(self, task_name: str, work_id: UUID | None = None) -> None:
        """Remember one task.

        Args:
            task_name: The full name of the task.
            work_id: The id of the row with the work, or `None` for a job.

        Raises:
            OperationalError: `is_unavailable` is `True`.
        """
        if self.before_send is not None:
            await self.before_send()
        if self.is_unavailable:
            raise OperationalError("The fake queue is not available.")
        self.sent_tasks.append((task_name, work_id))

    async def send_task_with_provider_ids(
        self, task_name: str, provider_ids: tuple[str, ...]
    ) -> None:
        """Remember one task about an object of an outside service.

        Args:
            task_name: The full name of the task.
            provider_ids: The ids of the outside service.

        Raises:
            BackgroundTaskNotSentError: `is_unavailable` is `True`.
        """
        if self.is_unavailable:
            raise BackgroundTaskNotSentError("The fake queue is not available.")
        self.sent_provider_tasks.append((task_name, provider_ids))
