"""Tells which sources the search can use (RAG §6.1, "Searchable source").

This part of the service is a module of its own, because the two features need
each other: `authorities` asks for the searchable sources of an authority, and
the other knowledge services ask for authorities. This module never reaches
`authorities`, so the imports can never run in a circle (MEMORY D-218). A test
checks it.
"""

from collections.abc import Collection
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
    KnowledgeSourceType,
)
from app.features.knowledge.repository import SearchScope


def calculate_web_page_age_limit(recrawl_interval_days: int) -> timedelta:
    """Tell how old the last good run of a web page may be in the search.

    A healthy page is read again before the limit, so it never disappears from
    the search (MEMORY K-120). This is the only place with this rule.

    Args:
        recrawl_interval_days: After how many days a web page is read again.

    Returns:
        The age limit.
    """
    recrawl_interval = timedelta(days=recrawl_interval_days)
    return max(MIN_WEB_PAGE_AGE_LIMIT, recrawl_interval + WEB_PAGE_AGE_RESERVE)


async def get_web_page_age_limit(database_session: AsyncSession) -> timedelta:
    """Read the re-crawl interval and give the age limit that belongs to it.

    Args:
        database_session: The session of the caller.

    Returns:
        The age limit.

    Raises:
        BrokenApplicationSettingError: The saved re-crawl interval is broken.
    """
    return calculate_web_page_age_limit(
        await get_recrawl_interval_days(database_session)
    )


def calculate_searchable_until(
    *,
    source_type: str,
    chunk_count: int,
    last_indexed_at: datetime | None,
    age_limit: timedelta | None,
) -> datetime | None:
    """Tell until when the search uses the chunks that a web page has now.

    The search still uses them exactly at this time. The time says nothing
    about the embedding model: chunks of an older model are not used at all.

    Args:
        source_type: Where the text comes from.
        chunk_count: How many chunks the source has.
        last_indexed_at: When the source was indexed last, or `None`.
        age_limit: The age limit, or `None` when nobody knows it.

    Returns:
        The time, or `None` for a PDF, a text and a source without chunks,
        because their time has no end or never began.
    """
    if (
        source_type != KnowledgeSourceType.URL
        or chunk_count == 0
        or last_indexed_at is None
        or age_limit is None
    ):
        return None
    return last_indexed_at + age_limit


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
    return SearchScope(
        authority_id=authority_id,
        embedding_model_name=embedding_model_name,
        oldest_web_page_time=now - await get_web_page_age_limit(database_session),
    )


@dataclass(frozen=True, kw_only=True)
class SearchableSource:
    """One source that the search can use, as everybody may see it.

    Attributes:
        title: The title of the source.
        source_url: The address of a web page; `None` for a PDF and a text.
        last_indexed_at: When the source was indexed last.
    """

    title: str
    source_url: str | None
    last_indexed_at: datetime | None


async def list_searchable_sources(
    database_session: AsyncSession,
    *,
    authority_ids: Collection[UUID],
    embedding_model_name: str,
    now: datetime,
) -> dict[UUID, tuple[SearchableSource, ...]]:
    """List the sources that the search can use, for each authority (RAG §6.1).

    The number of queries does not grow with the number of authorities.

    Args:
        database_session: The session of the caller.
        authority_ids: The authorities. The caller has checked that they may be
            seen.
        embedding_model_name: The full name of the current embedding model.
        now: The current time, for the age of web pages.

    Returns:
        The sources of each given authority, sorted by title. An authority
        without a searchable source has an empty entry.

    Raises:
        BrokenApplicationSettingError: The saved re-crawl interval is broken.
    """
    rows = await repository.list_searchable_sources(
        database_session,
        authority_ids=authority_ids,
        embedding_model_name=embedding_model_name,
        oldest_web_page_time=now - await get_web_page_age_limit(database_session),
    )
    sources: dict[UUID, list[SearchableSource]] = {
        authority_id: [] for authority_id in authority_ids
    }
    for row in rows:
        sources[row.authority_id].append(
            SearchableSource(
                title=row.title,
                source_url=row.source_url,
                last_indexed_at=row.last_indexed_at,
            )
        )
    return {
        authority_id: tuple(authority_sources)
        for authority_id, authority_sources in sources.items()
    }
