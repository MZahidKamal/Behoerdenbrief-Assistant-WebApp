"""The official sources for a step that writes a reply (RAG §6.2).

The Bengali preview and the German letter use the same function. The explanation
has already found its sources, so a step takes the same ones, and a new search
is the exception:

- The explanation had no source: the step has none, and nobody searches.
- All its chunks still exist: the step takes them in their order.
- At least one is gone, because its source was indexed again: the step searches
  again and takes only the new chunks.

The sources of the explanation itself are never changed. A search that fails is
an error of the run and never "no sources", because nobody has looked.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.date_and_time import Clock
from app.core.search_rules import SearchRules
from app.features.knowledge.knowledge_block_service import build_found_blocks
from app.features.knowledge.paid_search_service import search_knowledge_and_save_tokens
from app.features.letters.chat_letter_service import LetterForReply
from app.integrations.embeddings.base import EmbeddingProviderUnavailableError
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm.prompt_building import KnowledgeBlock
from app.integrations.llm.tools import TransactionTokenPayer

# The whole search. One call of the provider has the time limit of a model call,
# which is a setting and can be long. A search normally needs a few seconds.
SOURCE_SEARCH_TIME_LIMIT_SECONDS: Final = 60.0


# `repr=False`: the model holds a key (SECURITY §15).
@dataclass(frozen=True, kw_only=True, repr=False)
class ReplySourceTools:
    """With what a new search works. The task module builds it.

    Attributes:
        session_factory: Opens the sessions of the search and of its cost.
        build_embedding_model: Builds the model, only when a search is needed.
        search_rules: The numbers of the search.
        chunk_count: How many chunks a step gets at most.
        clock: Tells the current time, for the age of web pages.
    """

    session_factory: async_sessionmaker[AsyncSession]
    build_embedding_model: Callable[[], EmbeddingModel]
    search_rules: SearchRules
    chunk_count: int
    clock: Clock


async def get_reply_sources(
    letter: LetterForReply,
    stored_blocks: tuple[KnowledgeBlock, ...],
    *,
    transaction_id: UUID,
    tools: ReplySourceTools,
) -> tuple[KnowledgeBlock, ...]:
    """Give the sources of the explanation, or new ones when one is gone.

    Call it without an open transaction that holds a lock: the provider can
    need some seconds.

    Args:
        letter: The letter with its sources and its search queries.
        stored_blocks: The chunks of `letter.source_chunk_ids` that still exist,
            from `load_knowledge_blocks`.
        transaction_id: The transaction of the letter. It pays for a search.
        tools: With what a new search works.

    Returns:
        The blocks for the prompt. Empty when the explanation had no source, or
        when a new search finds too little.

    Raises:
        InvalidSettingsError: The settings name no usable provider.
        EmbeddingProviderUnavailableError: The provider failed, or the search
            took too long. The work can run again later.
        EmbeddingProviderError: The provider refused the queries, or its answer
            is broken.
        DBAPIError: The database failed.
    """
    # A chunk can stand twice in the list, but it is loaded only once.
    if len(stored_blocks) == len(set(letter.source_chunk_ids)):
        return stored_blocks

    embedding_model = tools.build_embedding_model()
    try:
        async with asyncio.timeout(SOURCE_SEARCH_TIME_LIMIT_SECONDS):
            search_result = await search_knowledge_and_save_tokens(
                tools.session_factory,
                # A letter that was explained always has an authority.
                authority_id=cast(UUID, letter.authority_id),
                search_queries=letter.search_queries,
                chunk_count=tools.chunk_count,
                embedding_model=embedding_model,
                search_rules=tools.search_rules,
                now=tools.clock.now(),
                token_payer=TransactionTokenPayer(transaction_id=transaction_id),
            )
    except TimeoutError:
        # `from None`: the first error can come from deep inside a provider, so
        # its text must not reach a log line (RULES §8).
        raise EmbeddingProviderUnavailableError from None
    if search_result.is_weak:
        return ()
    return build_found_blocks(search_result.chunks)
