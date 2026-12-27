"""An event loop whose clock jumps, so no test waits in real time (T-153).

`asyncio.sleep`, `asyncio.timeout` and `loop.time()` all read the clock of the
loop. This loop moves its clock forward at once when it has nothing else to do.
So a time limit of three minutes ends in a moment, and always in the same way.

Work in a helper thread takes no time here. A test that needs slow work there
calls `advance`.
"""

import asyncio
import selectors
from collections.abc import Coroutine


class _JumpingSelector(selectors.SelectSelector):
    # The loop asks its selector to wait until the next timer is due.
    def __init__(self) -> None:
        super().__init__()
        self.now = 0.0
        self.can_jump = True

    def select(
        self, timeout: float | None = None
    ) -> list[tuple[selectors.SelectorKey, int]]:
        if timeout and self.can_jump:
            self.now += timeout
            timeout = 0
        return super().select(timeout)


class VirtualTimeEventLoop(asyncio.SelectorEventLoop):
    """The loop. Its clock starts at 0 seconds."""

    def __init__(self) -> None:
        self._jumping_selector = _JumpingSelector()
        super().__init__(self._jumping_selector)

    def time(self) -> float:
        """Give the time of the loop.

        Returns:
            The seconds since the start of the loop.
        """
        return self._jumping_selector.now

    def advance(self, seconds: float) -> None:
        """Move the clock forward, as slow work would do.

        Args:
            seconds: How long the work takes.
        """
        self._jumping_selector.now += seconds

    def stop_jumping(self) -> None:
        """Wait in real time from now on, for the end of the helper threads."""
        self._jumping_selector.can_jump = False


def run_in_virtual_time[ResultType](
    work: Coroutine[object, object, ResultType],
) -> ResultType:
    """Run a coroutine in a new loop with a clock that jumps.

    Args:
        work: The coroutine.

    Returns:
        Its result.
    """

    async def run_work() -> ResultType:
        try:
            return await work
        finally:
            get_virtual_time_loop().stop_jumping()

    with asyncio.Runner(loop_factory=VirtualTimeEventLoop) as runner:
        return runner.run(run_work())


def get_virtual_time_loop() -> VirtualTimeEventLoop:
    """Give the running loop, to read or to move its clock.

    Returns:
        The loop of `run_in_virtual_time`.
    """
    loop = asyncio.get_running_loop()
    assert isinstance(loop, VirtualTimeEventLoop)
    return loop
