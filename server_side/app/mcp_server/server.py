"""The MCP server: the public tools, the authority catalog and one prompt.

An outside AI client reaches here only public official information, never a
user, a letter, a chat or a reply (SECURITY §10a.2, PRD MC-04).

It uses the low-level `Server` of the SDK and not its `MCPServer`. That one
builds the schema of a tool from a Python function and checks the input by
itself, and its error text repeats what the client has sent (MEMORY D-275).
"""

import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from typing import Any, Final
from uuid import UUID

from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from mcp.shared.exceptions import MCPError
from mcp_types import (
    INTERNAL_ERROR,
    INVALID_PARAMS,
    CallToolRequestParams,
    CallToolResult,
    GetPromptRequestParams,
    GetPromptResult,
    ListPromptsResult,
    ListResourcesResult,
    ListToolsResult,
    PaginatedRequestParams,
    Prompt,
    PromptArgument,
    PromptMessage,
    ReadResourceRequestParams,
    ReadResourceResult,
    Resource,
    TextContent,
    TextResourceContents,
    Tool,
)

from app.core.exceptions import CommonErrorCode
from app.integrations.llm.tools import StepTools
from app.mcp_server.authority_catalog import (
    AUTHORITY_CATALOG_URI,
    read_authority_catalog,
)
from app.mcp_server.call_work import CallWork, CallWorkStoppedError
from app.mcp_server.tool_calls import (
    McpServerParts,
    build_error_result,
    build_shown_input_schema,
    call_public_tool,
)
from app.mcp_server.topic_prompt import (
    TOPIC_PROMPT_NAME,
    TopicPromptArgumentsInvalidError,
    build_topic_prompt,
)
from app.tool_registry import tool_registry

logger = logging.getLogger(__name__)

MCP_SERVER_NAME: Final = "behoerdenbrief-assistant"
MCP_SERVER_VERSION: Final = "1"

_JSON_MIME_TYPE: Final = "application/json"

type McpRequestContext = ServerRequestContext[Any, Any]


def _start_own_call_work(_context: McpRequestContext) -> CallWork:
    return CallWork()


def build_mcp_server(
    parts: McpServerParts,
    *,
    read_access_token_id: Callable[[McpRequestContext], UUID | None],
    get_call_work: Callable[[McpRequestContext], CallWork] = _start_own_call_work,
) -> Server[Any]:
    """Build the MCP server. The same one works over stdio and over HTTP.

    Args:
        parts: With what the tools work.
        read_access_token_id: Tells for each call which access token pays for
            it. Only the caller knows this, so nothing here guesses it: `None`
            is the local command, which has no access token.
        get_call_work: Gives the object that runs the work of a call. The HTTP
            endpoint gives its own one, so it can stop the work at the time
            limit. Without it, only the client can cancel a call.

    Returns:
        The server. It is connected to nothing yet.
    """
    # The only list of tools: the mark of each tool decides (SECURITY §10a.2).
    public_tools = StepTools(tools=tool_registry.get_public_tools())

    async def list_tools(
        _context: McpRequestContext, _params: PaginatedRequestParams | None
    ) -> ListToolsResult:
        return ListToolsResult(
            tools=[
                Tool(
                    name=tool.name,
                    description=tool.description,
                    input_schema=build_shown_input_schema(tool),
                )
                for tool in public_tools.tools
            ]
        )

    async def call_tool(
        context: McpRequestContext, params: CallToolRequestParams
    ) -> CallToolResult:
        try:
            return await get_call_work(context).run(
                call_public_tool(
                    # `None` for an unknown tool. Its name comes from the
                    # client, so nothing repeats it.
                    public_tools.find_tool(params.name),
                    params.arguments or {},
                    parts=parts,
                    read_access_token_id=lambda: read_access_token_id(context),
                )
            )
        except CallWorkStoppedError:
            return build_error_result(CommonErrorCode.INTERNAL_ERROR)

    async def list_resources(
        _context: McpRequestContext, _params: PaginatedRequestParams | None
    ) -> ListResourcesResult:
        return ListResourcesResult(
            resources=[
                Resource(
                    uri=AUTHORITY_CATALOG_URI,
                    name="authority_catalog",
                    title="Authority catalog",
                    description=(
                        "All German authorities that this server supports, each with "
                        "its official sources: title, address and the date of the "
                        "last indexing."
                    ),
                    mime_type=_JSON_MIME_TYPE,
                )
            ]
        )

    async def read_resource(
        context: McpRequestContext, params: ReadResourceRequestParams
    ) -> ReadResourceResult:
        if str(params.uri) != AUTHORITY_CATALOG_URI:
            raise MCPError(code=INVALID_PARAMS, message="Unknown resource.")
        catalog_text: str | None = None
        with suppress(CallWorkStoppedError):
            catalog_text = await get_call_work(context).run(
                _read_catalog_or_nothing(parts)
            )
        if catalog_text is None:
            raise MCPError(
                code=INTERNAL_ERROR, message="The resource could not be read."
            )
        return ReadResourceResult(
            contents=[
                TextResourceContents(
                    uri=AUTHORITY_CATALOG_URI,
                    mime_type=_JSON_MIME_TYPE,
                    text=catalog_text,
                )
            ]
        )

    async def list_prompts(
        _context: McpRequestContext, _params: PaginatedRequestParams | None
    ) -> ListPromptsResult:
        return ListPromptsResult(
            prompts=[
                Prompt(
                    name=TOPIC_PROMPT_NAME,
                    title="Explain an official topic in simple Bengali",
                    description=(
                        "Explain a topic of a German authority in simple Bengali, "
                        "with the addresses of the official sources."
                    ),
                    arguments=[
                        PromptArgument(
                            name="authority_name",
                            description="The name of the authority.",
                            required=True,
                        ),
                        PromptArgument(
                            name="topic",
                            description="What to explain, without personal data.",
                            required=True,
                        ),
                    ],
                )
            ]
        )

    async def get_prompt(
        _context: McpRequestContext, params: GetPromptRequestParams
    ) -> GetPromptResult:
        if params.name != TOPIC_PROMPT_NAME:
            raise MCPError(code=INVALID_PARAMS, message="Unknown prompt.")
        try:
            prompt_text = build_topic_prompt(
                parts.topic_prompt_template, params.arguments or {}
            )
        except TopicPromptArgumentsInvalidError as error:
            # This text is fixed and has nothing from the client.
            raise MCPError(code=INVALID_PARAMS, message=str(error)) from None
        except Exception as error:
            # Here and not in the SDK: it would log the text of the error.
            logger.error(
                "The prompt of the MCP server could not be built",
                extra={"error_type": type(error).__name__},
            )
            raise MCPError(
                code=INTERNAL_ERROR, message="The prompt could not be built."
            ) from None
        return GetPromptResult(
            messages=[
                PromptMessage(
                    role="user", content=TextContent(type="text", text=prompt_text)
                )
            ]
        )

    server: Server[Any] = Server(
        MCP_SERVER_NAME,
        version=MCP_SERVER_VERSION,
        title="Behördenbrief Assistant",
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        on_list_resources=list_resources,
        on_read_resource=read_resource,
        on_list_prompts=list_prompts,
        on_get_prompt=get_prompt,
    )
    # Only the tracing of the SDK is in this list. A span can hold a name from
    # the client and the text of an error (SECURITY §15).
    server.middleware.clear()
    return server


async def _read_catalog_or_nothing(parts: McpServerParts) -> str | None:
    # `None` after an unexpected error. The SDK would log its text.
    try:
        return await read_authority_catalog(
            parts.session_factory,
            embedding_model_name=parts.build_embedding_model().full_name,
            now=parts.clock.now(),
        )
    except asyncio.CancelledError:
        logger.warning("Reading the authority catalog of the MCP server was stopped")
        raise
    except Exception as error:
        logger.error(
            "The authority catalog of the MCP server could not be read",
            extra={"error_type": type(error).__name__},
        )
        return None
