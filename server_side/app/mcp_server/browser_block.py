"""Refuse every request of a browser to the MCP server (SECURITY §10a.2).

A browser sends the header `Origin`, a normal MCP client does not. A web page
of a stranger could otherwise use the MCP server through the browser of its
visitor. No origin is allowed, also not the one of our own frontend.

The middleware is outside `CORSMiddleware`. That one would answer a preflight
by itself, and would add the CORS permission to the answers for our frontend.
"""

from typing import Final

from pydantic import HttpUrl
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.exceptions import create_middleware_error_response
from app.mcp_server.exceptions import BrowserOriginNotAllowedError

MCP_PATH: Final = "/mcp"

# The router knows both, so the check must know both.
_MCP_PATHS: Final = frozenset({MCP_PATH, f"{MCP_PATH}/"})


class McpBrowserBlockMiddleware:
    """Answer `403` to a request to `/mcp` that has an `Origin` header.

    Args:
        app: The next part of the app that handles the request.
        frontend_base_url: The address of the web app, for the `type` link of
            the answer.
    """

    def __init__(self, app: ASGIApp, frontend_base_url: HttpUrl) -> None:
        self.app = app
        self.frontend_base_url = frontend_base_url

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Refuse the request of a browser, or give it to the app.

        Args:
            scope: Information about the connection, for example its path.
            receive: Reads the next part of the body from the client.
            send: Sends the next message to the client.
        """
        if (
            scope["type"] != "http"
            or scope["path"] not in _MCP_PATHS
            # The header counts, never its value: an empty one is refused too.
            or "origin" not in Headers(scope=scope)
        ):
            await self.app(scope, receive, send)
            return

        response = create_middleware_error_response(
            BrowserOriginNotAllowedError(),
            request_path=scope["path"],
            frontend_base_url=self.frontend_base_url,
        )
        await response(scope, receive, send)
