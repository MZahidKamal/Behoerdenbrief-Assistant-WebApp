"""The real app in a real Uvicorn process, for the test of start and stop.

Start it with `python -X dev -m tests.support.mcp_http_process`. It writes its
port to standard output. A line on standard input stops it, exactly as the
signal of Docker does: both set `should_exit`.

Only two things differ from production: the counters are in memory, and there
is one more tool, which works for a moment and tells when it starts.
"""

import asyncio
import sys

import pytest
import uvicorn

from app.core.date_and_time import SystemClock
from app.core.rate_limit import RateLimiter
from app.integrations.llm.tools import ToolOutput, ToolResources, ToolScope
from app.main import create_app
from app.tool_registry import tool_registry
from tests.support.dummy_tools import DummyToolOutput, LookUpTopicToolInput
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.mcp_server import create_public_tool, use_only_these_tools

SLOW_TOOL_SECONDS = 1.0

# The log lines of the app are on standard output too.
TOLD_LINE_MARK = "told-by-the-test-process:"


def _tell(text: str) -> None:
    sys.stdout.write(f"{TOLD_LINE_MARK}{text}\n")
    sys.stdout.flush()


async def _work_for_a_moment(
    _tool_input: LookUpTopicToolInput, _scope: ToolScope, _resources: ToolResources
) -> ToolOutput:
    _tell("working")
    await asyncio.sleep(SLOW_TOOL_SECONDS)
    return DummyToolOutput(text="done")


async def _run() -> None:
    # The process ends after this, so nothing must be restored.
    use_only_these_tools(
        pytest.MonkeyPatch(),
        *tool_registry.get_public_tools(),
        create_public_tool(_work_for_a_moment),
    )
    application = create_app()
    application.state.rate_limiter = RateLimiter(
        InMemoryRateLimitCounterStore(), SystemClock()
    )
    server = uvicorn.Server(
        uvicorn.Config(application, host="127.0.0.1", port=0, log_config=None)
    )
    server_task = asyncio.create_task(server.serve())
    while not server.started and not server_task.done():
        await asyncio.sleep(0.01)
    if server.started:
        _tell(str(server.servers[0].sockets[0].getsockname()[1]))
        await asyncio.to_thread(sys.stdin.readline)
        server.should_exit = True
    await server_task


if __name__ == "__main__":
    asyncio.run(_run())
