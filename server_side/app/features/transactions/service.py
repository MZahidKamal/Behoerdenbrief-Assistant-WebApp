"""Business rules of the `transactions` feature (ARCHITECTURE §4.2, §5).

`record_token_usage` writes the tokens of one model call in the same database
transaction as the result of that call (RULES §6). `record_llm_tool_call`
writes one run of a tool in the same way (RULES §6a). Both never commit: the
caller's commit saves everything, and the caller's rollback removes it.

The service gets its repository as a parameter (RULES §4.1). The real caller
passes the module `app.features.transactions.repository`, which matches both
protocols in this file.
"""

from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.transactions.models import LlmToolCall, TokenUsage
from app.features.transactions.repository import NewLlmToolCall, NewTokenUsage


class TokenUsageRepository(Protocol):
    """The write that recording a token usage needs (RULES §4.1).

    The module `app.features.transactions.repository` matches this protocol
    (PEP 544: a module can implement a protocol).
    """

    async def add_token_usage(
        self, database_session: AsyncSession, new_token_usage: NewTokenUsage
    ) -> TokenUsage:
        """Insert one usage row in the caller's transaction, without a commit."""
        ...


async def record_token_usage(
    database_session: AsyncSession,
    *,
    token_usage_repository: TokenUsageRepository,
    new_token_usage: NewTokenUsage,
) -> TokenUsage:
    """Write the tokens of one model or embedding call (DATA_MODEL §3.4).

    Call it once for every call to a model, also for each round of the
    tool-calling loop. The database checks that the values fit the operation.

    Args:
        database_session: The session that also saves the result of the call.
        token_usage_repository: The write: the module `repository` or a fake.
        new_token_usage: The values of the call, without any text of it.

    Returns:
        The new usage row.
    """
    return await token_usage_repository.add_token_usage(
        database_session, new_token_usage
    )


class LlmToolCallRepository(Protocol):
    """The write that recording a tool call needs (RULES §4.1).

    The module `app.features.transactions.repository` matches this protocol.
    """

    async def add_llm_tool_call(
        self, database_session: AsyncSession, new_llm_tool_call: NewLlmToolCall
    ) -> LlmToolCall:
        """Insert one tool-call row in the caller's transaction, without a commit."""
        ...


async def record_llm_tool_call(
    database_session: AsyncSession,
    *,
    llm_tool_call_repository: LlmToolCallRepository,
    new_llm_tool_call: NewLlmToolCall,
) -> LlmToolCall:
    """Write one run of a tool, also a failed one (DATA_MODEL §3.4).

    Call it once for every tool that a model or an MCP client asked for. It
    stores what happened, never the input or the result (SECURITY §10a.1).

    Args:
        database_session: The session of the caller.
        llm_tool_call_repository: The write: the module `repository` or a fake.
        new_llm_tool_call: The values of the run, without any text of it.

    Returns:
        The new row.
    """
    return await llm_tool_call_repository.add_llm_tool_call(
        database_session, new_llm_tool_call
    )
