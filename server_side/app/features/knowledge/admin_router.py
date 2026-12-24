"""Admin routes of the `knowledge` feature (API_DESIGN §5.3, §5.4).

The app includes this router with the prefix `/api/v1/admin` (API_DESIGN §5).
Every route needs an admin with the second factor.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.core.dependencies import AdminUser, DatabaseSession
from app.core.pagination import (
    PaginatedResponse,
    PaginationParameters,
    get_pagination_parameters,
)
from app.features.admin import repository as admin_repository
from app.features.knowledge import application_settings_service, service
from app.features.knowledge.constants import IndexingStatus
from app.features.knowledge.schemas import (
    ApplicationSettingsResponse,
    ApplicationSettingsUpdateRequest,
    KnowledgeSourceCreateRequest,
    KnowledgeSourceResponse,
    KnowledgeSourceUpdateRequest,
)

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


@router.post(
    "/knowledge-sources",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="create_knowledge_source",
)
async def create_knowledge_source(
    source_create_request: KnowledgeSourceCreateRequest,
    admin_user: AdminUser,
    database_session: DatabaseSession,
) -> KnowledgeSourceResponse:
    """Add a text or URL source to an authority (API_DESIGN §5.3).

    Access: Admin. The authority may be inactive. The new source is `pending`,
    and the answer does not repeat the text. The source and its audit entry are
    saved in the same database transaction (PRD AD-13). An unknown authority
    gives `422 authority_not_found`, a content of another type gives
    `422 field_not_allowed_for_source_type`, and an address that the authority
    has already gives `409 knowledge_source_url_exists`.

    Args:
        source_create_request: The checked values, with the address in its
            fixed form.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.

    Returns:
        The new source.
    """
    admin_source = await service.create_source(
        database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.user.id,
        new_source=service.NewKnowledgeSource(
            authority_id=source_create_request.authority_id,
            source_type=source_create_request.source_type,
            title=source_create_request.title,
            source_url=source_create_request.source_url,
            text_content=source_create_request.text_content,
        ),
    )
    return KnowledgeSourceResponse.model_validate(admin_source, from_attributes=True)


@router.patch(
    "/knowledge-sources/{knowledge_source_id}",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="update_knowledge_source",
)
async def update_knowledge_source(
    knowledge_source_id: UUID,
    source_update_request: KnowledgeSourceUpdateRequest,
    admin_user: AdminUser,
    database_session: DatabaseSession,
) -> KnowledgeSourceResponse:
    """Change a knowledge source and index it again (API_DESIGN §5.3).

    Access: Admin. Only the sent fields change. After a real change, the old
    chunks are gone and the source is `pending` again. The same values write
    nothing. The change and its audit entry are saved in the same database
    transaction (PRD AD-13). An unknown id gives `404 not_found`, a source that
    is `processing` gives `409 invalid_state`, a content of another type gives
    `422 field_not_allowed_for_source_type`, and an address that the authority
    has already gives `409 knowledge_source_url_exists`.

    Args:
        knowledge_source_id: The id of the source.
        source_update_request: The checked values, with the address in its
            fixed form.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.

    Returns:
        The source after the change, without its text.
    """
    admin_source = await service.change_source(
        database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.user.id,
        knowledge_source_id=knowledge_source_id,
        source_change=service.KnowledgeSourceChange(
            title=source_update_request.title,
            source_url=source_update_request.source_url,
            text_content=source_update_request.text_content,
        ),
    )
    return KnowledgeSourceResponse.model_validate(admin_source, from_attributes=True)


@router.delete(
    "/knowledge-sources/{knowledge_source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_knowledge_source",
)
async def delete_knowledge_source(
    knowledge_source_id: UUID,
    admin_user: AdminUser,
    database_session: DatabaseSession,
) -> None:
    """Delete a knowledge source with its chunks (API_DESIGN §5.3).

    Access: Admin. It works in every status and cannot be undone. The token
    usages of the source stay. The source is deleted and logged in the same
    database transaction (PRD AD-13). An unknown id gives `404 not_found`.

    Args:
        knowledge_source_id: The id of the source.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.
    """
    await service.delete_source(
        database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.user.id,
        knowledge_source_id=knowledge_source_id,
    )


@router.get("/settings", operation_id="get_application_settings")
async def get_application_settings(
    admin_user: AdminUser,
    database_session: DatabaseSession,
) -> ApplicationSettingsResponse:
    """Return the global settings (API_DESIGN §5.4).

    Access: Admin. Without a saved value, the re-crawl interval is 30 days.

    Args:
        admin_user: The admin account; the check needs it, the answer does not.
        database_session: The session of the request.

    Returns:
        The settings.
    """
    return ApplicationSettingsResponse(
        recrawl_interval_days=(
            await application_settings_service.get_recrawl_interval_days(
                database_session
            )
        )
    )


@router.patch("/settings", operation_id="update_application_settings")
async def update_application_settings(
    settings_update_request: ApplicationSettingsUpdateRequest,
    admin_user: AdminUser,
    database_session: DatabaseSession,
) -> ApplicationSettingsResponse:
    """Change the global settings (API_DESIGN §5.4).

    Access: Admin. A new interval applies when the next crawl of a web page is
    planned. The change and its audit entry are saved in the same database
    transaction (PRD AD-13). The same value and an empty body write nothing.

    Args:
        settings_update_request: The checked values.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.

    Returns:
        The settings after the change.
    """
    return ApplicationSettingsResponse(
        recrawl_interval_days=(
            await application_settings_service.change_recrawl_interval_days(
                database_session,
                admin_audit_repository=admin_repository,
                admin_user_id=admin_user.user.id,
                new_interval_days=settings_update_request.recrawl_interval_days,
            )
        )
    )
