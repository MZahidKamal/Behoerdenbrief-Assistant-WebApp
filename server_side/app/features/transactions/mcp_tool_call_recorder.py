"""Saves the tool calls of the MCP server (DATA_MODEL §3.4).

A row says which tool ran, for which access token, how it ended and how long it
took. It never has the input or the result.
"""

import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import open_own_transaction
from app.features.transactions import repository as transactions_repository
from app.features.transactions.constants import (
    TOKEN_USAGE_LOCK_TIMEOUT,
    ToolCallerType,
)
from app.features.transactions.repository import NewLlmToolCall
from app.features.transactions.service import record_llm_tool_call
from app.integrations.llm.tools import ToolErrorCode

logger = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class TransactionMcpToolCallRecorder:
    """Saves each tool call in a short transaction of its own.

    Attributes:
        session_factory: Opens the session of each short transaction.
    """

    session_factory: async_sessionmaker[AsyncSession]

    async def record_tool_call(
        self,
        *,
        mcp_access_token_id: UUID | None,
        tool_name: str | None,
        error_code: ToolErrorCode | None,
        duration_milliseconds: int,
    ) -> None:
        """Save one tool call after it ran.

        A failed save is only a log line, because the client must still get the
        result that the tool has found.

        Args:
            mcp_access_token_id: The access token of an HTTP call; `None` for
                the local command.
            tool_name: Our own name of the tool; `None` for an unknown tool.
            error_code: Why the tool gave no result, or `None`.
            duration_milliseconds: How long the tool worked.
        """
        caller_type = (
            ToolCallerType.MCP_LOCAL
            if mcp_access_token_id is None
            else ToolCallerType.MCP_HTTP
        )
        try:
            async with open_own_transaction(
                self.session_factory, lock_timeout=TOKEN_USAGE_LOCK_TIMEOUT
            ) as session:
                await record_llm_tool_call(
                    session,
                    llm_tool_call_repository=transactions_repository,
                    new_llm_tool_call=NewLlmToolCall(
                        caller_type=caller_type,
                        transaction_id=None,
                        mcp_access_token_id=mcp_access_token_id,
                        operation_type=None,
                        tool_name=tool_name,
                        round_number=None,
                        error_code=error_code,
                        duration_milliseconds=duration_milliseconds,
                    ),
                )
        except Exception as error:
            logger.error(
                "A tool call of the MCP server could not be saved",
                extra={
                    "caller_type": caller_type.value,
                    "mcp_access_token_id": mcp_access_token_id,
                    "tool_name": tool_name,
                    "error_code": error_code.value if error_code else None,
                    "duration_milliseconds": duration_milliseconds,
                    "error_type": type(error).__name__,
                },
            )
