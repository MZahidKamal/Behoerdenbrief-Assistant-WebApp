"""Saves the model calls and tool calls of a tool-calling loop (MEMORY D-343).

The loop is an integration and imports no feature. So it knows only the protocol
`ToolLoopRecorder`, and this class fills the two tables of the feature.

Each save is a short transaction of its own, so a rollback of the caller never
loses a cost.
"""

import asyncio
import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import open_own_transaction
from app.features.transactions import repository as transactions_repository
from app.features.transactions.constants import (
    TOKEN_USAGE_LOCK_TIMEOUT,
    TokenUsageOperationType,
    ToolCallerType,
    ToolCallOperationType,
)
from app.features.transactions.repository import NewLlmToolCall, NewTokenUsage
from app.features.transactions.service import record_llm_tool_call, record_token_usage
from app.integrations.llm.call_results import LlmCallUsage
from app.integrations.llm.tools import ToolErrorCode

logger = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class TransactionToolLoopRecorder:
    """The `ToolLoopRecorder` for one loop of one letter.

    The transaction must be committed before the loop starts. The caller must
    hold no lock on its row, or each save ends after `TOKEN_USAGE_LOCK_TIMEOUT`
    with an error.

    Attributes:
        session_factory: Opens the session of each short transaction.
        transaction_id: The transaction of the letter that pays.
        operation_type: The step with the tools.
        prompt_version: The prompt file of the step, e.g. `reply_chat_answer_v2`.
    """

    session_factory: async_sessionmaker[AsyncSession]
    transaction_id: UUID
    operation_type: ToolCallOperationType
    prompt_version: str

    async def record_model_calls(
        self, calls: tuple[LlmCallUsage, ...], *, round_number: int
    ) -> None:
        """Save one row for each model call of a round, all or none.

        Args:
            calls: The calls in their order, the failed ones included.
            round_number: The round, counted from 1.

        Raises:
            DBAPIError: The rows could not be saved. One log line then keeps
                the numbers.
        """
        try:
            async with open_own_transaction(
                self.session_factory, lock_timeout=TOKEN_USAGE_LOCK_TIMEOUT
            ) as session:
                for call in calls:
                    await record_token_usage(
                        session,
                        token_usage_repository=transactions_repository,
                        new_token_usage=self._build_token_usage(call, round_number),
                    )
        except Exception, asyncio.CancelledError:
            # No traceback: it would also show the error of the model call.
            logger.error(
                "The model calls of a tool-calling loop could not be saved",
                extra={
                    "operation_type": self.operation_type.value,
                    "transaction_id": self.transaction_id,
                    "tool_round_number": round_number,
                    "model_calls": len(calls),
                    "input_tokens": sum(call.input_tokens for call in calls),
                    "output_tokens": sum(call.output_tokens for call in calls),
                    "token_counts_complete": all(
                        call.token_counts_complete for call in calls
                    ),
                },
            )
            raise

    async def record_tool_call(
        self,
        *,
        tool_name: str | None,
        round_number: int,
        error_code: ToolErrorCode | None,
        duration_milliseconds: int,
    ) -> None:
        """Save one tool call after it ran.

        Args:
            tool_name: Our own name of the tool; `None` for an unknown tool.
            round_number: The round, counted from 1.
            error_code: Why the tool gave no result, or `None`.
            duration_milliseconds: How long the tool worked.

        Raises:
            DBAPIError: The row could not be saved. One log line then keeps the
                numbers.
        """
        new_llm_tool_call = NewLlmToolCall(
            caller_type=ToolCallerType.APPLICATION,
            transaction_id=self.transaction_id,
            mcp_access_token_id=None,
            operation_type=self.operation_type,
            tool_name=tool_name,
            round_number=round_number,
            error_code=error_code,
            duration_milliseconds=duration_milliseconds,
        )
        try:
            async with open_own_transaction(
                self.session_factory, lock_timeout=TOKEN_USAGE_LOCK_TIMEOUT
            ) as session:
                await record_llm_tool_call(
                    session,
                    llm_tool_call_repository=transactions_repository,
                    new_llm_tool_call=new_llm_tool_call,
                )
        except Exception, asyncio.CancelledError:
            logger.error(
                "A tool call of a tool-calling loop could not be saved",
                extra={
                    "operation_type": self.operation_type.value,
                    "transaction_id": self.transaction_id,
                    "tool_name": tool_name,
                    "tool_round_number": round_number,
                    "error_code": error_code.value if error_code else None,
                    "duration_milliseconds": duration_milliseconds,
                },
            )
            raise

    def _build_token_usage(
        self, call: LlmCallUsage, round_number: int
    ) -> NewTokenUsage:
        return NewTokenUsage(
            # Both enums have the same values for the steps with tools.
            operation_type=TokenUsageOperationType(self.operation_type.value),
            transaction_id=self.transaction_id,
            knowledge_source_id=None,
            mcp_access_token_id=None,
            provider_name=call.provider_name,
            model_name=call.model_name,
            used_fallback=call.used_fallback,
            prompt_version=self.prompt_version,
            tool_round_number=round_number,
            input_tokens=call.input_tokens,
            output_tokens=call.output_tokens,
            token_counts_complete=call.token_counts_complete,
        )
