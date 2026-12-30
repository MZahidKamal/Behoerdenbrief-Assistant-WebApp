"""The work of one MCP call, which can be stopped in order.

The SDK cancels every `await` of a cancelled call again and again. Then a
search could not save the tokens that it has already paid, and a session could
stay open for a moment. So the work runs in a task of its own, which is
cancelled only once and then has some time to end.
"""

import asyncio
from collections.abc import Coroutine
from typing import Any, Final

import anyio

# How long a stopped call may still work: a search saves the tokens that it
# has paid, and that waits up to 5 seconds for a lock.
CANCELLED_WORK_SECONDS: Final = 10


class CallWorkStoppedError(Exception):
    """Somebody has stopped the work with `CallWork.stop`, so it has no result."""


class CallWork:
    """The work of one MCP call."""

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task[Any]] = set()
        self._is_stopped = False

    async def run[ResultType](
        self, work: Coroutine[Any, Any, ResultType]
    ) -> ResultType:
        """Do the work and wait for its result.

        Args:
            work: The work of the call.

        Returns:
            The result of the work.

        Raises:
            CallWorkStoppedError: `stop` was called before the work has ended.
        """
        if self._is_stopped:
            # It never starts, so it cannot cost anything.
            work.close()
            raise CallWorkStoppedError

        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        try:
            await asyncio.wait({task})
        except asyncio.CancelledError:
            await self.stop()
            raise
        if task.cancelled():
            raise CallWorkStoppedError
        return task.result()

    async def stop(self) -> None:
        """Cancel the work once, and wait until it has ended.

        A second call only waits. After the end of the work it does nothing.
        """
        if not self._is_stopped:
            self._is_stopped = True
            for task in self._tasks:
                task.cancel()
        with anyio.move_on_after(CANCELLED_WORK_SECONDS, shield=True):
            if self._tasks:
                await asyncio.wait(tuple(self._tasks))
