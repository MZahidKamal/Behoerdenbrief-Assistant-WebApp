"""Tells which sources the search can use (RAG §6.1, "Searchable source").

This part of the service is a module of its own, because the two features need
each other: `authorities` asks for the searchable sources of an authority, and
the other knowledge services ask for authorities. This module never reaches
`authorities`, so the imports can never run in a circle (MEMORY D-218). A test
checks it.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge import repository
from app.features.knowledge.application_settings_service import (
    get_recrawl_interval_days,
)
from app.features.knowledge.constants import (
    MIN_WEB_PAGE_AGE_LIMIT,
    WEB_PAGE_AGE_RESERVE,
)
from app.features.knowledge.repository import SearchScope


async def build_search_scope(
    database_session: AsyncSession,
    *,
    authority_id: UUID,
    embedding_model_name: str,
    now: datetime,
) -> SearchScope:
    """Build the rules for the searchable sources of one authority.

    Args:
        database_session: The session to read the re-crawl interval with.
        authority_id: The authority.
        embedding_model_name: The full name of the current embedding model.
        now: The current time, for the age of web pages.

    Returns:
        The rules for the repository.

    Raises:
        BrokenApplicationSettingError: The saved re-crawl interval is broken.
    """
    # A healthy page is read again before the limit, so it never disappears
    # from the search (MEMORY K-120).
    recrawl_interval = timedelta(days=await get_recrawl_interval_days(database_session))
    age_limit = max(MIN_WEB_PAGE_AGE_LIMIT, recrawl_interval + WEB_PAGE_AGE_RESERVE)
    return SearchScope(
        authority_id=authority_id,
        embedding_model_name=embedding_model_name,
        oldest_web_page_time=now - age_limit,
    )


@dataclass(frozen=True, kw_only=True)
class SearchableSource:
    """One source that the search can use, as everybody may see it.

    Attributes:
        title: The title of the source.
        source_url: The address of a web page; `None` for a PDF and a text.
    """

    title: str
    source_url: str | None


async def list_searchable_sources(
    database_session: AsyncSession,
    *,
    authority_id: UUID,
    embedding_model_name: str,
    now: datetime,
) -> list[SearchableSource]:
    """List the sources of one authority that the search can use (RAG §6.1).

    Args:
        database_session: The session of the caller.
        authority_id: The authority. The caller has checked that it may be seen.
        embedding_model_name: The full name of the current embedding model.
        now: The current time, for the age of web pages.

    Returns:
        The sources, sorted by title.

    Raises:
        BrokenApplicationSettingError: The saved re-crawl interval is broken.
    """
    search_scope = await build_search_scope(
        database_session,
        authority_id=authority_id,
        embedding_model_name=embedding_model_name,
        now=now,
    )
    return [
        SearchableSource(title=title, source_url=source_url)
        for title, source_url in await repository.list_searchable_sources(
            database_session, search_scope
        )
    ]
