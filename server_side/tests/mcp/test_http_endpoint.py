"""MCP tests: the server over the real HTTP path, with the client of the SDK.

The real app and the TestDB. The embedding model is always the fake one.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import allure
import httpx
import pytest
from mcp.client import Client
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp_types import METHOD_NOT_FOUND, TextContent
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.features.replies.constants import ChatSenderRole
from app.features.transactions.models import LlmToolCall, TokenUsage
from app.features.users.models import User
from app.mcp_server import http_endpoint
from app.mcp_server.authority_catalog import AUTHORITY_CATALOG_URI
from app.mcp_server.browser_block import McpBrowserBlockMiddleware
from app.mcp_server.server import build_mcp_server
from app.mcp_server.topic_prompt import TOPIC_PROMPT_NAME
from tests.factories.authorities import build_authority
from tests.support.authenticated_requests import NOW
from tests.support.database_rows import add_and_flush, add_new_letter, count_rows
from tests.support.dummy_tools import ReceivedCall, create_look_up_topic_tool
from tests.support.encrypted_reply_rows import (
    save_explanation,
    save_ready_chat_message,
    save_ready_preview,
)
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.knowledge_search import build_arrow_provider, save_searchable_source
from tests.support.manual_clock import ManualClock
from tests.support.mcp_http import (
    McpHttpTest,
    build_message,
    create_mcp_application,
    run_mcp_http_test,
    save_access_token,
)
from tests.support.mcp_server import (
    NEW_PROTOCOL,
    OLD_PROTOCOL,
    ToolCallRecorderInMemory,
    call_tool_once,
    create_server_parts,
    read_error_code,
    read_result,
    use_only_these_tools,
)

pytestmark = [allure.feature("mcp_server")]

HTTP_STORY = "ARCHITECTURE §7.12"
API_STORY = "API_DESIGN §6"
ROW_STORY = "DATA_MODEL §3.4"
PRIVACY_STORY = "SECURITY §15"

SECRET_TEXT = "Geheimwort-4711"  # noqa: S105  (invented)
GOOD_CONTENT = "Die Frist endet nach einem Monat. বাংলা"
BODY_LIMIT = 65_536

both_protocols = pytest.mark.parametrize("mode", [OLD_PROTOCOL, NEW_PROTOCOL])
both_protocol_headers = pytest.mark.parametrize(
    "protocol_header", [{}, {"MCP-Protocol-Version": NEW_PROTOCOL}]
)


async def _read_rows(session: AsyncSession) -> list[tuple[Any, ...]]:
    rows = await session.scalars(select(LlmToolCall).order_by(LlmToolCall.created_at))
    return [
        (
            row.caller_type,
            row.mcp_access_token_id,
            row.tool_name,
            row.succeeded,
            row.error_code,
            row.transaction_id,
        )
        for row in rows
    ]


async def _use_everything(client: Client, ids: list[str], query: str) -> list[str]:
    # Every tool with each id, then the catalog and the prompt.
    answers: list[str] = []
    for tool in (await client.list_tools()).tools:
        for used_id in ids:
            arguments: dict[str, Any] = {}
            if "authority_id" in tool.input_schema["properties"]:
                arguments["authority_id"] = used_id
            if "query" in tool.input_schema["properties"]:
                arguments["query"] = query
            result = await client.call_tool(tool.name, arguments)
            answers.append(result.model_dump_json())
    [resource] = (await client.list_resources()).resources
    answers.append((await client.read_resource(str(resource.uri))).model_dump_json())
    [prompt] = (await client.list_prompts()).prompts
    prompt_result = await client.get_prompt(
        prompt.name, {"authority_name": "Jobcenter", "topic": "Frist"}
    )
    answers.append(prompt_result.model_dump_json())
    return answers


@both_protocols
async def test_client_can_use_everything_and_gets_no_personal_data(
    test_database_session: AsyncSession, mode: str
) -> None:
    allure.dynamic.story("MC-04")

    # Arrange: a user with a letter, a chat and a reply, each with a marker.
    session = test_database_session
    assert isinstance(session.bind, AsyncEngine)
    letter = await add_new_letter(session)
    letter_id, user_id = letter.id, letter.user_id
    authority = build_authority(display_name="Jobcenter", is_active=True)
    await add_and_flush(session, authority)
    authority_id = authority.id
    await save_searchable_source(session, authority_id, [(GOOD_CONTENT, 0.0)])
    user_email = (await session.get_one(User, user_id)).email
    assert user_email is not None
    await session.commit()
    await save_explanation(session.bind, letter_id, summary="Marke-Erklaerung")
    await save_ready_chat_message(
        session.bind, letter_id, ChatSenderRole.USER, "Marke-Frage zur Frist"
    )
    await save_ready_preview(session.bind, letter_id, "Marke-Antwort", ["Marke-Offen"])
    access_token = await save_access_token(session)

    # Act
    async with (
        run_mcp_http_test(session, build_arrow_provider(0.0)) as test,
        test.connect(access_token, mode) as client,
    ):
        answers = await _use_everything(
            client,
            [str(authority_id), str(letter_id), str(user_id)],
            "Marke-Frage zur Frist",
        )

    # Assert
    assert len(answers) == 11
    assert any(GOOD_CONTENT in answer for answer in answers)
    assert "Authority: Jobcenter. Topic: Frist." in answers[-1]
    for answer in answers:
        for personal_value in ("Marke-", user_email, str(user_id), str(letter_id)):
            assert personal_value not in answer
        assert access_token.text not in answer


@both_protocols
async def test_every_call_writes_a_row_for_its_access_token(
    test_database_session: AsyncSession, mode: str
) -> None:
    allure.dynamic.story(ROW_STORY)
    access_token = await save_access_token(test_database_session)

    async with (
        run_mcp_http_test(test_database_session) as test,
        test.connect(access_token, mode) as client,
    ):
        await client.call_tool("list_authorities", {})
        await client.call_tool("get_authority_details", {"authority_id": SECRET_TEXT})
        await client.call_tool(SECRET_TEXT, {"text": SECRET_TEXT})
        await client.list_tools()
        await client.read_resource(AUTHORITY_CATALOG_URI)

    start = ("mcp_http", access_token.id)
    assert await _read_rows(test_database_session) == [
        (*start, "list_authorities", True, None, None),
        (*start, "get_authority_details", False, "invalid_tool_input", None),
        (*start, "unknown_tool", False, "unknown_tool", None),
    ]


@both_protocols
async def test_search_is_paid_by_the_access_token_of_the_request(
    test_database_session: AsyncSession, mode: str
) -> None:
    allure.dynamic.story("RAG §6.3: tokens")
    authority = build_authority(display_name="Jobcenter", is_active=True)
    await add_and_flush(test_database_session, authority)
    authority_id = str(authority.id)
    await save_searchable_source(
        test_database_session, authority.id, [(GOOD_CONTENT, 0.0)]
    )
    tokens = [await save_access_token(test_database_session) for _ in range(2)]

    async with run_mcp_http_test(
        test_database_session, build_arrow_provider(0.0)
    ) as test:
        for access_token in tokens:
            async with test.connect(access_token, mode) as client:
                result = await client.call_tool(
                    "search_official_sources",
                    {"authority_id": authority_id, "query": "Frist"},
                )
                assert result.is_error is not True

    usages = await test_database_session.scalars(
        select(TokenUsage).order_by(TokenUsage.created_at)
    )
    assert [usage.mcp_access_token_id for usage in usages] == [
        access_token.id for access_token in tokens
    ]


async def test_result_arrives_when_its_row_cannot_be_saved(
    test_database_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(ROW_STORY)
    access_token = await save_access_token(test_database_session)

    async def fail(*_arguments: object, **_options: object) -> None:
        raise RuntimeError(SECRET_TEXT)

    monkeypatch.setattr(
        "app.features.transactions.mcp_tool_call_recorder.record_llm_tool_call", fail
    )

    async with (
        run_mcp_http_test(test_database_session) as test,
        test.connect(access_token) as client,
    ):
        with caplog.at_level(logging.DEBUG, logger="app"):
            result = await client.call_tool("list_authorities", {})

    assert read_result(result) == {"authorities": []}
    [record] = [record for record in caplog.records if record.levelno >= logging.ERROR]
    values = vars(record)
    assert values.get("tool_name") == "list_authorities"
    assert values.get("caller_type") == "mcp_http"
    assert values.get("error_type") == "RuntimeError"
    assert SECRET_TEXT not in repr(values)
    assert await count_rows(test_database_session, LlmToolCall) == 0


async def test_http_call_without_a_token_id_never_counts_as_local(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("SECURITY §10a.2")
    received_calls: list[ReceivedCall] = []
    use_only_these_tools(
        monkeypatch, create_look_up_topic_tool(received_calls=received_calls)
    )
    recorder = ToolCallRecorderInMemory()
    # The functions of the endpoint, but no request that it has checked.
    server = build_mcp_server(
        create_server_parts(tool_call_recorder=recorder),
        read_access_token_id=http_endpoint._read_access_token_id,
    )

    result = await call_tool_once(server, "look_up_topic", {"topic": "Frist"})

    assert read_error_code(result) == "internal_error"
    assert received_calls == []
    assert recorder.calls == []


@both_protocol_headers
@pytest.mark.parametrize("message_count", [0, 1, 2])
async def test_list_of_messages_is_refused_and_nothing_runs(
    test_database_session: AsyncSession,
    protocol_header: dict[str, str],
    message_count: int,
) -> None:
    allure.dynamic.story(API_STORY)
    access_token = await save_access_token(test_database_session)
    call = build_message("tools/call", {"name": "list_authorities", "arguments": {}})

    async with run_mcp_http_test(test_database_session) as test:
        response = await test.post(
            access_token.header | protocol_header, [call] * message_count
        )
        single_response = await test.post(access_token.header, call)

    assert response.status_code == 400
    assert "result" not in response.text
    # Only the single call has run.
    assert single_response.status_code == 200
    assert len(await _read_rows(test_database_session)) == 1


@both_protocol_headers
@pytest.mark.parametrize("method", ["subscriptions/listen", "resources/subscribe"])
async def test_no_request_can_stay_open(
    test_database_session: AsyncSession, protocol_header: dict[str, str], method: str
) -> None:
    allure.dynamic.story(API_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test, asyncio.timeout(5):
        response = await test.post(
            access_token.header
            | protocol_header
            # A real client also accepts a stream. We must give none.
            | {"Mcp-Method": method, "Accept": "application/json, text/event-stream"},
            build_message(
                method,
                {
                    "uri": AUTHORITY_CATALOG_URI,
                    "notifications": {"toolsListChanged": True},
                    # The new protocol has no handshake, so each message says it.
                    "_meta": {
                        "io.modelcontextprotocol/protocolVersion": NEW_PROTOCOL,
                        "io.modelcontextprotocol/clientCapabilities": {},
                    },
                },
            ),
        )

    assert response.headers.get("content-type", "").startswith("application/json")
    # The server does not know the method. So it is no other refusal.
    assert response.json().get("error", {}).get("code") == METHOD_NOT_FOUND


@both_protocols
async def test_answer_is_plain_json_without_a_session(
    test_database_session: AsyncSession, mode: str
) -> None:
    allure.dynamic.story(API_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        response = await test.post(access_token.header)
        async with test.connect(access_token, mode) as client:
            result = await client.get_prompt(
                TOPIC_PROMPT_NAME, {"authority_name": "Jobcenter", "topic": "Frist"}
            )

    assert response.headers.get("content-type") == "application/json"
    assert "mcp-session-id" not in response.headers
    assert response.headers.get("cache-control") == "no-store"
    assert len(response.json()["result"]["tools"]) == 3
    assert isinstance(result.messages[0].content, TextContent)


def _build_body(size: int) -> bytes:
    message = json.dumps(build_message("tools/list")).encode()
    # Spaces after the object are still good JSON.
    return message + b" " * (size - len(message))


async def _send_in_parts(body: bytes) -> AsyncIterator[bytes]:
    for start in range(0, len(body), 10_000):
        yield body[start : start + 10_000]


@pytest.mark.parametrize("is_sent_in_parts", [False, True])
@pytest.mark.parametrize(
    ("size", "expected_status"), [(BODY_LIMIT, 200), (BODY_LIMIT + 1, 413)]
)
async def test_body_limit_is_64_kilobytes(
    test_database_session: AsyncSession,
    size: int,
    expected_status: int,
    is_sent_in_parts: bool,
) -> None:
    allure.dynamic.story(API_STORY)
    access_token = await save_access_token(test_database_session)
    body = _build_body(size)

    async with run_mcp_http_test(test_database_session) as test:
        response = await test.http_client.post(
            "/mcp",
            # Without a `Content-Length` when it is sent in parts.
            content=_send_in_parts(body) if is_sent_in_parts else body,
            headers=access_token.header
            | {"Accept": "application/json", "Content-Type": "application/json"},
        )

    assert response.status_code == expected_status
    if expected_status == 413:
        assert response.json().get("code") == "request_too_large"
        assert response.headers.get("content-type") == "application/problem+json"


async def _send_parts_and_count(sent: list[int]) -> AsyncIterator[bytes]:
    for _ in range(100):
        sent.append(10_000)
        yield b" " * 10_000


@pytest.mark.parametrize(
    ("extra_header", "expected_part_count"),
    [({}, 7), ({"Content-Length": "999999"}, 0)],
)
async def test_too_large_body_is_not_read_to_the_end(
    test_database_session: AsyncSession,
    extra_header: dict[str, str],
    expected_part_count: int,
) -> None:
    allure.dynamic.story(API_STORY)
    access_token = await save_access_token(test_database_session)
    sent: list[int] = []

    async with run_mcp_http_test(test_database_session) as test:
        response = await test.http_client.post(
            "/mcp",
            content=_send_parts_and_count(sent),
            headers=access_token.header | extra_header,
        )

    assert response.status_code == 413
    assert len(sent) == expected_part_count


async def test_slow_body_is_refused_and_holds_no_place(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("SECURITY §11")
    access_token = await save_access_token(test_database_session)

    async def send_slowly() -> AsyncIterator[bytes]:
        yield b"{"
        await asyncio.sleep(30)

    async def send() -> httpx.Response:
        return await test.http_client.post(
            "/mcp", content=send_slowly(), headers=access_token.header
        )

    async with run_mcp_http_test(test_database_session) as test:
        test.application.state.mcp_http_endpoint.body_wait_seconds = 0.2
        # More than the four places of one token.
        responses = await asyncio.gather(*(send() for _ in range(6)))

    assert [response.status_code for response in responses] == [400] * 6
    assert {response.json().get("code") for response in responses} == {
        "request_timeout"
    }


@pytest.mark.parametrize("body", [b"", b"{", b"\xff", b"null", b'"text"', b"{}"])
async def test_broken_body_is_not_repeated_in_a_log_line(
    test_database_session: AsyncSession, caplog: pytest.LogCaptureFixture, body: bytes
) -> None:
    allure.dynamic.story(PRIVACY_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        with caplog.at_level(logging.DEBUG, logger="app"):
            response = await test.http_client.post(
                "/mcp",
                content=body,
                headers=access_token.header
                | {"Accept": "application/json", "Content-Type": "application/json"},
            )

    assert response.status_code == 400
    assert [record for record in caplog.records if record.name.startswith("app")] == []


async def test_failed_sdk_gives_a_general_error_without_its_text(
    test_database_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(PRIVACY_STORY)
    access_token = await save_access_token(test_database_session)

    async def fail(*_arguments: object) -> None:
        raise RuntimeError(SECRET_TEXT)

    async with run_mcp_http_test(test_database_session) as test:
        monkeypatch.setattr(StreamableHTTPSessionManager, "handle_request", fail)
        with caplog.at_level(logging.DEBUG, logger="app"):
            response = await test.post(access_token.header)

    assert response.status_code == 500
    assert response.json().get("code") == "internal_error"
    assert SECRET_TEXT not in response.text
    assert SECRET_TEXT not in repr([vars(record) for record in caplog.records])


async def test_every_host_name_is_accepted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("SECURITY §10a.2")
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        response = await test.post(access_token.header | {"Host": "api.example.test"})

    assert response.status_code == 200


async def test_sdk_refuses_an_origin_when_our_own_check_is_missing(
    test_database_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("SECURITY §10a.2")
    access_token = await save_access_token(test_database_session)

    async def let_everything_pass(
        middleware: McpBrowserBlockMiddleware, scope: Any, receive: Any, send: Any
    ) -> None:
        await middleware.app(scope, receive, send)

    monkeypatch.setattr(McpBrowserBlockMiddleware, "__call__", let_everything_pass)

    async with run_mcp_http_test(test_database_session) as test:
        response = await test.post(
            access_token.header | {"Origin": "https://stranger.example"}
        )

    # The answer of the SDK is plain text, so it is not our own one.
    assert response.status_code == 403
    assert "browser_origin_not_allowed" not in response.text


async def test_app_can_be_started_again_after_a_stop(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(HTTP_STORY)
    access_token = await save_access_token(test_database_session)
    counter_store = InMemoryRateLimitCounterStore()
    clock = ManualClock(NOW)
    application = create_mcp_application(
        test_database_session, clock=clock, counter_store=counter_store
    )
    statuses: list[int] = []

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application, raise_app_exceptions=False),
        base_url="http://test",
    ) as http_client:
        test = McpHttpTest(
            application=application,
            http_client=http_client,
            counter_store=counter_store,
            clock=clock,
        )
        for _ in range(2):
            async with application.router.lifespan_context(application):
                statuses.append((await test.post(access_token.header)).status_code)
            # Stopped: only `/mcp` has an error, the rest of the app works.
            statuses.append((await test.post(access_token.header)).status_code)
            statuses.append((await http_client.get("/health")).status_code)

    assert statuses == [200, 500, 200] * 2


async def test_endpoint_is_not_in_the_api_description(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(API_STORY)

    async with run_mcp_http_test(test_database_session) as test:
        paths = test.application.openapi()["paths"]

    assert "/health" in paths
    assert [path for path in paths if "/mcp" in path and "admin" not in path] == []
