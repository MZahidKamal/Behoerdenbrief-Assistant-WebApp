"""Saves what the model calls of one step without tools have cost (RULES §6).

A step with tools uses `tool_loop_recorder.py`. Here the calls of the whole step
are saved together, before its result is saved. So a later error never loses a
cost. Both write the same kind of row.
"""

import logging
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.repeated_save import save_in_own_transaction
from app.features.transactions import repository as transactions_repository
from app.features.transactions.constants import TokenUsageOperationType
from app.features.transactions.repository import NewTokenUsage
from app.features.transactions.service import record_token_usage
from app.integrations.llm.call_results import LlmCallUsage

logger = logging.getLogger(__name__)


async def record_model_calls_of_step(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    transaction_id: UUID,
    operation_type: TokenUsageOperationType,
    prompt_version: str,
    calls: Sequence[LlmCallUsage],
) -> None:
    """Save one row for each model call of a step, all or none.

    It tries a few times, because the answer of the calls is paid and would be
    lost with them (MEMORY D-346). The caller must hold no lock on the row of
    its transaction.

    Args:
        session_factory: Opens the session of each try.
        transaction_id: The transaction of the letter that pays.
        operation_type: The step that made the calls.
        prompt_version: The prompt file of the step, e.g. `reply_preview_v2`.
        calls: The calls in their order, the failed ones included.

    Raises:
        SaveFailedError: No try worked. One log line then keeps the numbers.
        Exception: Another error of the database. The log line is there too.
    """
    # The last row of an earlier try. When only the confirmation of its commit
    # was lost, a second set of rows would count the same cost twice.
    earlier_row_ids: list[UUID] = []

    async def save(session: AsyncSession) -> None:
        if earlier_row_ids and await transactions_repository.has_token_usage(
            session, earlier_row_ids[-1]
        ):
            return
        for call in calls:
            token_usage = await record_token_usage(
                session,
                token_usage_repository=transactions_repository,
                new_token_usage=build_model_call_usage(
                    call,
                    transaction_id=transaction_id,
                    operation_type=operation_type,
                    prompt_version=prompt_version,
                    tool_round_number=None,
                ),
            )
            earlier_row_ids.append(token_usage.id)

    try:
        await save_in_own_transaction(session_factory, save)
    except Exception:
        # No traceback: it would also show the error of the model call.
        logger.error(
            "The model calls of a step could not be saved",
            extra={
                "operation_type": operation_type.value,
                "transaction_id": transaction_id,
                "model_calls": len(calls),
                "input_tokens": sum(call.input_tokens for call in calls),
                "output_tokens": sum(call.output_tokens for call in calls),
                "token_counts_complete": all(
                    call.token_counts_complete for call in calls
                ),
            },
        )
        raise


def build_model_call_usage(
    call: LlmCallUsage,
    *,
    transaction_id: UUID,
    operation_type: TokenUsageOperationType,
    prompt_version: str,
    tool_round_number: int | None,
) -> NewTokenUsage:
    """Build the usage row of one model call for a letter.

    Args:
        call: The numbers of the call.
        transaction_id: The transaction of the letter that pays.
        operation_type: The step that made the call.
        prompt_version: The prompt file of the step.
        tool_round_number: The round of the tool-calling loop; `None` for a step
            without tools.

    Returns:
        The values of the row.
    """
    return NewTokenUsage(
        operation_type=operation_type,
        transaction_id=transaction_id,
        knowledge_source_id=None,
        mcp_access_token_id=None,
        provider_name=call.provider_name,
        model_name=call.model_name,
        used_fallback=call.used_fallback,
        prompt_version=prompt_version,
        tool_round_number=tool_round_number,
        input_tokens=call.input_tokens,
        output_tokens=call.output_tokens,
        token_counts_complete=call.token_counts_complete,
    )
