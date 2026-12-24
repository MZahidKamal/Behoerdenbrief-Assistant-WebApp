"""Request and response schemas of the `knowledge` feature (API_DESIGN §5.3)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.features.knowledge.constants import (
    IndexingStatus,
    KnowledgeSourceErrorCode,
    KnowledgeSourceType,
)


class KnowledgeSourceResponse(BaseModel):
    """One knowledge source in the admin view (API_DESIGN §5.3).

    Attributes:
        id: The id of the source.
        authority_id: The authority that owns the source.
        source_type: Where the text comes from: `pdf`, `text` or `url`.
        title: The name of the source.
        source_url: The address of a web page; `None` for other types.
        text_content: The text of a text source. Only the route for one
            source returns it; every other answer has `None`.
        indexing_status: The state of the background work.
        error_code: Why the last indexing failed, or `None`.
        chunk_count: How many pieces of this source the search has.
        last_indexed_at: When the source was indexed last, or `None`.
        next_crawl_at: When the web page is read again, or `None`.
        created_at: When the source was created.
        updated_at: When the source was changed last.
    """

    id: UUID
    authority_id: UUID
    source_type: KnowledgeSourceType
    title: str
    source_url: str | None
    text_content: str | None
    indexing_status: IndexingStatus
    error_code: KnowledgeSourceErrorCode | None
    chunk_count: int
    last_indexed_at: datetime | None
    next_crawl_at: datetime | None
    created_at: datetime
    updated_at: datetime
