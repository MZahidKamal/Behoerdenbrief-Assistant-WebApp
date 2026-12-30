"""MCP tests: parallel calls, the time limit, closed connections and the stop.

A call holds a place until its work has ended, however it ends (SECURITY §11).
"""

import asyncio
import contextlib
import json
import logging
import os
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

import allure
import httpx
import pytest
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.shared.exceptions import MCPError
from mcp_types import INTERNAL_ERROR
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.transactions.models import LlmToolCall, TokenUsage
from app.integrations.embeddings.base import EmbeddingRequest, EmbeddingResult
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.llm.tools import ToolOutput, ToolResources, ToolScope
from app.mcp_server.authority_catalog import AUTHORITY_CATALOG_URI
from app.mcp_server.call_places import (
    McpCallPlaces,
    NoFreeMcpCallPlaceError,
    TooManyMcpCallsAtOnceError,
)
from app.mcp_server.http_endpoint import McpHttpEndpoint
from tests.factories.authorities import build_authority
from tests.support.authenticated_requests import NOW
from tests.support.database_rows import add_and_flush, count_rows
from tests.support.dummy_tools import DummyToolOutput, LookUpTopicToolInput
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.knowledge_search import save_searchable_source
from tests.support.manual_clock import ManualClock
from tests.support.mcp_http import (
    McpHttpTest,
    SavedAccessToken,
    build_message,
    create_mcp_application,
    run_mcp_http_test,
    save_access_token,
)
from tests.support.mcp_http_process import TOLD_LINE_MARK
from tests.support.mcp_server import (
    NEW_PROTOCOL,
    OLD_PROTOCOL,
    create_public_tool,
    read_error_code,
    use_only_these_tools,
)
from tests.support.real_server import run_real_server

pytestmark = [allure.feature("mcp_server")]

PLACES_STORY = "SECURITY §11"
HTTP_STORY = "ARCHITECTURE §7.12"

SERVER_SIDE_PATH = Path(__file__).resolve().parents[2]
CALLS_PER_TOKEN = 4
CALLS_PER_PROCESS = 8
# Long enough that the work surely starts before, also on a busy computer.
SHORT_TIME_LIMIT_SECONDS = 2.0

both_protocols = pytest.mark.parametrize("mode", [OLD_PROTOCOL, NEW_PROTOCOL])


class SlowTool:
    """A tool that works until the test releases it. The topic "short" does not."""

    def __init__(self) -> None:
        self.started_count = 0
        self.saved_count = 0
        self.release = asyncio.Event()

    async def handle(
        self,
        tool_input: LookUpTopicToolInput,
        _scope: ToolScope,
        _resources: ToolResources,
    ) -> ToolOutput:
        """Work, and save something at the end, also when it is cancelled."""
        if tool_input.topic == "short":
            return DummyToolOutput(text="done")
        self.started_count += 1
        try:
            await self.release.wait()
        finally:
            # Like saving the paid tokens: it needs more than one step.
            await asyncio.sleep(0.05)
            self.saved_count += 1
        return DummyToolOutput(text="done")

    async def wait_until_started(self, count: int) -> None:
        """Wait until so many calls work, at most 5 seconds."""
        ends_at = time.monotonic() + 5
        while self.started_count < count and time.monotonic() < ends_at:
            await asyncio.sleep(0.01)
        assert self.started_count >= count

    async def wait_until_saved(self, count: int) -> None:
        """Wait until so many calls have ended their work, at most 5 seconds."""
        ends_at = time.monotonic() + 5
        while self.saved_count < count and time.monotonic() < ends_at:
            await asyncio.sleep(0.01)
        assert self.saved_count >= count


@pytest.fixture
def slow_tool(monkeypatch: pytest.MonkeyPatch) -> SlowTool:
    """Let the server offer only the slow tool, with the name `look_up_topic`."""
    tool = SlowTool()
    use_only_these_tools(monkeypatch, create_public_tool(tool.handle))
    return tool


def _build_call(mode: str, topic: str) -> tuple[dict[str, str], dict[str, Any]]:
    # The headers and the message of one plain call.
    params: dict[str, Any] = {"name": "look_up_topic", "arguments": {"topic": topic}}
    if mode == OLD_PROTOCOL:
        return {}, build_message("tools/call", params)
    params["_meta"] = {
        "io.modelcontextprotocol/protocolVersion": NEW_PROTOCOL,
        "io.modelcontextprotocol/clientCapabilities": {},
    }
    headers = {
        "MCP-Protocol-Version": NEW_PROTOCOL,
        "Mcp-Method": "tools/call",
        "Mcp-Name": "look_up_topic",
    }
    return headers, build_message("tools/call", params)


async def _call(
    test: McpHttpTest,
    access_token: SavedAccessToken,
    topic: str = "long",
    mode: str = OLD_PROTOCOL,
) -> httpx.Response:
    headers, message = _build_call(mode, topic)
    return await test.post(access_token.header | headers, message)


def _read_tool_text(response: httpx.Response) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    values: dict[str, Any] = json.loads(response.json()["result"]["content"][0]["text"])
    return values


async def _assert_all_places_are_free(
    test: McpHttpTest, access_token: SavedAccessToken, slow_tool: SlowTool
) -> None:
    # The server has all of its places, and the token can fill its own again.
    free_places = test.application.state.mcp_http_endpoint.call_places._free_places
    ends_at = time.monotonic() + 5
    while free_places._value < CALLS_PER_PROCESS and time.monotonic() < ends_at:
        await asyncio.sleep(0.01)
    assert free_places._value == CALLS_PER_PROCESS
    slow_tool.release.clear()
    already_started = slow_tool.started_count
    calls = [
        asyncio.create_task(_call(test, access_token)) for _ in range(CALLS_PER_TOKEN)
    ]
    await slow_tool.wait_until_started(already_started + CALLS_PER_TOKEN)
    slow_tool.release.set()
    responses = await asyncio.gather(*calls)
    assert [_read_tool_text(response) for response in responses] == [
        {"text": "done"}
    ] * CALLS_PER_TOKEN


async def test_fifth_call_of_a_token_is_refused_at_once(
    test_database_session: AsyncSession, slow_tool: SlowTool
) -> None:
    allure.dynamic.story(PLACES_STORY)
    first_token = await save_access_token(test_database_session)
    second_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        calls = [asyncio.create_task(_call(test, first_token)) for _ in range(4)]
        await slow_tool.wait_until_started(4)
        fifth = await _call(test, first_token, "short")
        other_token = await _call(test, second_token, "short")
        slow_tool.release.set()
        responses = await asyncio.gather(*calls)

        assert (fifth.status_code, fifth.json().get("code")) == (429, "rate_limited")
        assert fifth.headers.get("retry-after") == "10"
        assert _read_tool_text(other_token) == {"text": "done"}
        assert {response.status_code for response in responses} == {200}
        await _assert_all_places_are_free(test, first_token, slow_tool)


async def test_server_takes_only_eight_calls_at_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(PLACES_STORY)
    places = McpCallPlaces(wait_seconds=0.05)
    release = asyncio.Event()
    token_ids = [uuid4(), uuid4(), uuid4()]

    async def hold(token_number: int) -> None:
        async with places.hold_place(token_ids[token_number]):
            await release.wait()

    holders = [
        asyncio.create_task(hold(number % 2)) for number in range(CALLS_PER_PROCESS)
    ]
    await asyncio.sleep(0.01)
    with (
        caplog.at_level(logging.WARNING, logger="app"),
        pytest.raises(NoFreeMcpCallPlaceError) as refused,
    ):
        await hold(2)
    release.set()
    await asyncio.gather(*holders)
    await hold(2)

    assert refused.value.status == 503
    assert dict(refused.value.get_response_headers() or {}) == {"Retry-After": "10"}
    [record] = caplog.records
    assert str(token_ids[2]) not in repr(vars(record))
    assert len(places._call_count_by_token) == 0


@pytest.mark.parametrize("error", [None, RuntimeError(), asyncio.CancelledError()])
async def test_every_end_of_a_call_gives_its_place_back(
    error: BaseException | None,
) -> None:
    allure.dynamic.story(PLACES_STORY)
    places = McpCallPlaces()

    with contextlib.suppress(RuntimeError, asyncio.CancelledError):
        async with places.hold_place(uuid4()):
            assert places._free_places._value == CALLS_PER_PROCESS - 1
            if error is not None:
                raise error

    assert places._free_places._value == CALLS_PER_PROCESS
    assert len(places._call_count_by_token) == 0


def test_fixed_times_are_the_decided_ones() -> None:
    allure.dynamic.story(PLACES_STORY)
    endpoint = McpHttpEndpoint()

    assert endpoint.time_limit_seconds == 60
    assert endpoint.body_wait_seconds == 10
    assert endpoint.call_places._wait_seconds == 10


async def test_waiting_call_gets_the_next_free_place() -> None:
    allure.dynamic.story(PLACES_STORY)
    places = McpCallPlaces(wait_seconds=5)
    releases = [asyncio.Event() for _ in range(CALLS_PER_PROCESS)]
    token_ids = [uuid4(), uuid4()]
    steps: list[str] = []

    async def hold(number: int) -> None:
        async with places.hold_place(token_ids[number % 2]):
            await releases[number].wait()

    async def wait_for_a_place() -> None:
        async with places.hold_place(uuid4()):
            steps.append("got a place")

    holders = [asyncio.create_task(hold(number)) for number in range(CALLS_PER_PROCESS)]
    waiting = asyncio.create_task(wait_for_a_place())
    await asyncio.sleep(0.02)
    steps.append("one call ends")
    releases[0].set()
    await waiting
    for release in releases:
        release.set()
    await asyncio.gather(*holders)

    assert steps == ["one call ends", "got a place"]


async def test_waiting_calls_count_for_their_token() -> None:
    allure.dynamic.story(PLACES_STORY)
    places = McpCallPlaces(wait_seconds=5)
    token_id = uuid4()

    async with (
        places.hold_place(uuid4()),
        places.hold_place(uuid4()),
        places.hold_place(uuid4()),
        places.hold_place(uuid4()),
        places.hold_place(uuid4()),
        places.hold_place(uuid4()),
        places.hold_place(uuid4()),
        places.hold_place(uuid4()),
    ):

        async def wait_for_a_place() -> None:
            async with places.hold_place(token_id):
                pass

        waiting = [asyncio.create_task(wait_for_a_place()) for _ in range(4)]
        await asyncio.sleep(0.01)
        try:
            with pytest.raises(TooManyMcpCallsAtOnceError):
                await wait_for_a_place()
        finally:
            # Also after a failure, or their errors land in the next test.
            for task in waiting:
                task.cancel()
            await asyncio.gather(*waiting, return_exceptions=True)

    assert len(places._call_count_by_token) == 0


@both_protocols
async def test_time_limit_gives_a_general_error_and_frees_the_place(
    test_database_session: AsyncSession,
    slow_tool: SlowTool,
    caplog: pytest.LogCaptureFixture,
    mode: str,
) -> None:
    allure.dynamic.story(PLACES_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        endpoint = test.application.state.mcp_http_endpoint
        endpoint.time_limit_seconds = SHORT_TIME_LIMIT_SECONDS
        with caplog.at_level(logging.DEBUG, logger="app"):
            responses = await asyncio.gather(
                *(_call(test, access_token, mode=mode) for _ in range(CALLS_PER_TOKEN))
            )
        # The work had ended before the answers came.
        assert slow_tool.saved_count == CALLS_PER_TOKEN
        endpoint.time_limit_seconds = 30.0
        assert await count_rows(test_database_session, LlmToolCall) == 0
        await _assert_all_places_are_free(test, access_token, slow_tool)

    assert [_read_tool_text(response) for response in responses] == [
        {"error_code": "internal_error"}
    ] * CALLS_PER_TOKEN
    assert [
        (record.getMessage(), vars(record).get("tool_name"))
        for record in caplog.records
        if record.levelno >= logging.WARNING
    ] == [
        ("A tool call of the MCP server was stopped", "look_up_topic")
    ] * CALLS_PER_TOKEN


class HangingProvider(FakeEmbeddingProvider):
    """A provider that never answers. The call can still have cost money."""

    async def embed_texts(
        self, request: EmbeddingRequest, model_name: str
    ) -> EmbeddingResult:
        """Wait for much longer than the time limit of the test."""
        await asyncio.sleep(30)
        return await super().embed_texts(request, model_name)


@both_protocols
async def test_stopped_search_still_saves_what_it_may_have_cost(
    test_database_session: AsyncSession, mode: str
) -> None:
    allure.dynamic.story("RAG §6.3: tokens")
    authority = build_authority(display_name="Jobcenter", is_active=True)
    await add_and_flush(test_database_session, authority)
    authority_id = str(authority.id)
    await save_searchable_source(
        test_database_session, authority.id, [("Die Frist", 0.0)]
    )
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session, HangingProvider()) as test:
        endpoint = test.application.state.mcp_http_endpoint
        endpoint.time_limit_seconds = SHORT_TIME_LIMIT_SECONDS
        async with test.connect(access_token, mode) as client:
            result = await client.call_tool(
                "search_official_sources",
                {"authority_id": authority_id, "query": "Frist"},
            )

    assert read_error_code(result) == "internal_error"
    [usage] = await test_database_session.scalars(select(TokenUsage))
    assert usage.mcp_access_token_id == access_token.id
    assert usage.token_counts_complete is False


@both_protocols
async def test_time_limit_also_stops_the_catalog(
    test_database_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    mode: str,
) -> None:
    allure.dynamic.story(PLACES_STORY)
    access_token = await save_access_token(test_database_session)

    async def hang(*_arguments: object, **_options: object) -> str:
        await asyncio.sleep(30)
        return ""

    monkeypatch.setattr("app.mcp_server.server.read_authority_catalog", hang)

    async with run_mcp_http_test(test_database_session) as test:
        endpoint = test.application.state.mcp_http_endpoint
        endpoint.time_limit_seconds = SHORT_TIME_LIMIT_SECONDS
        async with test.connect(access_token, mode) as client:
            with (
                caplog.at_level(logging.WARNING, logger="app"),
                pytest.raises(MCPError) as raised,
            ):
                await client.read_resource(AUTHORITY_CATALOG_URI)

    assert raised.value.error.code == INTERNAL_ERROR
    assert raised.value.error.message == "The resource could not be read."
    assert [record.getMessage() for record in caplog.records] == [
        "Reading the authority catalog of the MCP server was stopped"
    ]


async def test_sdk_that_never_answers_gives_a_general_error(
    test_database_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(PLACES_STORY)
    access_token = await save_access_token(test_database_session)

    async def hang(*_arguments: object) -> None:
        await asyncio.sleep(30)

    monkeypatch.setattr("app.mcp_server.http_endpoint._SDK_ANSWER_SECONDS", 0.05)

    async with run_mcp_http_test(test_database_session) as test, asyncio.timeout(5):
        test.application.state.mcp_http_endpoint.time_limit_seconds = 0.05
        monkeypatch.setattr(StreamableHTTPSessionManager, "handle_request", hang)
        response = await test.post(access_token.header)

    assert response.status_code == 500
    assert response.json().get("code") == "internal_error"


@both_protocols
async def test_cancelled_request_ends_its_work_and_frees_the_place(
    test_database_session: AsyncSession, slow_tool: SlowTool, mode: str
) -> None:
    allure.dynamic.story(PLACES_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        calls = [
            asyncio.create_task(_call(test, access_token, mode=mode))
            for _ in range(CALLS_PER_TOKEN)
        ]
        await slow_tool.wait_until_started(CALLS_PER_TOKEN)
        for call in calls:
            call.cancel()
        results = await asyncio.gather(*calls, return_exceptions=True)

        assert {type(result) for result in results} == {asyncio.CancelledError}
        assert slow_tool.saved_count == CALLS_PER_TOKEN
        await _assert_all_places_are_free(test, access_token, slow_tool)


@both_protocols
async def test_closed_connection_ends_the_work_and_frees_the_place(
    test_database_session: AsyncSession, slow_tool: SlowTool, mode: str
) -> None:
    allure.dynamic.story(PLACES_STORY)
    access_token = await save_access_token(test_database_session)
    counter_store = InMemoryRateLimitCounterStore()
    clock = ManualClock(NOW)
    application = create_mcp_application(
        test_database_session, clock=clock, counter_store=counter_store
    )

    async with run_real_server(application, lifespan="on") as address:
        async with httpx.AsyncClient(base_url=address, timeout=10) as http_client:
            test = McpHttpTest(
                application=application,
                http_client=http_client,
                counter_store=counter_store,
                clock=clock,
            )
            calls = [
                asyncio.create_task(_call(test, access_token, mode=mode))
                for _ in range(CALLS_PER_TOKEN)
            ]
            await slow_tool.wait_until_started(CALLS_PER_TOKEN)
            for call in calls:
                call.cancel()
            await asyncio.gather(*calls, return_exceptions=True)
            # Nobody has released the tool: only the closed connection ends it.
            await slow_tool.wait_until_saved(CALLS_PER_TOKEN)
            async with asyncio.timeout(5):
                while (await _call(test, access_token, "short")).status_code != 200:
                    await asyncio.sleep(0.01)
            await _assert_all_places_are_free(test, access_token, slow_tool)


async def _send_raw_messages(
    test: McpHttpTest, access_token: SavedAccessToken, messages: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    # Give the app exactly these messages of a connection, and return its answer.
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return messages.pop(0)

    async def send(message: Any) -> None:
        sent.append(message)

    await test.application(
        {
            "type": "http",
            "method": "POST",
            "path": "/mcp",
            "raw_path": b"/mcp",
            "root_path": "",
            "query_string": b"",
            "headers": [(b"authorization", f"Bearer {access_token.text}".encode())],
            "client": ("192.0.2.1", 50_000),
            "server": ("test", 80),
            "scheme": "http",
            "http_version": "1.1",
        },
        receive,
        send,
    )
    return sent


async def test_body_that_ends_too_early_reaches_no_tool(
    test_database_session: AsyncSession, slow_tool: SlowTool
) -> None:
    allure.dynamic.story(PLACES_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        sent = await _send_raw_messages(
            test,
            access_token,
            [
                {"type": "http.request", "body": b"{", "more_body": True},
                {"type": "http.disconnect"},
            ],
        )

    assert sent[0].get("status") == 400
    assert slow_tool.started_count == 0


async def test_sdk_hears_that_the_client_is_gone(
    test_database_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(PLACES_STORY)
    access_token = await save_access_token(test_database_session)
    heard: list[dict[str, Any]] = []

    async def read_twice(
        _manager: object, _scope: object, receive: Any, _send: object
    ) -> None:
        heard.append(await receive())
        heard.append(await receive())

    async with run_mcp_http_test(test_database_session) as test, asyncio.timeout(5):
        monkeypatch.setattr(StreamableHTTPSessionManager, "handle_request", read_twice)
        sent = await _send_raw_messages(
            test,
            access_token,
            [
                {"type": "http.request", "body": b"{}", "more_body": False},
                # A late message does not count as the end of the connection.
                {"type": "http.request", "body": b"", "more_body": False},
                {"type": "http.disconnect"},
            ],
        )

    assert heard == [
        {"type": "http.request", "body": b"{}", "more_body": False},
        {"type": "http.disconnect"},
    ]
    assert sent == []


@asynccontextmanager
async def _start_process(
    database_url: str,
) -> AsyncIterator[asyncio.subprocess.Process]:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        # Python then also warns about open connections and tasks.
        "-X",
        "dev",
        "-m",
        "tests.support.mcp_http_process",
        cwd=SERVER_SIDE_PATH,
        env=os.environ | {"DATABASE_URL": database_url, "LLM_PROVIDER": "fake"},
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(60):
            yield process
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


async def _read_told_line(
    process: asyncio.subprocess.Process, log_lines: list[str]
) -> str:
    assert process.stdout is not None
    while True:
        line = (await process.stdout.readline()).decode()
        assert line, "The process has closed its output."
        if line.startswith(TOLD_LINE_MARK):
            return line.removeprefix(TOLD_LINE_MARK).strip()
        log_lines.append(line)


async def test_real_process_ends_cleanly_while_a_call_runs(
    test_database_session: AsyncSession, migrated_test_database_url: SecretStr
) -> None:
    allure.dynamic.story(HTTP_STORY)
    access_token = await save_access_token(test_database_session)
    _, slow_message = _build_call(OLD_PROTOCOL, "Frist")
    fast_message = build_message("tools/call", {"name": "list_authorities"})
    headers = access_token.header | {"Accept": "application/json"}

    log_lines: list[str] = []

    async with _start_process(migrated_test_database_url.get_secret_value()) as process:
        port = int(await _read_told_line(process, log_lines))
        async with httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{port}", timeout=20
        ) as http_client:
            first_response = await http_client.post(
                "/mcp?token=Geheimwort", json=fast_message, headers=headers
            )
            running_call = asyncio.create_task(
                http_client.post("/mcp", json=slow_message, headers=headers)
            )
            assert await _read_told_line(process, log_lines) == "working"
            slow_response, last_output = await asyncio.gather(
                running_call, process.communicate(b"stop\n")
            )
    log_text = "".join([*log_lines, *(part.decode() for part in last_output)])

    # The running call got its answer, and both calls have their row.
    assert _read_tool_text(first_response) == {"authorities": []}
    assert _read_tool_text(slow_response) == {"text": "done"}
    assert await count_rows(test_database_session, LlmToolCall) == 2
    assert process.returncode == 0
    assert "Application shutdown complete" in log_text
    # The access line is there, but without the query.
    assert "/mcp?***" in log_text
    for warning in (
        "Traceback",
        "Warning",
        "never retrieved",
        "destroyed",
        "unclosed",
        "Geheimwort",
        access_token.text,
    ):
        assert warning not in log_text
