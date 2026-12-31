"""Run one tool for an MCP client (ARCHITECTURE §7.12, SECURITY §10a.2).

The tools and their checks are the same as in our own AI steps: `run_tool` runs
every one of them. This module only adds what is special for MCP:

1. A tool that needs an authority gets the parameter `authority_id`, because no
   letter names one here.
2. Each call has a database session of its own.
3. An unexpected error becomes a general error. Its text never reaches the
   client or a log line, because it can repeat what the client has sent.
4. A call that ends with a result or one of our error codes writes one row in
   `llm_tool_calls`. An unexpected error and a stopped call have no code there,
   so they are only a log line (MEMORY D-343).
"""

import asyncio
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial
from typing import Any, Final, Protocol
from uuid import UUID

from mcp_types import CallToolResult, TextContent
from pydantic import Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.database import allow_only_reading
from app.core.date_and_time import Clock, SystemClock
from app.core.exceptions import CommonErrorCode
from app.core.hidden_values_model import HiddenValuesModel
from app.core.search_rules import SearchRules
from app.features.transactions.mcp_tool_call_recorder import (
    TransactionMcpToolCallRecorder,
)
from app.integrations.embeddings.base import EmbeddingProviderUnavailableError
from app.integrations.embeddings.model import EmbeddingModel, build_embedding_model
from app.integrations.llm.answers import build_simple_json_schema
from app.integrations.llm.prompt_files import PromptStep, load_prompt_file
from app.integrations.llm.tools import (
    AnyToolDefinition,
    McpTokenPayer,
    ToolErrorCode,
    ToolResources,
    ToolRunResult,
    ToolScope,
    run_tool,
)

logger = logging.getLogger(__name__)

_AUTHORITY_PARAMETER_NAME: Final = "authority_id"


class McpToolCallRecorder(Protocol):
    """Saves one row for each finished tool call."""

    async def record_tool_call(
        self,
        *,
        mcp_access_token_id: UUID | None,
        tool_name: str | None,
        error_code: ToolErrorCode | None,
        duration_milliseconds: int,
    ) -> None:
        """Save one tool call. A failed save raises nothing.

        Args:
            mcp_access_token_id: The access token; `None` for the local command.
            tool_name: Our own name of the tool; `None` for an unknown tool.
            error_code: Why the tool gave no result, or `None`.
            duration_milliseconds: How long the tool worked.
        """
        ...


@dataclass(frozen=True, kw_only=True, repr=False)
class McpServerParts:
    """With what the MCP server works. `repr` shows no value.

    Attributes:
        session_factory: Opens the sessions. Each call gets its own ones.
        tool_call_recorder: Saves a row for each finished tool call.
        clock: Tells the current time.
        build_embedding_model: Builds the current embedding model.
        search_rules: The numbers of the search in the official sources.
        search_results_limit: How many chunks a search gives at most.
        topic_prompt_template: The text of the prompt file, with placeholders.
    """

    session_factory: async_sessionmaker[AsyncSession]
    tool_call_recorder: McpToolCallRecorder
    clock: Clock
    build_embedding_model: Callable[[], EmbeddingModel]
    search_rules: SearchRules
    search_results_limit: int
    topic_prompt_template: str

    @classmethod
    def from_settings(
        cls, settings: Settings, session_factory: async_sessionmaker[AsyncSession]
    ) -> McpServerParts:
        """Build the real parts. It makes no call and opens no connection.

        Args:
            settings: The app settings.
            session_factory: Opens the sessions.

        Returns:
            The parts.
        """
        return cls(
            session_factory=session_factory,
            tool_call_recorder=TransactionMcpToolCallRecorder(
                session_factory=session_factory
            ),
            clock=SystemClock(),
            build_embedding_model=partial(build_embedding_model, settings),
            search_rules=SearchRules.from_settings(settings),
            search_results_limit=settings.tool_search_results_limit,
            topic_prompt_template=load_prompt_file(
                PromptStep.MCP_EXPLAIN_OFFICIAL_TOPIC,
                settings.prompt_version_mcp_explain_official_topic,
            ).text,
        )


class _AuthorityParameter(HiddenValuesModel):
    authority_id: UUID = Field(
        description="The id of one authority from the result of list_authorities."
    )


def build_shown_input_schema(tool: AnyToolDefinition) -> dict[str, Any]:
    """Build the input schema that an MCP client sees.

    Args:
        tool: A public tool.

    Returns:
        The schema of our own input class. A tool that needs an authority also
        has the parameter `authority_id`.
    """
    schema: dict[str, Any] = build_simple_json_schema(tool.input_class)
    if not tool.needs_authority:
        return schema
    authority_schema: dict[str, Any] = build_simple_json_schema(_AuthorityParameter)
    return {
        **schema,
        "properties": {**authority_schema["properties"], **schema["properties"]},
        "required": [*authority_schema["required"], *schema["required"]],
    }


async def call_public_tool(
    tool: AnyToolDefinition | None,
    arguments: Mapping[str, object],
    *,
    parts: McpServerParts,
    read_access_token_id: Callable[[], UUID | None],
) -> CallToolResult:
    """Run one tool, save the call and build the answer for the client.

    Args:
        tool: A public tool; `None` when the client asks for an unknown one.
            Its name comes from the client, so nothing here gets it.
        arguments: The input from the client, not checked.
        parts: With what the tool works.
        read_access_token_id: Gives the access token that pays; `None` for the
            local command.

    Returns:
        The output as JSON text, or a result that is marked as an error and has
        only an `error_code`.
    """
    tool_name = tool.name if tool else None
    try:
        run_result = await _run_and_record_tool(
            tool,
            arguments,
            parts=parts,
            mcp_access_token_id=read_access_token_id(),
        )
    except asyncio.CancelledError:
        # The time limit, a client that is gone, or a cancelled call.
        logger.warning(
            "A tool call of the MCP server was stopped", extra={"tool_name": tool_name}
        )
        raise
    except Exception as error:
        # A provider that is busy for a moment needs no person, so no report.
        is_expected = isinstance(error, EmbeddingProviderUnavailableError)
        # Here and not in the SDK: it would log the text of the error.
        logger.log(
            logging.WARNING if is_expected else logging.ERROR,
            "A tool of the MCP server failed",
            extra={"tool_name": tool_name, "error_type": type(error).__name__},
        )
        return build_error_result(CommonErrorCode.INTERNAL_ERROR)

    if run_result.output is None:
        return build_error_result(
            run_result.error_code or CommonErrorCode.INTERNAL_ERROR
        )
    return _build_result(run_result.output.model_dump(mode="json"), is_error=False)


def build_error_result(error_code: ToolErrorCode | CommonErrorCode) -> CallToolResult:
    """Build the answer for a call that gave no output.

    Args:
        error_code: Why there is none.

    Returns:
        A result that is marked as an error, with nothing but the code.
    """
    return _build_result({"error_code": error_code.value}, is_error=True)


async def _run_and_record_tool(
    tool: AnyToolDefinition | None,
    arguments: Mapping[str, object],
    *,
    parts: McpServerParts,
    mcp_access_token_id: UUID | None,
) -> ToolRunResult:
    loop = asyncio.get_running_loop()
    started_at = loop.time()
    if tool is None:
        run_result = ToolRunResult(output=None, error_code=ToolErrorCode.UNKNOWN_TOOL)
    else:
        run_result = await _run_tool_in_own_session(
            tool,
            arguments,
            parts=parts,
            token_payer=McpTokenPayer(mcp_access_token_id=mcp_access_token_id),
        )
    # The session of the tool is closed here, so a call never holds two.
    await parts.tool_call_recorder.record_tool_call(
        mcp_access_token_id=mcp_access_token_id,
        tool_name=tool.name if tool else None,
        error_code=run_result.error_code,
        duration_milliseconds=round((loop.time() - started_at) * 1000),
    )
    return run_result


async def _run_tool_in_own_session(
    tool: AnyToolDefinition,
    arguments: Mapping[str, object],
    *,
    parts: McpServerParts,
    token_payer: McpTokenPayer,
) -> ToolRunResult:
    tool_input = dict(arguments)
    authority_id = None
    if tool.needs_authority:
        # The mark decides, never the name of the tool. `run_tool` gets the
        # input without this parameter, because the scope has it. A missing
        # one is `None`, which is no UUID.
        sent_authority_id = tool_input.pop(_AUTHORITY_PARAMETER_NAME, None)
        try:
            authority_id = _AuthorityParameter.model_validate(
                {_AUTHORITY_PARAMETER_NAME: sent_authority_id}
            ).authority_id
        except ValidationError:
            return ToolRunResult(
                output=None, error_code=ToolErrorCode.INVALID_TOOL_INPUT
            )

    # The session opens a connection only when a tool reads with it. A search
    # has sessions of its own, so nothing is open while the provider works.
    async with parts.session_factory() as session:
        with allow_only_reading(session):
            return await run_tool(
                tool,
                tool_input,
                # Never a user and never a letter (SECURITY §10a.2).
                ToolScope(
                    user_id=None,
                    letter_id=None,
                    authority_id=authority_id,
                    token_payer=token_payer,
                ),
                ToolResources(
                    database_session=session,
                    session_factory=parts.session_factory,
                    clock=parts.clock,
                    build_embedding_model=parts.build_embedding_model,
                    search_rules=parts.search_rules,
                    search_results_limit=parts.search_results_limit,
                    encryption_keys=None,
                    reply_preview_holder=None,
                ),
            )


def _build_result(content: Mapping[str, object], *, is_error: bool) -> CallToolResult:
    # "ü" and Bengali signs stay readable for the model.
    text = json.dumps(content, ensure_ascii=False)
    return CallToolResult(
        content=[TextContent(type="text", text=text)], is_error=is_error
    )
