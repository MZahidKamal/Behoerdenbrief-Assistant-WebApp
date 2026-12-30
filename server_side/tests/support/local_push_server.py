"""A real HTTP server on this computer that plays a push service.

It can also behave badly: stay silent, answer very slowly or never stop. Only
tests reach it, through an injected check of the address.
"""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

# Writes the answer to one request.
PushAnswer = Callable[[asyncio.StreamWriter], Awaitable[None]]


@dataclass(frozen=True)
class ReceivedPushRequest:
    """One request, as the server has read it."""

    first_line: str
    headers: dict[str, str]
    body: bytes = field(repr=False)


@dataclass
class LocalPushServer:
    """The running server.

    Attributes:
        origin: For example `http://127.0.0.1:50123`.
        endpoint_url: The address of an invented subscription on this server.
        requests: Every complete request, in order.
    """

    origin: str
    endpoint_url: str
    requests: list[ReceivedPushRequest]


def answer_with(status: int, *header_lines: str) -> PushAnswer:
    """Build an answer with a status and an invented body.

    Args:
        status: The HTTP status.
        header_lines: More headers, for example `Retry-After: 5`.

    Returns:
        The answer for `run_local_push_server`.
    """

    async def write_answer(writer: asyncio.StreamWriter) -> None:
        head = "\r\n".join([f"HTTP/1.1 {status} Invented", *header_lines])
        # A real 204 has no body, so no answer promises one by its length.
        writer.write(f"{head}\r\nConnection: close\r\n\r\n".encode("latin-1"))
        if status != 204:
            writer.write(b"answer-of-the-push-service")
        await writer.drain()

    return write_answer


@asynccontextmanager
async def run_local_push_server(answer: PushAnswer) -> AsyncIterator[LocalPushServer]:
    """Run the server until the end of the block.

    Args:
        answer: Writes the answer to every request. The connection is closed
            afterwards.

    Yields:
        The server.
    """
    requests: list[ReceivedPushRequest] = []
    connection_tasks: set[asyncio.Task[None]] = set()

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1")
            first_line, *header_lines = head.strip().split("\r\n")
            headers = {
                name.lower(): value
                for name, _, value in (line.partition(": ") for line in header_lines)
            }
            body = await reader.readexactly(int(headers.get("content-length", "0")))
            requests.append(ReceivedPushRequest(first_line, headers, body))
            await answer(writer)
        except OSError, asyncio.IncompleteReadError:
            # The client has closed the connection.
            pass
        finally:
            writer.close()

    def start(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.create_task(serve(reader, writer))
        connection_tasks.add(task)
        task.add_done_callback(connection_tasks.discard)

    server = await asyncio.start_server(start, "127.0.0.1", 0)
    origin = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
    try:
        yield LocalPushServer(origin, f"{origin}/send/invented-device", requests)
    finally:
        for task in connection_tasks:
            task.cancel()
        await asyncio.gather(*connection_tasks, return_exceptions=True)
        server.close()
        await server.wait_closed()
