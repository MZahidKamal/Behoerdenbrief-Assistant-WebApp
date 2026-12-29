"""A search in the official sources that also saves what it has cost.

The search tool and the steps of a reply use it (RAG §6.2, §6.3). The paid tokens
are saved here, in a transaction of their own. So they stay when the caller fails
later, and also when the search itself fails (MEMORY D-333).

A query can hold personal data, and an MCP client sends the authority id. So
neither of them stands in a log line or in an error text (SECURITY §15).
"""

import asyncio
import contextlib
import logging
from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import open_own_transaction
from app.core.search_rules import SearchRules
from app.features.knowledge.embedding import UsedTokens
from app.features.knowledge.retrieval import KnowledgeSearchResult, search_knowledge
from app.features.transactions import repository as transactions_repository
from app.features.transactions.constants import (
    TOKEN_USAGE_LOCK_TIMEOUT,
    TokenUsageOperationType,
)
from app.features.transactions.repository import NewTokenUsage
from app.features.transactions.service import record_token_usage
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm.tools import TokenPayer, TransactionTokenPayer

logger = logging.getLogger(__name__)


async def search_knowledge_and_save_tokens(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    authority_id: UUID,
    search_queries: Sequence[str],
    chunk_count: int,
    embedding_model: EmbeddingModel,
    search_rules: SearchRules,
    now: datetime,
    token_payer: TokenPayer,
) -> KnowledgeSearchResult:
    """Search the sources of one authority and save the paid tokens.

    It opens only sessions of its own. The caller must hold no lock on the row
    of its transaction, or the tokens cannot be saved.

    Args:
        session_factory: Gives the sessions for the search and for the tokens.
        authority_id: The authority to search in.
        search_queries: The queries.
        chunk_count: How many chunks the caller wants at most.
        embedding_model: The current model.
        search_rules: The numbers of the search.
        now: The current time, for the age of web pages.
        token_payer: To whom the tokens belong.

    Returns:
        The result of the search. A weak one still has its chunks.

    Raises:
        EmbeddingProviderError: The provider failed or refused the query. That
            does not mean that the sources say nothing, so it stays an error.
        DBAPIError: The database failed, for example because the caller holds a
            lock on its transaction row.
    """
    used_tokens = UsedTokens()
    try:
        search_result = await search_knowledge(
            session_factory,
            authority_id=authority_id,
            search_queries=search_queries,
            chunk_count=chunk_count,
            embedding_model=embedding_model,
            search_rules=search_rules,
            now=now,
            used_tokens=used_tokens,
        )
    except Exception, asyncio.CancelledError:
        # The provider wants its money also after an error or a time limit. A
        # second error here must not hide the first one; it has its log line.
        with contextlib.suppress(Exception):
            await _save_used_tokens(
                session_factory, token_payer, embedding_model, used_tokens
            )
        raise
    await _save_used_tokens(session_factory, token_payer, embedding_model, used_tokens)
    return search_result


async def _save_used_tokens(
    session_factory: async_sessionmaker[AsyncSession],
    token_payer: TokenPayer,
    embedding_model: EmbeddingModel,
    used_tokens: UsedTokens,
) -> None:
    # No call to the provider, so no row. A call that gave no count has a row:
    # it can have cost money (MEMORY D-343).
    if not used_tokens.has_possible_cost:
        return

    new_token_usage = _build_token_usage(token_payer, embedding_model, used_tokens)
    try:
        async with open_own_transaction(
            session_factory, lock_timeout=TOKEN_USAGE_LOCK_TIMEOUT
        ) as session:
            await record_token_usage(
                session,
                token_usage_repository=transactions_repository,
                new_token_usage=new_token_usage,
            )
    except Exception, asyncio.CancelledError:
        # This line is all that is left of the cost. It has no traceback,
        # because that would also show the error of the search before it. A time
        # limit of the caller can also stop the save itself.
        logger.error(
            "The tokens of a search could not be saved",
            extra={
                "operation_type": new_token_usage.operation_type,
                "transaction_id": new_token_usage.transaction_id,
                "input_tokens": new_token_usage.input_tokens,
                "token_counts_complete": new_token_usage.token_counts_complete,
            },
        )
        raise


def _build_token_usage(
    token_payer: TokenPayer, embedding_model: EmbeddingModel, used_tokens: UsedTokens
) -> NewTokenUsage:
    # The payer decides the operation. Nothing here looks at ids that are missing.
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
