"""Database access of the `transactions` feature (ARCHITECTURE §4.2).

The functions take the session of the caller and never commit, so a row is
written in the caller's transaction (RULES §4.2, §6). There is no function that
changes or deletes a token usage (DATA_MODEL §5).
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.transactions.constants import TokenUsageOperationType
from app.features.transactions.models import TokenUsage


@dataclass(frozen=True, kw_only=True)
class NewTokenUsage:
    """The values of a new `token_usages` row (DATA_MODEL §3.4).

    It has no field for the text of a prompt or an answer, so such a text can
    never be stored here (SECURITY §15). No field has a default: the caller
    must think about each value, for example whether the fallback answered.

    Attributes:
        operation_type: The step that called the model.
        transaction_id: The transaction of the letter; `None` exactly for
            `knowledge_ingestion` and `mcp_query`.
        knowledge_source_id: The indexed source; only for
            `knowledge_ingestion`.
        mcp_access_token_id: The access token of an MCP search over HTTP; only
            for `mcp_query`, and `None` for the local MCP command.
        provider_name: The provider that answered.
        model_name: The model that answered.
        used_fallback: `True` when the fallback model answered.
        prompt_version: The prompt file, e.g. `explanation_v1`; `None` exactly
            for an embedding call.
        tool_round_number: The round of the tool-calling loop, from 1; `None`
            for a step without tools.
        input_tokens: The tokens that the model read.
        output_tokens: The tokens that the model wrote; `0` for an embedding.
    """

    operation_type: TokenUsageOperationType
    transaction_id: UUID | None
    knowledge_source_id: UUID | None
    mcp_access_token_id: UUID | None
    provider_name: str
    model_name: str
    used_fallback: bool
    prompt_version: str | None
    tool_round_number: int | None
    input_tokens: int
    output_tokens: int


async def add_token_usage(
    database_session: AsyncSession, new_token_usage: NewTokenUsage
) -> TokenUsage:
    """Insert one usage row in the caller's transaction, without a commit.

    The flush sends the INSERT at once, so a database error (for example an
    unknown transaction) raises here, and not later at the commit.

    Args:
        database_session: The session of the current request or task.
        new_token_usage: The values of the new row.

    Returns:
        The new row with the values of the database (`id`, `created_at`).
    """
    token_usage = TokenUsage(
        operation_type=new_token_usage.operation_type,
        transaction_id=new_token_usage.transaction_id,
        knowledge_source_id=new_token_usage.knowledge_source_id,
        mcp_access_token_id=new_token_usage.mcp_access_token_id,
        provider_name=new_token_usage.provider_name,
        model_name=new_token_usage.model_name,
        used_fallback=new_token_usage.used_fallback,
        prompt_version=new_token_usage.prompt_version,
        tool_round_number=new_token_usage.tool_round_number,
        input_tokens=new_token_usage.input_tokens,
        output_tokens=new_token_usage.output_tokens,
    )
    database_session.add(token_usage)
    await database_session.flush()
    return token_usage
