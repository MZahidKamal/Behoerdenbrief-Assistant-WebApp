"""A small clamd server for tests, on a free port of this computer.

It reads commands and chunks like the real clamd and gives the replies that a
test chose. It also records what it got, so a test can check the exact bytes.
"""

import asyncio
from types import TracebackType
from typing import Self

SERVER_HOST = "127.0.0.1"

# One day old for the clock of the tests, 2026-12-23 12:00 UTC.
FRESH_VERSION_REPLY = b"ClamAV 1.5.5/28219/Tue Dec 22 12:00:00 2026\0"
CLEAN_REPLY = b"stream: OK\0"


class FakeClamdServer:
    """A clamd server with chosen replies. Use it with `async with`.

    Attributes:
        version_reply: The bytes that answer VERSION.
        scan_reply: The bytes that answer INSTREAM.
        is_silent: When `True`, the server accepts connections but never
            answers, like clamd while it loads signatures.
        closes_during_file: When `True`, the server closes the connection
            after the first chunk of a file.
        commands: Every command that came in, in order.
        chunks: The data of every chunk of the last file, without the length.
        ended_file: `True` when the last file ended with a chunk of length 0.
    """

    def __init__(self) -> None:
        self.version_reply = FRESH_VERSION_REPLY
        self.scan_reply = CLEAN_REPLY
        self.is_silent = False
        self.closes_during_file = False
        self.commands: list[bytes] = []
        self.chunks: list[bytes] = []
        self.ended_file = False
        self._server: asyncio.Server | None = None

    @property
    def port(self) -> int:
        """The free port that the server got from the system."""
        assert self._server is not None
        port: int = self._server.sockets[0].getsockname()[1]
        return port

    async def __aenter__(self) -> Self:
        self._server = await asyncio.start_server(
            self._handle_connection, SERVER_HOST, 0
        )
        return self

    async def __aexit__(
        self,
        error_type: type[BaseException] | None,
        error: BaseException | None,
        error_traceback: TracebackType | None,
    ) -> None:
        assert self._server is not None
        self._server.close()
        self._server.close_clients()
        await self._server.wait_closed()

    async def _handle_connection(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            command = await reader.readuntil(b"\0")
            self.commands.append(command)
            if self.is_silent:
                # Wait until the client gives up.
                await reader.read()
                return
            if command == b"zVERSION\0":
                writer.write(self.version_reply)
            elif command == b"zINSTREAM\0":
                await self._read_file(reader)
                if self.closes_during_file:
                    return
                writer.write(self.scan_reply)
            else:
                writer.write(b"UNKNOWN COMMAND\0")
            await writer.drain()
        except OSError, asyncio.IncompleteReadError:
            # The client went away. The test checks what the client did.
            return
        finally:
            writer.close()

    async def _read_file(self, reader: asyncio.StreamReader) -> None:
        self.chunks = []
        self.ended_file = False
        while length := int.from_bytes(await reader.readexactly(4)):
            self.chunks.append(await reader.readexactly(length))
            if self.closes_during_file:
                return
        self.ended_file = True
