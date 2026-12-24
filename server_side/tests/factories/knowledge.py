"""Factories for rows of the `knowledge` feature with invented data (RULES §10.2)."""

from datetime import UTC, datetime
from math import cos, sin
from uuid import UUID, uuid4

from app.features.knowledge.constants import IndexingStatus, KnowledgeSourceType
from app.features.knowledge.models import KnowledgeChunk, KnowledgeSource

# An invented time of the last indexing.
INVENTED_INDEXING_TIME = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)

# An invented hash: 64 lowercase hexadecimal characters, as SHA-256 gives them.
INVENTED_CONTENT_HASH = "0123456789abcdef" * 4


def build_knowledge_source_column_values(
    authority_id: UUID,
    source_type: str = KnowledgeSourceType.URL,
    indexing_status: str = IndexingStatus.PENDING,
    **column_values: object,
) -> dict[str, object]:
    """Build the column values of a valid source with invented data.

    The values fit the type and the status: only a web page has an address,
    only an indexed source has a time and a hash, and only a failed source has
    an error code. Each call gives a new address and a new storage path.

    Args:
        authority_id: The id of a saved authority, who owns the source.
        source_type: Where the text comes from.
        indexing_status: The state of the background work.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that this source needs.
    """
    is_indexed = indexing_status == IndexingStatus.INDEXED
    is_failed = indexing_status == IndexingStatus.FAILED
    unique_name = uuid4().hex
    source_url = f"https://amt.example.test/{unique_name}"
    storage_path = f"{authority_id}/{uuid4()}"
    invented_column_values: dict[str, object] = {
        "authority_id": authority_id,
        "source_type": source_type,
        "title": "Erfundene Quelle",
        "source_url": source_url if source_type == "url" else None,
        "storage_path": storage_path if source_type == "pdf" else None,
        "text_content": "Ein erfundener Text." if source_type == "text" else None,
        "indexing_status": indexing_status,
        "error_code": "fetch_failed" if is_failed else None,
        "content_hash": INVENTED_CONTENT_HASH if is_indexed else None,
        "last_indexed_at": INVENTED_INDEXING_TIME if is_indexed else None,
    }
    return invented_column_values | column_values


def build_knowledge_source(
    authority_id: UUID,
    source_type: str = KnowledgeSourceType.URL,
    indexing_status: str = IndexingStatus.PENDING,
    **column_values: object,
) -> KnowledgeSource:
    """Build a new, unsaved and valid `KnowledgeSource` with invented data.

    Args:
        authority_id: The id of a saved authority, who owns the source.
        source_type: Where the text comes from.
        indexing_status: The state of the background work.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The source. Add it to a session to save it.
    """
    return KnowledgeSource(
        **build_knowledge_source_column_values(
            authority_id, source_type, indexing_status, **column_values
        )
    )


def build_embedding(angle: float = 0.0, length: float = 1.0) -> list[float]:
    """Build an invented embedding that points in a known direction.

    Only the first two numbers are used, so the vector is an arrow on paper.
    The cosine distance of two arrows depends only on the angle between them,
    never on their lengths.

    Args:
        angle: The direction in radians.
        length: The length of the arrow.

    Returns:
        768 numbers, as the column of the database needs them.
    """
    return [length * cos(angle), length * sin(angle), *([0.0] * 766)]


def build_knowledge_chunk_column_values(
    knowledge_source: KnowledgeSource, **column_values: object
) -> dict[str, object]:
    """Build the column values of a valid chunk with invented data.

    Args:
        knowledge_source: A saved source. The chunk gets its id and authority.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all required columns that have no database default.
    """
    invented_column_values: dict[str, object] = {
        "knowledge_source_id": knowledge_source.id,
        "authority_id": knowledge_source.authority_id,
        "chunk_position": 0,
        "content": "Ein erfundener Abschnitt.",
        "embedding": build_embedding(),
        "token_count": 7,
    }
    return invented_column_values | column_values


def build_knowledge_chunk(
    knowledge_source: KnowledgeSource, **column_values: object
) -> KnowledgeChunk:
    """Build a new, unsaved and valid `KnowledgeChunk` with invented data.

    Args:
        knowledge_source: A saved source. The chunk gets its id and authority.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The chunk. Add it to a session to save it.
    """
    return KnowledgeChunk(
        **build_knowledge_chunk_column_values(knowledge_source, **column_values)
    )
