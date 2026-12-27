"""The search of the tool `search_official_sources` (RAG §6.3, MEMORY D-333).

It adds three rules to the search of the letter pipeline (`retrieval.py`):

1. Without a letter, only an active authority is searched.
2. A weak search gives nothing, never weak chunks.
3. The paid tokens are saved here, in a transaction of their own. So they stay
   when the caller fails later, and also when the search itself fails.

A query can hold personal data, and an MCP client sends the authority id. So
neither of them stands in a log line or in an error text (SECURITY §15).
"""

import asyncio
import contextlib
import logging

from app.core.database import open_own_transaction, open_read_only_snapshot
from app.features.authorities.service import require_active_authority_by_id
from app.features.knowledge.embedding import UsedTokens
from app.features.knowledge.repository import FoundChunk
from app.features.knowledge.retrieval import search_knowledge
from app.features.transactions import repository as transactions_repository
from app.features.transactions.constants import (
    TOKEN_USAGE_LOCK_TIMEOUT,
    TokenUsageOperationType,
)
from app.features.transactions.repository import NewTokenUsage
from app.features.transactions.service import record_token_usage
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm.tools import (
    ToolResources,
    ToolScope,
    TransactionTokenPayer,
)

logger = logging.getLogger(__name__)


async def search_sources_for_tool(
    search_query: str, *, scope: ToolScope, resources: ToolResources
) -> tuple[FoundChunk, ...]:
    """Search the official sources of the authority in the scope (RAG §6.3).

    It never uses the session of the caller, so it leaves no transaction open
    there while the provider works.

    Args:
        search_query: The query of the model or the MCP client.
        scope: The authority, the letter if there is one, and who pays.
        resources: The session factory, the model, the clock and the rules.

    Returns:
        The best chunks, or nothing when the sources say too little.

    Raises:
        ToolScopeMissingError: The scope has no authority.
        AuthorityNotFoundError: There is no letter, and the authority is
            unknown or not active. Nothing was embedded.
        InvalidSettingsError: The settings name no usable provider.
        EmbeddingProviderError: The provider failed or refused the query. That
            does not mean that the sources say nothing, so it stays an error.
        DBAPIError: The database failed, for example because the caller holds a
            lock on its transaction row.
    """
    authority_id = scope.require_authority_id()

    # A letter keeps its authority when an admin switches it off. An MCP client
    # names one by itself, so it may reach only the active ones.
    if scope.letter_id is None:
        async with open_read_only_snapshot(resources.session_factory) as session:
            await require_active_authority_by_id(session, authority_id)

    embedding_model = resources.build_embedding_model()
    used_tokens = UsedTokens()
    try:
        search_result = await search_knowledge(
            resources.session_factory,
            authority_id=authority_id,
            search_queries=[search_query],
            chunk_count=resources.search_results_limit,
            embedding_model=embedding_model,
            search_rules=resources.search_rules,
            now=resources.clock.now(),
            used_tokens=used_tokens,
        )
    except Exception, asyncio.CancelledError:
        # The provider wants its money also after an error or a time limit. A
        # second error here must not hide the first one; it has its log line.
        with contextlib.suppress(Exception):
            await _save_used_tokens(scope, resources, embedding_model, used_tokens)
        raise
    await _save_used_tokens(scope, resources, embedding_model, used_tokens)

    return () if search_result.is_weak else search_result.chunks


async def _save_used_tokens(
    scope: ToolScope,
    resources: ToolResources,
    embedding_model: EmbeddingModel,
    used_tokens: UsedTokens,
) -> None:
    # No call to the provider, so no row. A call that gave no count has a row:
    # it can have cost money (MEMORY D-343).
    if not used_tokens.has_possible_cost:
        return

    new_token_usage = _build_token_usage(scope, embedding_model, used_tokens)
    try:
        async with open_own_transaction(
            resources.session_factory, lock_timeout=TOKEN_USAGE_LOCK_TIMEOUT
        ) as session:
            await record_token_usage(
                session,
                token_usage_repository=transactions_repository,
                new_token_usage=new_token_usage,
            )
    except Exception, asyncio.CancelledError:
        # This line is all that is left of the cost. It has no traceback,
        # because that would also show the error of the search before it. The
        # time limit of the tool-calling loop can also stop the save itself.
        logger.error(
            "The tokens of a tool search could not be saved",
            extra={
                "operation_type": new_token_usage.operation_type,
                "transaction_id": new_token_usage.transaction_id,
                "input_tokens": new_token_usage.input_tokens,
                "token_counts_complete": new_token_usage.token_counts_complete,
            },
        )
        raise


def _build_token_usage(
    scope: ToolScope, embedding_model: EmbeddingModel, used_tokens: UsedTokens
) -> NewTokenUsage:
    # The scope names the payer. Nothing here looks at ids that are missing.
    token_payer = scope.token_payer
    if isinstance(token_payer, TransactionTokenPayer):
        operation_type = TokenUsageOperationType.RETRIEVAL_QUERY
        transaction_id = token_payer.transaction_id
        mcp_access_token_id = None
    else:
        operation_type = TokenUsageOperationType.MCP_QUERY
        transaction_id = None
        mcp_access_token_id = token_payer.mcp_access_token_id
    return NewTokenUsage(
        operation_type=operation_type,
        transaction_id=transaction_id,
        knowledge_source_id=None,
        mcp_access_token_id=mcp_access_token_id,
        provider_name=embedding_model.provider_name,
        model_name=embedding_model.model_name,
        used_fallback=False,
        prompt_version=None,
        tool_round_number=None,
        input_tokens=used_tokens.input_tokens,
        output_tokens=0,
        token_counts_complete=used_tokens.are_counts_complete,
    )
