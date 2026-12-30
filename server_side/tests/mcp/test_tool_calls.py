"""MCP tests: which tools a client sees and how a call runs (SECURITY §10a.2).

Most tests use invented tools, so the marks of a tool decide and no name does.
No test here needs a database.
"""

import asyncio
import logging
from dataclasses import replace
from typing import Any
from uuid import UUID, uuid4

import allure
import anyio
import pytest
from mcp.client import Client
from mcp.shared.exceptions import MCPError
from mcp_types import INTERNAL_ERROR, INVALID_PARAMS
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.integrations.llm.tools import (
    McpTokenPayer,
    ToolErrorCode,
    ToolOutput,
    ToolResources,
    ToolScope,
)
from app.mcp_server.call_work import CallWork, CallWorkStoppedError
from tests.support.dummy_tools import (
    INVENTED_AUTHORITY_ID,
    DummyToolOutput,
    LookUpTopicToolInput,
    ReceivedCall,
    create_look_up_topic_tool,
    create_read_own_note_tool,
)
from tests.support.mcp_server import (
    NEW_PROTOCOL,
    OLD_PROTOCOL,
    ToolCallRecorderInMemory,
    call_tool_once,
    create_look_up_office_tool,
    create_public_tool,
    create_server_parts,
    create_test_server,
    read_error_code,
    read_result,
    use_only_these_tools,
)

pytestmark = [allure.feature("mcp_server")]

EXPOSURE_STORY = "SECURITY §10a.2"
PRIVACY_STORY = "SECURITY §15"
OFFER_STORY = "MC-01"

SECRET_TEXT = "Geheimwort-4711"  # noqa: S105  (invented)
INVENTED_ACCESS_TOKEN_ID = UUID("5b0f6c1e-4d2a-4c59-9f3e-2a7d1c8e6b40")

both_protocols = pytest.mark.parametrize("mode", [OLD_PROTOCOL, NEW_PROTOCOL])


class RecordingSession(AsyncSession):
    """A session that writes down when it is closed."""

    closed_sessions: list[AsyncSession]

    async def close(self) -> None:
        """Close the session and write it down."""
        self.closed_sessions.append(self)
        await super().close()


def _create_recording_factory() -> tuple[
    async_sessionmaker[AsyncSession], list[AsyncSession]
]:
    closed_sessions: list[AsyncSession] = []
    session_class = type(
        "SessionOfThisTest", (RecordingSession,), {"closed_sessions": closed_sessions}
    )
    return async_sessionmaker(class_=session_class), closed_sessions


def _assert_only_name_and_class_are_logged(
    caplog: pytest.LogCaptureFixture, error_class_name: str
) -> None:
    [record] = [record for record in caplog.records if record.levelno >= logging.ERROR]
    values = vars(record)
    assert values.get("tool_name") == "look_up_topic"
    assert values.get("error_type") == error_class_name
    assert record.exc_info is None
    for any_record in caplog.records:
        assert SECRET_TEXT not in repr(vars(any_record))
    assert SECRET_TEXT not in caplog.text


@both_protocols
async def test_client_sees_exactly_the_offered_parts(mode: str) -> None:
    allure.dynamic.story(OFFER_STORY)
    server = create_test_server(create_server_parts())

    async with Client(server, mode=mode) as client:
        tools = (await client.list_tools()).tools
        resources = (await client.list_resources()).resources
        prompts = (await client.list_prompts()).prompts

    assert {tool.name for tool in tools} == {
        "list_authorities",
        "get_authority_details",
        "search_official_sources",
    }
    assert [str(resource.uri) for resource in resources] == [
        "behoerdenbrief://authority-catalog"
    ]
    assert [prompt.name for prompt in prompts] == ["explain_official_topic"]
    assert [
        (argument.name, argument.required) for argument in prompts[0].arguments or []
    ] == [("authority_name", True), ("topic", True)]


async def test_every_public_tool_and_no_user_scoped_tool_is_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(EXPOSURE_STORY)
    use_only_these_tools(
        monkeypatch,
        create_look_up_topic_tool(),
        create_read_own_note_tool(),
        create_look_up_office_tool(),
    )

    async with Client(create_test_server(create_server_parts())) as client:
        tools = (await client.list_tools()).tools

    assert [tool.name for tool in tools] == ["look_up_topic", "look_up_office"]


async def test_user_scoped_tool_cannot_be_called(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(EXPOSURE_STORY)
    received_calls: list[ReceivedCall] = []
    use_only_these_tools(monkeypatch, create_read_own_note_tool(received_calls))

    result = await call_tool_once(
        create_test_server(create_server_parts()), "read_own_note", {}
    )

    assert read_error_code(result) == "unknown_tool"
    assert received_calls == []


async def test_unknown_tool_name_is_not_repeated() -> None:
    allure.dynamic.story(PRIVACY_STORY)

    result = await call_tool_once(
        create_test_server(create_server_parts()), SECRET_TEXT, {}
    )

    assert read_error_code(result) == "unknown_tool"
    assert SECRET_TEXT not in result.model_dump_json()


async def test_shown_schema_is_ours_plus_the_authority(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(EXPOSURE_STORY)
    with_authority = create_look_up_topic_tool(needs_authority=True)
    use_only_these_tools(monkeypatch, with_authority, create_look_up_office_tool())

    async with Client(create_test_server(create_server_parts())) as client:
        first_tool, second_tool = (await client.list_tools()).tools

    topic_schema = {"type": "string", "maxLength": 100}
    first_properties: dict[str, Any] = first_tool.input_schema["properties"]
    assert list(first_properties) == ["authority_id", "topic"]
    assert first_properties["authority_id"].get("format") == "uuid"
    assert first_tool.input_schema["required"] == ["authority_id", "topic"]
    assert first_properties["topic"].items() >= topic_schema.items()
    assert second_tool.input_schema.get("properties") == {}


async def test_call_has_the_authority_and_no_user_or_letter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(EXPOSURE_STORY)
    received_calls: list[ReceivedCall] = []
    use_only_these_tools(
        monkeypatch,
        create_look_up_topic_tool(received_calls=received_calls, needs_authority=True),
    )
    access_token_id = uuid4()
    server = create_test_server(
        create_server_parts(), mcp_access_token_id=access_token_id
    )

    result = await call_tool_once(
        server,
        "look_up_topic",
        {"authority_id": str(INVENTED_AUTHORITY_ID), "topic": "Frist"},
    )

    assert result.is_error is not True
    assert read_result(result) == {"text": "Invented rule"}
    [(tool_input, scope, resources)] = received_calls
    assert tool_input.model_dump() == {"topic": "Frist"}
    assert scope == ToolScope(
        user_id=None,
        letter_id=None,
        authority_id=INVENTED_AUTHORITY_ID,
        token_payer=McpTokenPayer(mcp_access_token_id=access_token_id),
    )
    assert resources.encryption_keys is None
    assert resources.reply_preview_holder is None


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param({"topic": "Frist"}, id="authority_is_missing"),
        pytest.param(
            {"topic": "Frist", "authority_id": SECRET_TEXT}, id="authority_is_no_uuid"
        ),
        pytest.param({"topic": "Frist", "authority_id": None}, id="authority_is_empty"),
        pytest.param(
            {"authority_id": str(INVENTED_AUTHORITY_ID)}, id="topic_is_missing"
        ),
        pytest.param(
            {"authority_id": str(INVENTED_AUTHORITY_ID), "topic": SECRET_TEXT * 10},
            id="topic_is_too_long",
        ),
        pytest.param(
            {
                "authority_id": str(INVENTED_AUTHORITY_ID),
                "topic": "Frist",
                "user_id": SECRET_TEXT,
            },
            id="unknown_field",
        ),
    ],
)
async def test_wrong_input_gives_only_the_error_code(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    arguments: dict[str, Any],
) -> None:
    allure.dynamic.story(PRIVACY_STORY)
    received_calls: list[ReceivedCall] = []
    use_only_these_tools(
        monkeypatch,
        create_look_up_topic_tool(received_calls=received_calls, needs_authority=True),
    )

    with caplog.at_level(logging.DEBUG, logger="app"):
        result = await call_tool_once(
            create_test_server(create_server_parts()), "look_up_topic", arguments
        )

    assert read_error_code(result) == "invalid_tool_input"
    assert received_calls == []
    assert SECRET_TEXT not in result.model_dump_json()
    assert SECRET_TEXT not in caplog.text


async def test_tool_that_finds_nothing_gives_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("RAG §7.10")
    use_only_these_tools(
        monkeypatch, create_look_up_topic_tool(output=ToolErrorCode.NOT_FOUND)
    )

    result = await call_tool_once(
        create_test_server(create_server_parts()), "look_up_topic", {"topic": "Frist"}
    )

    assert read_error_code(result) == "not_found"


@both_protocols
async def test_text_of_an_unexpected_error_stays_inside(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, mode: str
) -> None:
    allure.dynamic.story(PRIVACY_STORY)
    use_only_these_tools(
        monkeypatch, create_look_up_topic_tool(error=RuntimeError(SECRET_TEXT))
    )

    with caplog.at_level(logging.DEBUG, logger="app"):
        result = await call_tool_once(
            create_test_server(create_server_parts()),
            "look_up_topic",
            {"topic": "Frist"},
            mode=mode,
        )

    assert read_error_code(result) == "internal_error"
    assert SECRET_TEXT not in result.model_dump_json()
    _assert_only_name_and_class_are_logged(caplog, "RuntimeError")


async def test_parallel_calls_have_sessions_of_their_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.12")
    both_calls_run = asyncio.Barrier(2)
    seen_sessions: list[AsyncSession] = []

    async def wait_for_the_other_call(
        _tool_input: LookUpTopicToolInput, _scope: ToolScope, resources: ToolResources
    ) -> ToolOutput:
        seen_sessions.append(resources.database_session)
        async with asyncio.timeout(5):
            await both_calls_run.wait()
        return DummyToolOutput(text="done")

    use_only_these_tools(monkeypatch, create_public_tool(wait_for_the_other_call))
    session_factory, closed_sessions = _create_recording_factory()
    parts = replace(create_server_parts(), session_factory=session_factory)

    async with Client(create_test_server(parts)) as client:
        results = await asyncio.gather(
            client.call_tool("look_up_topic", {"topic": "Frist"}),
            client.call_tool("look_up_topic", {"topic": "Antrag"}),
        )

    assert [read_result(result) for result in results] == [{"text": "done"}] * 2
    assert len({id(session) for session in seen_sessions}) == 2
    assert {id(session) for session in closed_sessions} == {
        id(session) for session in seen_sessions
    }


async def test_session_is_closed_after_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.12")
    received_calls: list[ReceivedCall] = []
    use_only_these_tools(
        monkeypatch,
        create_look_up_topic_tool(
            error=RuntimeError("invented"), received_calls=received_calls
        ),
    )
    session_factory, closed_sessions = _create_recording_factory()
    parts = replace(create_server_parts(), session_factory=session_factory)

    result = await call_tool_once(
        create_test_server(parts), "look_up_topic", {"topic": "Frist"}
    )

    assert read_error_code(result) == "internal_error"
    assert closed_sessions == [received_calls[0][2].database_session]


@both_protocols
async def test_cancelled_call_ends_its_work_and_the_server_goes_on(
    monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.12")
    tool_has_started = asyncio.Event()
    work_has_ended = asyncio.Event()

    async def wait_until_cancelled(
        tool_input: LookUpTopicToolInput, _scope: ToolScope, _resources: ToolResources
    ) -> ToolOutput:
        if tool_input.topic == "short":
            return DummyToolOutput(text="done")
        tool_has_started.set()
        try:
            await asyncio.sleep(30)
        finally:
            # Like saving the paid tokens: it needs more than one step.
            await asyncio.sleep(0.01)
            work_has_ended.set()
        return DummyToolOutput(text="never")

    use_only_these_tools(monkeypatch, create_public_tool(wait_until_cancelled))
    session_factory, closed_sessions = _create_recording_factory()
    parts = replace(create_server_parts(), session_factory=session_factory)

    async with Client(create_test_server(parts), mode=mode) as client:
        call = asyncio.create_task(client.call_tool("look_up_topic", {"topic": "long"}))
        async with asyncio.timeout(5):
            await tool_has_started.wait()
            call.cancel()
            await work_has_ended.wait()
        next_result = await client.call_tool("look_up_topic", {"topic": "short"})

    assert read_result(next_result) == {"text": "done"}
    assert len(closed_sessions) == 2


async def test_cancelled_work_can_still_save_something() -> None:
    allure.dynamic.story("ARCHITECTURE §7.12")
    steps: list[str] = []

    async def work_and_save() -> None:
        try:
            await asyncio.sleep(30)
        finally:
            await asyncio.sleep(0.01)
            steps.append("saved")

    # The SDK cancels a call with such a scope. Every `await` in it fails again.
    with anyio.move_on_after(0.01) as cancel_scope:
        await CallWork().run(work_and_save())

    assert cancel_scope.cancelled_caught is True
    assert steps == ["saved"]


async def test_stopped_work_is_cancelled_only_once() -> None:
    allure.dynamic.story("ARCHITECTURE §7.12")
    steps: list[str] = []
    call_work = CallWork()
    work_has_started = asyncio.Event()
    saving_has_started = asyncio.Event()

    async def work_and_save() -> None:
        try:
            work_has_started.set()
            await asyncio.sleep(30)
        finally:
            saving_has_started.set()
            await asyncio.sleep(0.05)
            steps.append("saved")

    running_work = asyncio.create_task(call_work.run(work_and_save()))
    await work_has_started.wait()
    first_stop = asyncio.create_task(call_work.stop())
    # Two stops directly after each other would be only one cancel for asyncio.
    await saving_has_started.wait()
    await call_work.stop()
    await first_stop
    steps.append("stop has ended")

    with pytest.raises(CallWorkStoppedError):
        await running_work
    assert steps == ["saved", "stop has ended"]


async def test_work_does_not_start_after_a_stop() -> None:
    allure.dynamic.story("ARCHITECTURE §7.12")
    steps: list[str] = []
    call_work = CallWork()

    async def work() -> None:
        steps.append("started")

    await call_work.stop()
    with pytest.raises(CallWorkStoppedError):
        await call_work.run(work())

    assert steps == []


@pytest.mark.parametrize("mcp_access_token_id", [None, INVENTED_ACCESS_TOKEN_ID])
async def test_every_finished_call_is_recorded_once(
    monkeypatch: pytest.MonkeyPatch, mcp_access_token_id: UUID | None
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")
    use_only_these_tools(
        monkeypatch,
        create_look_up_topic_tool(output=ToolErrorCode.NOT_FOUND),
        create_look_up_office_tool(),
    )
    recorder = ToolCallRecorderInMemory()
    server = create_test_server(
        create_server_parts(tool_call_recorder=recorder),
        mcp_access_token_id=mcp_access_token_id,
    )

    await call_tool_once(server, "look_up_office", {})
    await call_tool_once(server, "look_up_topic", {"topic": "Frist"})
    await call_tool_once(server, "look_up_topic", {})
    await call_tool_once(server, SECRET_TEXT, {})

    assert [
        (call.mcp_access_token_id, call.tool_name, call.error_code)
        for call in recorder.calls
    ] == [
        (mcp_access_token_id, "look_up_office", None),
        (mcp_access_token_id, "look_up_topic", ToolErrorCode.NOT_FOUND),
        (mcp_access_token_id, "look_up_topic", ToolErrorCode.INVALID_TOOL_INPUT),
        (mcp_access_token_id, None, ToolErrorCode.UNKNOWN_TOOL),
    ]
    assert all(0 <= call.duration_milliseconds < 5000 for call in recorder.calls)


async def test_unexpected_error_is_not_recorded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")
    use_only_these_tools(
        monkeypatch, create_look_up_topic_tool(error=RuntimeError("invented"))
    )
    recorder = ToolCallRecorderInMemory()
    server = create_test_server(create_server_parts(tool_call_recorder=recorder))

    result = await call_tool_once(server, "look_up_topic", {"topic": "Frist"})

    assert read_error_code(result) == "internal_error"
    assert recorder.calls == []


@both_protocols
async def test_unexpected_error_of_the_prompt_stays_inside(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, mode: str
) -> None:
    allure.dynamic.story(PRIVACY_STORY)

    def fail(_template: str, _arguments: object) -> str:
        raise RuntimeError(SECRET_TEXT)

    monkeypatch.setattr("app.mcp_server.server.build_topic_prompt", fail)
    server = create_test_server(create_server_parts())

    with caplog.at_level(logging.DEBUG, logger="app"):
        async with Client(server, mode=mode) as client:
            with pytest.raises(MCPError) as raised:
                await client.get_prompt("explain_official_topic", {})

    assert (raised.value.error.code, raised.value.error.message) == (
        INTERNAL_ERROR,
        "The prompt could not be built.",
    )
    [record] = [record for record in caplog.records if record.levelno >= logging.ERROR]
    assert vars(record).get("error_type") == "RuntimeError"
    assert record.exc_info is None
    assert SECRET_TEXT not in repr([vars(record) for record in caplog.records])


def test_tracing_of_the_library_is_switched_off() -> None:
    allure.dynamic.story(PRIVACY_STORY)

    server = create_test_server(create_server_parts())

    assert list(server.middleware) == []


@both_protocols
async def test_unknown_resource_and_prompt_are_not_repeated(mode: str) -> None:
    allure.dynamic.story(PRIVACY_STORY)
    server = create_test_server(create_server_parts())

    async with Client(server, mode=mode) as client:
        with pytest.raises(MCPError) as resource_error:
            await client.read_resource(f"behoerdenbrief://{SECRET_TEXT}")
        with pytest.raises(MCPError) as prompt_error:
            await client.get_prompt(SECRET_TEXT, {})

    for error, expected_message in (
        (resource_error.value, "Unknown resource."),
        (prompt_error.value, "Unknown prompt."),
    ):
        assert (error.error.code, error.error.message) == (
            INVALID_PARAMS,
            expected_message,
        )
