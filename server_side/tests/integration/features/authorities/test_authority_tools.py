"""Integration tests: the two authority tools on the TestDB (RAG §7.8)."""

from datetime import timedelta
from uuid import uuid4

import allure
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authorities.tools import (
    GET_AUTHORITY_DETAILS_TOOL,
    LIST_AUTHORITIES_TOOL,
    AuthoritySource,
    GetAuthorityDetailsToolOutput,
    ListAuthoritiesToolOutput,
    ListedAuthority,
)
from app.features.knowledge.constants import IndexingStatus, KnowledgeSourceType
from app.integrations.llm.tools import (
    McpTokenPayer,
    ToolErrorCode,
    ToolRunResult,
    run_tool,
)
from tests.factories.authorities import build_authority
from tests.support.database_rows import add_and_flush, add_new_authority
from tests.support.dummy_tools import create_resources, create_scope
from tests.support.knowledge_search import (
    SEARCH_TIME,
    get_session_factory,
    save_searchable_source,
)

pytestmark = [allure.feature("authorities")]

TOOL_STORY = "RAG §7.8"

# The scope of an MCP client: no user, no letter and no authority.
MCP_SCOPE = create_scope(
    user_id=None,
    letter_id=None,
    authority_id=None,
    token_payer=McpTokenPayer(mcp_access_token_id=None),
)


async def test_list_authorities_gives_only_active_ones_in_order(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TOOL_STORY)

    # Arrange
    second = build_authority(
        display_name="Jobcenter", alternative_names=["Amt A", "Amt B"], description="X"
    )
    first = build_authority(
        display_name="Familienkasse", alternative_names=[], description=None
    )
    inactive = build_authority(display_name="Altes Amt", is_active=False)
    for authority in (second, first, inactive):
        await add_and_flush(test_database_session, authority)

    # Act
    result = await run_tool(
        LIST_AUTHORITIES_TOOL,
        {},
        MCP_SCOPE,
        create_resources(database_session=test_database_session),
    )

    # Assert
    assert result.output == ListAuthoritiesToolOutput(
        authorities=(
            ListedAuthority(
                id=first.id,
                display_name="Familienkasse",
                alternative_names=(),
                description=None,
            ),
            ListedAuthority(
                id=second.id,
                display_name="Jobcenter",
                alternative_names=("Amt A", "Amt B"),
                description="X",
            ),
        )
    )


async def test_authority_details_show_only_searchable_sources(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TOOL_STORY)

    # Arrange: two sources that the search can use. The first has two chunks
    # and must stand in the list only once.
    authority = build_authority(
        display_name="Jobcenter", alternative_names=["Amt A"], description="X"
    )
    await add_and_flush(test_database_session, authority)
    other_authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session,
        authority.id,
        [("Eins", 0.0), ("Zwei", 0.1)],
        title="B Merkblatt",
    )
    page_url = "https://amt.example.test/fristen"
    await save_searchable_source(
        test_database_session,
        authority.id,
        [("Drei", 0.0)],
        source_type=KnowledgeSourceType.URL,
        source_url=page_url,
        title="A Seite",
    )
    # Every other source breaks exactly one rule.
    await save_searchable_source(
        test_database_session, other_authority.id, [("Vier", 0.0)], title="Fremd"
    )
    await save_searchable_source(
        test_database_session,
        authority.id,
        [("Fünf", 0.0)],
        title="Altes Modell",
        embedding_model="fake/old-model",
    )
    await save_searchable_source(
        test_database_session,
        authority.id,
        [("Sechs", 0.0)],
        source_type=KnowledgeSourceType.URL,
        title="Alte Seite",
        last_indexed_at=SEARCH_TIME - timedelta(days=800),
    )
    await save_searchable_source(
        test_database_session, authority.id, [], title="Ohne Text"
    )
    await save_searchable_source(
        test_database_session,
        authority.id,
        [],
        title="Wartend",
        indexing_status=IndexingStatus.PENDING,
        embedding_model=None,
        last_indexed_at=None,
        content_hash=None,
    )

    # Act
    result = await run_tool(
        GET_AUTHORITY_DETAILS_TOOL,
        {"authority_id": str(authority.id)},
        MCP_SCOPE,
        create_resources(
            database_session=test_database_session,
            session_factory=get_session_factory(test_database_session),
        ),
    )

    # Assert: ordered by title.
    assert result.output == GetAuthorityDetailsToolOutput(
        display_name="Jobcenter",
        alternative_names=("Amt A",),
        description="X",
        sources=(
            AuthoritySource(title="A Seite", source_url=page_url),
            AuthoritySource(title="B Merkblatt", source_url=None),
        ),
    )


@pytest.mark.parametrize("is_known", [True, False])
async def test_authority_details_hide_an_inactive_or_unknown_authority(
    test_database_session: AsyncSession, is_known: bool
) -> None:
    allure.dynamic.story("SECURITY §10a")

    # Arrange
    inactive = build_authority(is_active=False)
    await add_and_flush(test_database_session, inactive)

    # Act
    result = await run_tool(
        GET_AUTHORITY_DETAILS_TOOL,
        {"authority_id": str(inactive.id if is_known else uuid4())},
        MCP_SCOPE,
        create_resources(database_session=test_database_session),
    )

    # Assert: both look the same.
    assert result == ToolRunResult(output=None, error_code=ToolErrorCode.NOT_FOUND)
