"""Admin routes of the `knowledge` feature (API_DESIGN §5.3).

The app includes this router with the prefix `/api/v1/admin` (API_DESIGN §5).
Every route needs an admin with the second factor.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.dependencies import AdminUser, DatabaseSession
from app.core.pagination import (
    PaginatedResponse,
    PaginationParameters,
    get_pagination_parameters,
)
from app.features.knowledge import service
from app.features.knowledge.constants import IndexingStatus
from app.features.knowledge.schemas import KnowledgeSourceResponse

router = APIRouter(tags=["admin"])


@router.get("/knowledge-sources", operation_id="list_knowledge_sources")
async def list_knowledge_sources(
    admin_user: AdminUser,
    database_session: DatabaseSession,
    pagination: Annotated[PaginationParameters, Depends(get_pagination_parameters)],
    authority_id: UUID | None = None,
    indexing_status: IndexingStatus | None = None,
) -> PaginatedResponse[KnowledgeSourceResponse]:
    """List knowledge sources, the newest first (API_DESIGN §5.3).

    Access: Admin. `text_content` is always `null` here; the route for one
    source returns it. An unknown authority gives an empty list. This view
    writes no audit entry (API_DESIGN §5).

    Args:
        admin_user: The admin account and its checked token; only the access
            check needs it.
        database_session: The session of the request.
        pagination: The page that the admin wants.
        authority_id: Only sources of this authority.
        indexing_status: Only sources with this status.

    Returns:
        One page of the sources.
    """
    source_page = await service.list_sources(
        database_session,
        authority_id=authority_id,
        indexing_status=indexing_status,
        pagination=pagination,
    )
    return PaginatedResponse[KnowledgeSourceResponse].create(
        items=[
            KnowledgeSourceResponse.model_validate(admin_source, from_attributes=True)
            for admin_source in source_page.knowledge_sources
        ],
        total_items=source_page.total_items,
        pagination=pagination,
    )


@router.get(
    "/knowledge-sources/{knowledge_source_id}",
    operation_id="get_knowledge_source_by_id",
)
async def get_knowledge_source_by_id(
    knowledge_source_id: UUID,
    admin_user: AdminUser,
    database_session: DatabaseSession,
) -> KnowledgeSourceResponse:
    """Return one knowledge source with its text (API_DESIGN §5.3).

    Access: Admin. The frontend asks this route again and again while the
    source is `pending` or `processing` (API_DESIGN §1.7). It writes no audit
    entry. An unknown id gives `404 not_found`.

    Args:
        knowledge_source_id: The id of the source.
        admin_user: The admin account and its checked token; only the access
            check needs it.
        database_session: The session of the request.

    Returns:
        The source.
    """
    admin_source = await service.get_source(database_session, knowledge_source_id)
    return KnowledgeSourceResponse.model_validate(admin_source, from_attributes=True)
