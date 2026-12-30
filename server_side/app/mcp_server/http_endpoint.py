"""The MCP server over HTTP at `/mcp` (ARCHITECTURE §7.12, API_DESIGN §6).

The checks run in this order, and each one can end the request:

1. The header `Origin` (`browser_block.py`, a middleware).
2. The access token, then its limits per minute and per day (`access.py`).
3. The size of the body.
4. A place for parallel calls (`call_places.py`).

Only then the SDK sees the request. It has no session and gives plain JSON, so
no request stays open for a stream.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Final
from uuid import UUID

from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.types import Message, Receive, Scope, Send

from app.mcp_server.access import check_access_token_limits, check_request_access
from app.mcp_server.call_places import McpCallPlaces
from app.mcp_server.call_work import CallWork
from app.mcp_server.exceptions import (
    McpRequestIncompleteError,
    McpRequestTooLargeError,
    McpRequestTooSlowError,
)
from app.mcp_server.server import McpRequestContext, build_mcp_server
from app.mcp_server.tool_calls import McpServerParts

# A constant and no setting: the longest search query is much shorter.
MAXIMUM_MCP_BODY_BYTES: Final = 64 * 1024

# How long the client may need to send its body.
MCP_BODY_WAIT_SECONDS: Final = 10.0

# How long one request may take in total, with every wait.
MCP_CALL_TIME_LIMIT_SECONDS: Final = 60.0

# How long the SDK may need for its answer after the work was stopped.
_SDK_ANSWER_SECONDS: Final = 5.0

_CALL_STATE_NAME: Final = "mcp_http_call"


@dataclass(frozen=True, kw_only=True)
class McpHttpCall:
    """What the tools must know about one checked HTTP request.

    Attributes:
        access_token_id: The access token that pays.
        work: Runs the work, so the endpoint can stop it.
    """

    access_token_id: UUID
    work: CallWork = field(default_factory=CallWork)


class McpHttpEndpoint:
    """The ASGI app behind the route `/mcp`. The app has one object.

    Attributes:
        call_places: The places for parallel calls.
        body_wait_seconds: How long the client may need for its body. Only
            tests use another value.
        time_limit_seconds: How long one request may take. Only tests use
            another value.
    """

    def __init__(self) -> None:
        self.call_places = McpCallPlaces()
        self.body_wait_seconds = MCP_BODY_WAIT_SECONDS
        self.time_limit_seconds = MCP_CALL_TIME_LIMIT_SECONDS
        self._session_manager: StreamableHTTPSessionManager | None = None

    @asynccontextmanager
    async def run(self, parts: McpServerParts) -> AsyncIterator[None]:
        """Run the MCP server while the app runs.

        A manager of the SDK can run only once, so each start builds a new one.

        Args:
            parts: With what the tools work.

        Yields:
            Nothing. The endpoint answers until the block ends.
        """
        session_manager = StreamableHTTPSessionManager(
            app=build_mcp_server(
                parts,
                read_access_token_id=_read_access_token_id,
                get_call_work=_get_call_work,
            ),
            json_response=True,
            stateless=True,
            max_request_body_size=MAXIMUM_MCP_BODY_BYTES,
            # We refuse every `Origin` and demand a token, so DNS rebinding
            # reaches nothing (SECURITY §10a.2). The `Origin` check of the SDK
            # stays on as a second barrier, with an empty list.
            security_settings=TransportSecuritySettings(validate_host=False),
        )
        async with session_manager.run():
            self._session_manager = session_manager
            try:
                yield
            finally:
                self._session_manager = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Check one request, let the SDK answer it, and send the answer.

        Args:
            scope: Information about the request.
            receive: Reads the next part of the body from the client.
            send: Sends the next message to the client.

        Raises:
            AppException: The request is refused. The handlers of the app build
                the answer.
        """
        loop = asyncio.get_running_loop()
        ends_at = loop.time() + self.time_limit_seconds
        request = Request(scope)

        access_token_id = await check_request_access(request)
        await check_access_token_limits(request, access_token_id)
        body = await self._read_body(request, receive)
        async with self.call_places.hold_place(access_token_id):
            call = McpHttpCall(access_token_id=access_token_id)
            setattr(request.state, _CALL_STATE_NAME, call)
            answer = await self._let_sdk_answer(
                scope, receive, body=body, call=call, ends_at=ends_at
            )

        # The place is free again, so a slow reader does not hold it.
        for message in answer:
            await send(message)

    async def _read_body(self, request: Request, receive: Receive) -> bytes:
        # An honest client is refused before it sends anything.
        content_length = request.headers.get("content-length", "")
        if (
            content_length.isdecimal()
            and int(content_length[:20]) > MAXIMUM_MCP_BODY_BYTES
        ):
            raise McpRequestTooLargeError

        body = bytearray()
        try:
            async with asyncio.timeout(self.body_wait_seconds):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        raise McpRequestIncompleteError
                    body += message.get("body", b"")
                    if len(body) > MAXIMUM_MCP_BODY_BYTES:
                        raise McpRequestTooLargeError
                    if not message.get("more_body", False):
                        return bytes(body)
        except TimeoutError:
            raise McpRequestTooSlowError from None

    async def _let_sdk_answer(
        self,
        scope: Scope,
        receive: Receive,
        *,
        body: bytes,
        call: McpHttpCall,
        ends_at: float,
    ) -> list[Message]:
        # Gives nothing when the client is gone.
        if self._session_manager is None:
            raise RuntimeError("The MCP server is not running. Start the lifespan.")

        client_is_gone = asyncio.Event()
        unread_messages: list[Message] = [
            {"type": "http.request", "body": body, "more_body": False}
        ]
        answer: list[Message] = []

        async def receive_read_body() -> Message:
            if unread_messages:
                return unread_messages.pop()
            await client_is_gone.wait()
            return {"type": "http.disconnect"}

        async def keep_answer(message: Message) -> None:
            answer.append(message)

        async def wait_until_client_is_gone() -> None:
            while (await receive())["type"] != "http.disconnect":
                pass
            client_is_gone.set()

        sdk_task = asyncio.create_task(
            self._session_manager.handle_request(scope, receive_read_body, keep_answer)
        )
        client_task = asyncio.create_task(wait_until_client_is_gone())
        try:
            await asyncio.wait(
                {sdk_task, client_task},
                timeout=max(0.0, ends_at - asyncio.get_running_loop().time()),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if not sdk_task.done():
                # The time is over or the client is gone. Only the work of the
                # tool is stopped, so the SDK can still answer in order.
                await call.work.stop()
                await asyncio.wait({sdk_task}, timeout=_SDK_ANSWER_SECONDS)
        finally:
            # Also when this request itself is cancelled: the place is given
            # back only after the work has ended.
            await call.work.stop()
            sdk_task.cancel()
            client_task.cancel()
            await asyncio.gather(sdk_task, client_task, return_exceptions=True)

        if client_is_gone.is_set():
            return []
        if sdk_task.cancelled() or sdk_task.exception() is not None or not answer:
            # Without the error of the SDK, which can repeat the message.
            raise RuntimeError("The MCP SDK gave no answer.")
        return answer


class McpTrailingSlashEndpoint:
    """Answer `404` for `/mcp/`, which the router would redirect to `/mcp`.

    It is an object and no function, because the router gives a function only
    the method `GET`.
    """

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Refuse the request.

        Args:
            scope: Information about the request.
            receive: Reads the next part of the body. It is not used.
            send: Sends the next message. The handlers of the app use it.

        Raises:
            HTTPException: Always.
        """
        raise HTTPException(status_code=404)


def _get_http_call(context: McpRequestContext) -> McpHttpCall:
    # Never `None`: that would count the request as the local command.
    call = getattr(getattr(context.request, "state", None), _CALL_STATE_NAME, None)
    if not isinstance(call, McpHttpCall):
        raise RuntimeError("An MCP request over HTTP has no checked access token.")
    return call


def _read_access_token_id(context: McpRequestContext) -> UUID:
    return _get_http_call(context).access_token_id


def _get_call_work(context: McpRequestContext) -> CallWork:
    return _get_http_call(context).work
