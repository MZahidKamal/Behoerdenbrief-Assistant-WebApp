"""Helpers for the tests of the MCP server.

The client of the SDK talks to our server in memory. It uses the same messages
as over a real connection, so a test sees what a real client sees.
"""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from mcp.client import Client
from mcp.server.lowlevel import Server
from mcp_types import CallToolResult, TextContent
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.features.transactions.mcp_tool_call_recorder import (
    TransactionMcpToolCallRecorder,
)
from app.integrations.embeddings.base import EmbeddingProvider
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm.tools import (
    AnyToolDefinition,
    ToolDefinition,
    ToolErrorCode,
    ToolExposure,
    ToolInput,
    ToolOutput,
    ToolResources,
    ToolScope,
)
from app.mcp_server.server import build_mcp_server
from app.mcp_server.tool_calls import McpServerParts, McpToolCallRecorder
from app.tool_registry import ToolRegistry
from tests.support.dummy_tools import (
    DummyToolOutput,
    LookUpTopicToolInput,
    create_look_up_topic_tool,
)
from tests.support.fixed_clock import FixedClock
from tests.support.knowledge_search import (
    DEFAULT_SEARCH_RULES,
    SEARCH_TIME,
    get_session_factory,
)

# With and without the handshake `initialize` (MEMORY K-24).
OLD_PROTOCOL = "legacy"
NEW_PROTOCOL = "2026-07-28"

INVENTED_PROMPT_TEMPLATE = "Authority: {authority_name}. Topic: {topic}."


@dataclass(frozen=True, kw_only=True)
class RecordedToolCall:
    """One row that the server wanted to save.

    Attributes:
        mcp_access_token_id: The access token, or `None`.
        tool_name: Our name of the tool, or `None`.
        error_code: Why there was no result, or `None`.
        duration_milliseconds: How long the tool worked.
    """

    mcp_access_token_id: UUID | None
    tool_name: str | None
    error_code: ToolErrorCode | None
    duration_milliseconds: int


class ToolCallRecorderInMemory:
    """Keeps the rows in a list, for a server without a database.

    Attributes:
        calls: All saved calls in their order.
    """

    def __init__(self) -> None:
        self.calls: list[RecordedToolCall] = []

    async def record_tool_call(
        self,
        *,
        mcp_access_token_id: UUID | None,
        tool_name: str | None,
        error_code: ToolErrorCode | None,
        duration_milliseconds: int,
    ) -> None:
        """Keep one call.

        Args:
            mcp_access_token_id: The access token, or `None`.
            tool_name: Our name of the tool, or `None`.
            error_code: Why there was no result, or `None`.
            duration_milliseconds: How long the tool worked.
        """
        self.calls.append(
            RecordedToolCall(
                mcp_access_token_id=mcp_access_token_id,
                tool_name=tool_name,
                error_code=error_code,
                duration_milliseconds=duration_milliseconds,
            )
        )


def create_server_parts(
    session: AsyncSession | None = None,
    provider: EmbeddingProvider | None = None,
    *,
    now: datetime = SEARCH_TIME,
    topic_prompt_template: str = INVENTED_PROMPT_TEMPLATE,
    tool_call_recorder: McpToolCallRecorder | None = None,
) -> McpServerParts:
    """Create the parts of a server, always with a fake provider.

    Args:
        session: A session of the test, whose database the server uses; `None`
            for a server without a database.
        provider: Gives the vectors; `None` for the plain fake.
        now: The time of the server.
        topic_prompt_template: The text of the prompt file.
        tool_call_recorder: Saves the tool calls; `None` for the real one with
            a database, and for one in memory without.

    Returns:
        The parts with the current model of `save_searchable_source`.
    """
    model_provider = provider or FakeEmbeddingProvider()
    session_factory: async_sessionmaker[AsyncSession] = (
        async_sessionmaker() if session is None else get_session_factory(session)
    )
    default_recorder: McpToolCallRecorder = (
        ToolCallRecorderInMemory()
        if session is None
        else TransactionMcpToolCallRecorder(session_factory=session_factory)
    )
    return McpServerParts(
        session_factory=session_factory,
        tool_call_recorder=tool_call_recorder or default_recorder,
        clock=FixedClock(now.astimezone(UTC)),
        build_embedding_model=lambda: EmbeddingModel(
            provider=model_provider, provider_name="fake", model_name="search-model"
        ),
        search_rules=DEFAULT_SEARCH_RULES,
        search_results_limit=4,
        topic_prompt_template=topic_prompt_template,
    )


def create_test_server(
    parts: McpServerParts, *, mcp_access_token_id: UUID | None = None
) -> Server[Any]:
    """Build the server as a caller of the app does.

    Args:
        parts: With what the tools work.
        mcp_access_token_id: The access token of every call.

    Returns:
        The server.
    """
    return build_mcp_server(parts, read_access_token_id=lambda _: mcp_access_token_id)


def create_public_tool(
    handler: Callable[
        [LookUpTopicToolInput, ToolScope, ToolResources], Awaitable[ToolOutput]
    ],
) -> ToolDefinition[LookUpTopicToolInput]:
    """Create the public dummy tool with a handler of the test.

    Args:
        handler: The work of the tool.

    Returns:
        A definition with the name `look_up_topic`.
    """

    # A tool and its handler must have the same name.
    async def look_up_topic(
        tool_input: LookUpTopicToolInput, scope: ToolScope, resources: ToolResources
    ) -> ToolOutput:
        return await handler(tool_input, scope, resources)

    return replace(create_look_up_topic_tool(), handler=look_up_topic)


class LookUpOfficeToolInput(ToolInput):
    """The input of the second public dummy tool. It has no field."""


def create_look_up_office_tool() -> ToolDefinition[LookUpOfficeToolInput]:
    """Create a second public dummy tool. It needs no authority.

    Returns:
        A definition with the name `look_up_office`.
    """

    async def look_up_office(
        _tool_input: LookUpOfficeToolInput,
        _scope: ToolScope,
        _resources: ToolResources,
    ) -> ToolOutput:
        return DummyToolOutput(text="Invented office")

    return ToolDefinition(
        name="look_up_office",
        description="Look up an invented office.",
        input_class=LookUpOfficeToolInput,
        exposure=ToolExposure.PUBLIC,
        needs_authority=False,
        runs_again_when_repeated=False,
        handler=look_up_office,
    )


def use_only_these_tools(
    monkeypatch: pytest.MonkeyPatch, *tools: AnyToolDefinition
) -> None:
    """Let the server take its tools from a registry with invented tools.

    Args:
        monkeypatch: Restores the real registry after the test.
        *tools: All tools of the registry.
    """
    monkeypatch.setattr(
        "app.mcp_server.server.tool_registry",
        ToolRegistry(tools=tools, tool_names_by_step={}),
    )


def read_result(result: CallToolResult) -> dict[str, Any]:
    """Read the JSON text of a tool result.

    Args:
        result: The answer to a tool call.

    Returns:
        The output of the tool, or the object with the `error_code`.
    """
    [content] = result.content
    assert isinstance(content, TextContent)
    values: dict[str, Any] = json.loads(content.text)
    return values


async def call_tool_once(
    server: Server[Any],
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    *,
    mode: str = NEW_PROTOCOL,
) -> CallToolResult:
    """Connect a new client and call one tool.

    Args:
        server: The server.
        tool_name: The name of the tool.
        arguments: The input.
        mode: The generation of the protocol.

    Returns:
        The answer to the call.
    """
    async with Client(server, mode=mode) as client:
        return await client.call_tool(tool_name, arguments)


def read_error_code(result: CallToolResult) -> object:
    """Read the error code of a result that must be an error.

    Args:
        result: The answer to a tool call.

    Returns:
        The code. The result has nothing else.
    """
    assert result.is_error is True
    values = read_result(result)
    assert list(values) == ["error_code"]
    return values["error_code"]
