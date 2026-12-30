"""The MCP server as a local process over stdio (ARCHITECTURE §7.12).

An AI client on the same computer starts it and talks to it over standard input
and standard output. It has no access token, so it is only for development and
tests. The command `run_mcp_server_local` refuses to start it in production.

Standard output belongs to the protocol. The caller must send all log lines to
standard error before it calls this module.
"""

import logging

from mcp.server.stdio import stdio_server

# A search saves its tokens, so this process must know all tables. The import is
# only for this effect.
from app import database_models  # noqa: F401
from app.core.config import Settings
from app.core.database import create_database_engine, create_session_factory
from app.mcp_server.server import build_mcp_server
from app.mcp_server.tool_calls import McpServerParts

logger = logging.getLogger(__name__)


async def serve_local_mcp_client(settings: Settings) -> None:
    """Serve one client until it closes standard input.

    Args:
        settings: The app settings.
    """
    database_engine = create_database_engine(settings.database_url)
    try:
        server = build_mcp_server(
            McpServerParts.from_settings(
                settings, create_session_factory(database_engine)
            ),
            # The tokens of a search are saved without an access token.
            read_access_token_id=lambda _context: None,
        )
        logger.info("The local MCP server has started")
        async with stdio_server() as (read_stream, write_stream):
            await server.run(
                read_stream, write_stream, server.create_initialization_options()
            )
        logger.info("The local MCP server has ended")
    finally:
        # Close the pooled connections before `asyncio.run` ends its loop.
        await database_engine.dispose()
