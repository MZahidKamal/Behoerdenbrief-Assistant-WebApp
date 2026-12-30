"""A real Uvicorn server for tests that need more than an app in memory."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

import uvicorn
from fastapi import FastAPI


@asynccontextmanager
async def run_real_server(
    application: FastAPI, *, lifespan: Literal["on", "off"] = "off"
) -> AsyncIterator[str]:
    """Run the app in a real Uvicorn on a free port of this computer.

    Only Uvicorn writes the access line and the traceback of an unexpected
    error, and only a real connection can be cut.

    Args:
        application: The app with its fakes.
        lifespan: Whether the start-up code of the app runs. The MCP server
            needs it.

    Yields:
        The address of the server, without a slash at the end.
    """
    server = uvicorn.Server(
        uvicorn.Config(
            application,
            host="127.0.0.1",
            port=0,
            log_config=None,
            log_level="debug",
            lifespan=lifespan,
        )
    )
    server_task = asyncio.create_task(server.serve())
    try:
        async with asyncio.timeout(10):
            while not server.started:
                await asyncio.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await server_task
