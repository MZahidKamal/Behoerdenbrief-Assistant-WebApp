"""The search of the tool `search_official_sources` (RAG §6.3, MEMORY D-333).

It adds two rules to the search that saves its cost (`paid_search_service.py`):

1. Without a letter, only an active authority is searched.
2. A weak search gives nothing, never weak chunks.

A query can hold personal data, and an MCP client sends the authority id. So
neither of them stands in a log line or in an error text (SECURITY §15).
"""

from app.core.database import open_read_only_snapshot
from app.features.authorities.service import require_active_authority_by_id
from app.features.knowledge.paid_search_service import search_knowledge_and_save_tokens
from app.features.knowledge.repository import FoundChunk
from app.integrations.llm.tools import ToolResources, ToolScope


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

    search_result = await search_knowledge_and_save_tokens(
        resources.session_factory,
        authority_id=authority_id,
        search_queries=[search_query],
        chunk_count=resources.search_results_limit,
        embedding_model=resources.build_embedding_model(),
        search_rules=resources.search_rules,
        now=resources.clock.now(),
        token_payer=scope.token_payer,
    )
    return () if search_result.is_weak else search_result.chunks
