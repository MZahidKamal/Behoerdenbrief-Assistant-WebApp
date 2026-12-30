"""MCP tests: the command `run_mcp_server_local` (ARCHITECTURE §7.12, §12.2).

Two tests start the real command as a process and read every byte of it. The
process uses the TestDB or no database at all, and always the fake model.
"""

import asyncio
import json
import logging
import os
import sys
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import allure
import anyio
import pytest
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import app.core.config
import app.mcp_server.local_command
from app.command_line import main
from app.core.config import InvalidSettingsError, load_settings
from app.features.transactions.constants import TokenUsageOperationType
from app.features.transactions.models import LlmToolCall, TokenUsage
from app.integrations.embeddings.fake import build_fake_vector
from app.mcp_server.authority_catalog import AUTHORITY_CATALOG_URI
from app.mcp_server.local_command import serve_local_mcp_client
from tests.factories.authorities import build_authority
from tests.factories.knowledge import build_knowledge_chunk
from tests.support.database_rows import add_and_flush
from tests.support.knowledge_search import save_searchable_source
from tests.support.logging_state import keep_logging_state
from tests.support.mcp_server import (
    NEW_PROTOCOL,
    OLD_PROTOCOL,
    read_error_code,
    read_result,
)

pytestmark = [allure.feature("mcp_server")]

STDIO_STORY = "ARCHITECTURE §7.12"
PRIVACY_STORY = "SECURITY §15"

COMMAND_NAME = "run_mcp_server_local"
SERVER_SIDE_PATH = Path(__file__).resolve().parents[2]
PROCESS_SECONDS = 60

AUTHORITY_NAME = "Ausländerbehörde"
# "ü", "ß" and Bengali signs, and a line break inside a value.
CONTENT = "Die Frist für die Straße endet.\nসময়সীমা এক মাস।"
SECRET_WORD = "Geheimwort"  # noqa: S105  (invented)


def _build_process_environment(database_url: str | None) -> dict[str, str]:
    # The settings of `tests/conftest.py` are in `os.environ` already. They win
    # over a `.env` file, and without another address nothing can connect.
    environment = os.environ | {
        "LLM_PROVIDER": "fake",
        "EMBEDDING_MODEL": "search-model",
        "LOG_LEVEL": "DEBUG",
    }
    if database_url is not None:
        environment["DATABASE_URL"] = database_url
    return environment


async def _save_authority_with_source(session: AsyncSession) -> str:
    authority = build_authority(display_name=AUTHORITY_NAME)
    await add_and_flush(session, authority)
    knowledge_source, _ = await save_searchable_source(
        session, authority.id, [], title="Merkblatt"
    )
    # The process uses the plain fake, so a similar text gets a near vector.
    await add_and_flush(
        session,
        build_knowledge_chunk(
            knowledge_source,
            content=CONTENT,
            embedding=list(build_fake_vector(CONTENT)),
        ),
    )
    await session.commit()
    return str(authority.id)


class RawProcess:
    """The real command, with its raw input and output."""

    def __init__(self, process: asyncio.subprocess.Process) -> None:
        assert process.stdin is not None
        assert process.stdout is not None
        self._process = process
        self._input = process.stdin
        self._output = process.stdout
        self.output_lines: list[bytes] = []

    async def send(self, message: dict[str, Any]) -> None:
        """Send one message as a client does."""
        text = json.dumps({"jsonrpc": "2.0"} | message, ensure_ascii=False)
        await self.send_line(text)

    async def send_line(self, text: str) -> None:
        """Send one line, also one that is no message."""
        self._input.write(text.encode() + b"\n")
        await self._input.drain()

    async def ask(self, request_id: int, method: str, **params: Any) -> dict[str, Any]:
        """Send a request and wait for its answer."""
        await self.send({"id": request_id, "method": method, "params": params})
        while True:
            line = await self._output.readline()
            assert line, "The process has closed its output."
            self.output_lines.append(line)
            answer: dict[str, Any] = json.loads(line)
            if answer.get("id") == request_id:
                return answer

    async def close_input_and_wait(self) -> tuple[int, str]:
        """Close the input, as a client does at its end.

        Returns:
            The exit code and the text of standard error.
        """
        remaining_output, error_output = await self._process.communicate()
        self.output_lines.extend(remaining_output.splitlines(keepends=True))
        assert self._process.returncode is not None
        return self._process.returncode, error_output.decode()


@asynccontextmanager
async def _start_command(database_url: str | None) -> AsyncIterator[RawProcess]:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "app.command_line",
        COMMAND_NAME,
        cwd=SERVER_SIDE_PATH,
        env=_build_process_environment(database_url),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(PROCESS_SECONDS):
            yield RawProcess(process)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


async def _initialize(process: RawProcess) -> None:
    answer = await process.ask(
        1,
        "initialize",
        protocolVersion="2025-11-25",
        capabilities={},
        clientInfo={"name": "test", "version": "1"},
    )
    assert answer["result"]["serverInfo"]["name"] == "behoerdenbrief-assistant"
    await process.send({"method": "notifications/initialized"})


def _assert_every_line_is_a_protocol_message(output_lines: list[bytes]) -> None:
    for line in output_lines:
        assert line.endswith(b"\n")
        assert b"\r" not in line
        assert json.loads(line).get("jsonrpc") == "2.0"


def _read_tool_text(answer: dict[str, Any]) -> dict[str, Any]:
    values: dict[str, Any] = json.loads(answer["result"]["content"][0]["text"])
    return values


async def test_every_output_line_of_the_process_is_a_protocol_message(
    test_database_session: AsyncSession, migrated_test_database_url: SecretStr
) -> None:
    allure.dynamic.story(STDIO_STORY)
    authority_id = await _save_authority_with_source(test_database_session)

    async with _start_command(migrated_test_database_url.get_secret_value()) as process:
        await _initialize(process)
        authorities = await process.ask(
            2, "tools/call", name="list_authorities", arguments={}
        )
        found = await process.ask(
            3,
            "tools/call",
            name="search_official_sources",
            arguments={"authority_id": authority_id, "query": CONTENT.split("\n")[0]},
        )
        wrong_input = await process.ask(
            4,
            "tools/call",
            name="get_authority_details",
            arguments={"authority_id": SECRET_WORD},
        )
        await process.send_line(f"{SECRET_WORD} is no message")
        prompt = await process.ask(
            5,
            "prompts/get",
            name="explain_official_topic",
            arguments={"authority_name": AUTHORITY_NAME, "topic": "সময়সীমা"},
        )
        exit_code, error_output = await process.close_input_and_wait()

    # The signs arrive as they are, in UTF-8.
    assert AUTHORITY_NAME in _read_tool_text(authorities)["authorities"][0].values()
    assert [chunk["content"] for chunk in _read_tool_text(found)["chunks"]] == [CONTENT]
    assert "সময়সীমা".encode() in b"".join(process.output_lines)
    prompt_text = prompt["result"]["messages"][0]["content"]["text"]
    assert AUTHORITY_NAME in prompt_text
    assert "সময়সীমা" in prompt_text

    # One error, with nothing but our code.
    assert wrong_input["result"]["isError"] is True
    assert _read_tool_text(wrong_input) == {"error_code": "invalid_tool_input"}

    # The search has saved its tokens, without an access token.
    [usage] = await test_database_session.scalars(select(TokenUsage))
    assert usage.operation_type == TokenUsageOperationType.MCP_QUERY
    assert usage.mcp_access_token_id is None
    assert usage.input_tokens > 0

    # Every call has a row of the local command. A prompt has none.
    rows = await test_database_session.scalars(
        select(LlmToolCall).order_by(LlmToolCall.created_at)
    )
    assert [
        (row.caller_type, row.mcp_access_token_id, row.tool_name, row.error_code)
        for row in rows
    ] == [
        ("mcp_local", None, "list_authorities", None),
        ("mcp_local", None, "search_official_sources", None),
        ("mcp_local", None, "get_authority_details", "invalid_tool_input"),
    ]

    # Standard output has only the protocol, standard error has the log.
    assert len(process.output_lines) >= 5
    _assert_every_line_is_a_protocol_message(process.output_lines)
    assert "The local MCP server has started" in error_output
    assert "The local MCP server has ended" in error_output
    assert SECRET_WORD not in error_output
    assert exit_code == 0


async def test_process_without_a_database_gives_a_general_error() -> None:
    allure.dynamic.story(PRIVACY_STORY)

    # The address of `tests/conftest.py` can never connect.
    async with _start_command(None) as process:
        await _initialize(process)
        answer = await process.ask(
            2, "tools/call", name="list_authorities", arguments={}
        )
        exit_code, error_output = await process.close_input_and_wait()

    assert _read_tool_text(answer) == {"error_code": "internal_error"}
    _assert_every_line_is_a_protocol_message(process.output_lines)
    assert "A tool of the MCP server failed" in error_output
    assert "Traceback" not in error_output
    assert "test_password" not in error_output + repr(process.output_lines)
    assert exit_code == 0


@pytest.mark.parametrize("mode", [OLD_PROTOCOL, NEW_PROTOCOL])
async def test_client_of_the_library_works_over_stdio(
    test_database_session: AsyncSession,
    migrated_test_database_url: SecretStr,
    mode: str,
) -> None:
    allure.dynamic.story(STDIO_STORY)
    authority_id = await _save_authority_with_source(test_database_session)
    command = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.command_line", COMMAND_NAME],
        cwd=SERVER_SIDE_PATH,
        env=_build_process_environment(migrated_test_database_url.get_secret_value()),
    )

    async with (
        asyncio.timeout(PROCESS_SECONDS),
        Client(command, mode=mode) as client,
    ):
        tools = (await client.list_tools()).tools
        details, wrong_input = await asyncio.gather(
            client.call_tool("get_authority_details", {"authority_id": authority_id}),
            client.call_tool("get_authority_details", {}),
        )
        catalog = await client.read_resource(AUTHORITY_CATALOG_URI)

    assert len(tools) == 3
    assert AUTHORITY_NAME in json.dumps(read_result(details), ensure_ascii=False)
    assert read_error_code(wrong_input) == "invalid_tool_input"
    assert authority_id in catalog.model_dump_json()


@pytest.fixture
def started_servers(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[object]]:
    """Replace the server with a list of the settings that it gets."""
    servers: list[object] = []

    async def remember_settings(settings: object) -> None:
        servers.append(settings)

    monkeypatch.setattr(
        app.mcp_server.local_command, "serve_local_mcp_client", remember_settings
    )
    with keep_logging_state():
        yield servers


def test_command_does_not_start_in_production(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    started_servers: list[object],
) -> None:
    allure.dynamic.story("SECURITY §10a.2")
    # Only the one value: the refusal comes before any other setting is read.
    monkeypatch.setattr(
        app.core.config,
        "get_settings",
        lambda: SimpleNamespace(app_env="production", log_level="INFO"),
    )

    exit_code = main([COMMAND_NAME])

    output = capsys.readouterr()
    assert exit_code == 1
    assert started_servers == []
    assert output.out == ""
    assert "does not start in production" in output.err


def test_command_starts_the_server_and_logs_to_standard_error(
    capsys: pytest.CaptureFixture[str],
    started_servers: list[object],
) -> None:
    allure.dynamic.story(STDIO_STORY)

    exit_code = main([COMMAND_NAME])
    logging.getLogger("app").warning("Invented line")

    output = capsys.readouterr()
    assert exit_code == 0
    assert len(started_servers) == 1
    assert output.out == ""
    assert "Invented line" in output.err


def test_command_returns_1_when_the_settings_are_invalid(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    started_servers: list[object],
) -> None:
    allure.dynamic.story(STDIO_STORY)

    def raise_invalid_settings_error() -> None:
        raise InvalidSettingsError("DATABASE_URL is missing.")

    monkeypatch.setattr(app.core.config, "get_settings", raise_invalid_settings_error)

    exit_code = main([COMMAND_NAME])

    output = capsys.readouterr()
    assert exit_code == 1
    assert started_servers == []
    assert output.out == ""
    assert "DATABASE_URL is missing." in output.err


async def test_server_ends_when_the_client_closes_the_input(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(STDIO_STORY)

    @asynccontextmanager
    async def open_closed_input() -> AsyncIterator[tuple[Any, Any]]:
        input_writer, input_reader = anyio.create_memory_object_stream[Any](0)
        output_writer, output_reader = anyio.create_memory_object_stream[Any](0)
        input_writer.close()
        async with input_reader, output_writer, output_reader:
            yield input_reader, output_writer

    monkeypatch.setattr(app.mcp_server.local_command, "stdio_server", open_closed_input)

    with caplog.at_level(logging.INFO, logger="app"):
        async with asyncio.timeout(10):
            await serve_local_mcp_client(load_settings())

    assert [record.getMessage() for record in caplog.records] == [
        "The local MCP server has started",
        "The local MCP server has ended",
    ]
