"""The resource of the MCP server: all active authorities with their sources.

A client can show it or give it to its model, without a tool call (RAG §7.10).
It has only public official information (SECURITY §10a.2).
"""

from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import open_read_only_snapshot
from app.core.hidden_values_model import HiddenValuesModel
from app.features.authorities.service import list_active_authorities_with_sources

# A scheme of our own, because the address opens nothing in a browser.
AUTHORITY_CATALOG_URI: Final = "behoerdenbrief://authority-catalog"


class CatalogSource(HiddenValuesModel):
    """One official source that the search can use."""

    title: str
    # Empty for a PDF and for a text that an admin has typed.
    source_url: str | None
    last_indexed_at: datetime | None


class CatalogAuthority(HiddenValuesModel):
    """One active authority. The tools take its `id` as `authority_id`."""

    id: UUID
    display_name: str
    description: str | None
    sources: tuple[CatalogSource, ...]


class AuthorityCatalog(HiddenValuesModel):
    """The whole catalog, in the order of the names."""

    authorities: tuple[CatalogAuthority, ...]


async def read_authority_catalog(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    embedding_model_name: str,
    now: datetime,
) -> str:
    """Read the catalog in one short read-only transaction.

    Args:
        session_factory: Gives a session of its own.
        embedding_model_name: The full name of the current embedding model.
        now: The current time, for the age of web pages.

    Returns:
        The catalog as JSON.
    """
    async with open_read_only_snapshot(session_factory) as session:
        entries = await list_active_authorities_with_sources(
            session, embedding_model_name=embedding_model_name, now=now
        )
    catalog = AuthorityCatalog(
        authorities=tuple(
            CatalogAuthority(
                id=entry.authority.id,
                display_name=entry.authority.display_name,
                description=entry.authority.description,
                sources=tuple(
                    CatalogSource(
                        title=source.title,
                        source_url=source.source_url,
                        last_indexed_at=source.last_indexed_at,
                    )
                    for source in entry.searchable_sources
                ),
            )
            for entry in entries
        )
    )
    return catalog.model_dump_json()
