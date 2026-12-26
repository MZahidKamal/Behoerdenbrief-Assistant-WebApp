"""Shared helpers for API tests of PDF knowledge sources (MEMORY D-178)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.knowledge.models import KnowledgeSource
from app.integrations.storage.base import StorageBucket
from tests.support.knowledge_requests import (
    PDF_UPLOADS_ROUTE_PATH,
    build_source_route_path,
    save_authority,
    save_source,
)
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.pdf_samples import build_pdf, build_pdf_objects, write_pdf

# The two routes that take a PDF, as names for `parametrize`.
CREATE_ROUTE = "new-source"
REPLACE_ROUTE = "new-file"
PDF_ROUTES = [CREATE_ROUTE, REPLACE_ROUTE]

# The page counts make the two files different.
OLD_PDF = build_pdf(page_count=1)
NEW_PDF = build_pdf(page_count=2)

OLD_CONTENT_HASH = "a" * 64
INDEXED_AT = datetime(2026, 12, 1, 8, 30, tzinfo=UTC)


@dataclass(frozen=True, kw_only=True)
class PdfRequest:
    """What a test needs to send a PDF to one of the two routes.

    Attributes:
        path: The path of the route.
        form_fields: The text fields of the form.
        old_paths: The files that were in the storage before the request.
    """

    path: str
    form_fields: dict[str, str]
    old_paths: set[str]


def build_pdf_file_route_path(knowledge_source_id: UUID) -> str:
    """Build the path of the route that replaces the PDF of a source.

    Args:
        knowledge_source_id: The id of the source.

    Returns:
        The path of the route.
    """
    return f"{build_source_route_path(knowledge_source_id)}/pdf-file"


async def save_pdf_source(
    engine: AsyncEngine,
    storage_adapter: ObservedStorageAdapter,
    indexing_status: str = "indexed",
) -> tuple[UUID, str]:
    """Save a PDF source with two chunks, and its file.

    Args:
        engine: The engine for the TestDB.
        storage_adapter: The storage of the app under test.
        indexing_status: The state of the background work.

    Returns:
        The id of the source and the path of its file.
    """
    authority_id = await save_authority(engine)
    storage_path = f"{authority_id}/{uuid4()}"
    storage_adapter.files[StorageBucket.SOURCES, storage_path] = OLD_PDF
    knowledge_source_id = await save_source(
        engine,
        "pdf",
        indexing_status,
        authority_id=authority_id,
        chunk_count=2,
        title="Merkblatt",
        storage_path=storage_path,
        content_hash=OLD_CONTENT_HASH,
        last_indexed_at=INDEXED_AT,
        page_count=12,
        empty_page_count=3,
        work_start_count=2,
    )
    return knowledge_source_id, storage_path


async def prepare_pdf_request(
    engine: AsyncEngine, storage_adapter: ObservedStorageAdapter, route_name: str
) -> PdfRequest:
    """Save what one of the two routes needs, so that a good PDF would work.

    Args:
        engine: The engine for the TestDB.
        storage_adapter: The storage of the app under test.
        route_name: One name of `PDF_ROUTES`.

    Returns:
        The path and the text fields of the request.
    """
    if route_name == REPLACE_ROUTE:
        knowledge_source_id, old_path = await save_pdf_source(engine, storage_adapter)
        return PdfRequest(
            path=build_pdf_file_route_path(knowledge_source_id),
            form_fields={},
            old_paths={old_path},
        )
    authority_id = await save_authority(engine)
    return PdfRequest(
        path=PDF_UPLOADS_ROUTE_PATH,
        form_fields={"authority_id": str(authority_id), "title": "Merkblatt"},
        old_paths=set(),
    )


async def read_storage_paths(engine: AsyncEngine) -> set[str | None]:
    """Read the storage path of every source in the TestDB.

    Args:
        engine: The engine for the TestDB.

    Returns:
        The paths; `None` stands for a source without a file.
    """
    async with engine.connect() as connection:
        return set(await connection.scalars(select(KnowledgeSource.storage_path)))


async def count_sources(engine: AsyncEngine) -> int:
    """Count all sources in the TestDB.

    Args:
        engine: The engine for the TestDB.

    Returns:
        The number of sources.
    """
    async with engine.connect() as connection:
        result = await connection.execute(
            select(func.count()).select_from(KnowledgeSource)
        )
        return result.scalar_one()


def build_pdf_with_exact_size(byte_count: int) -> bytes:
    """Build a valid PDF that has exactly this many bytes.

    Args:
        byte_count: The size, about 10 MB. The length of the padding always
            needs eight digits then, so the rest of the file never changes.

    Returns:
        The bytes of the PDF.
    """

    def build_with_padding(padding_length: int) -> bytes:
        padding = b"<</Length %d>>\nstream\n%s\nendstream" % (
            padding_length,
            b"\x00" * padding_length,
        )
        return write_pdf(build_pdf_objects(more_objects={100: padding}))

    first_try_length = byte_count - 100_000
    missing_bytes = byte_count - len(build_with_padding(first_try_length))
    return build_with_padding(first_try_length + missing_bytes)
