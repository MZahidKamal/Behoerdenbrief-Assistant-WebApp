"""Admin routes of the `authorities` feature (API_DESIGN §5.2).

The app includes this router with the prefix `/api/v1/admin` (API_DESIGN §5).
"""

from uuid import UUID

from fastapi import APIRouter, status

from app.core.dependencies import AdminUser, DatabaseSession
from app.features.admin import repository as admin_repository
from app.features.authorities import service
from app.features.authorities.schemas import (
    AdminAuthorityListResponse,
    AdminAuthorityResponse,
    AuthorityChangeRequest,
    AuthorityCreateRequest,
)

router = APIRouter(tags=["admin"])


@router.get("/authorities", operation_id="list_all_authorities")
async def read_all_authorities(
    admin_user: AdminUser, database_session: DatabaseSession
) -> AdminAuthorityListResponse:
    """List all authorities, active or not (API_DESIGN §5.2).

    Access: Admin. This view writes no audit entry: only changes and the
    views of the users and invoices overviews do (API_DESIGN §5).

    Args:
        admin_user: The admin account and its checked token; only the access
            check needs it.
        database_session: The session of the request.

    Returns:
        All authorities, sorted by name, case ignored, then by id.
    """
    admin_authorities = await service.list_all_authorities(database_session)
    return AdminAuthorityListResponse(
        items=[
            AdminAuthorityResponse.model_validate(admin_authority, from_attributes=True)
            for admin_authority in admin_authorities
        ]
    )


@router.post(
    "/authorities",
    status_code=status.HTTP_201_CREATED,
    operation_id="create_authority",
)
async def create_authority(
    authority_create_request: AuthorityCreateRequest,
    admin_user: AdminUser,
    database_session: DatabaseSession,
) -> AdminAuthorityResponse:
    """Add an authority (API_DESIGN §5.2).

    Access: Admin. The new authority and its audit entry are saved in the
    same database transaction (PRD AD-13). A name that another authority
    has already, case ignored, gives `409 authority_name_exists`.

    Args:
        authority_create_request: The checked and trimmed values.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.

    Returns:
        The new authority.
    """
    admin_authority = await service.create_authority(
        database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.user.id,
        new_authority=service.NewAuthority(
            display_name=authority_create_request.display_name,
            description=authority_create_request.description,
            alternative_names=authority_create_request.alternative_names,
            is_active=authority_create_request.is_active,
        ),
    )
    return AdminAuthorityResponse.model_validate(admin_authority, from_attributes=True)


@router.patch("/authorities/{authority_id}", operation_id="update_authority")
async def update_authority(
    authority_id: UUID,
    authority_change_request: AuthorityChangeRequest,
    admin_user: AdminUser,
    database_session: DatabaseSession,
) -> AdminAuthorityResponse:
    """Change, activate or deactivate an authority (API_DESIGN §5.2).

    Access: Admin. Authorities are never deleted, only deactivated. A missing
    field keeps its value; `description: null` removes the description. The
    change and its audit entry are saved in the same database transaction
    (PRD AD-13); a request that changes no value writes nothing. An unknown
    id gives `404 not_found`; a name that another authority has already,
    case ignored, gives `409 authority_name_exists`.

    Args:
        authority_id: The id of the authority to change.
        authority_change_request: The checked and trimmed values.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.

    Returns:
        The authority after the change.
    """
    admin_authority = await service.update_authority(
        database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.user.id,
        authority_id=authority_id,
        authority_change=service.AuthorityChange(
            display_name=authority_change_request.display_name,
            description=authority_change_request.description,
            description_is_sent=(
                "description" in authority_change_request.model_fields_set
            ),
            alternative_names=authority_change_request.alternative_names,
            is_active=authority_change_request.is_active,
        ),
    )
    return AdminAuthorityResponse.model_validate(admin_authority, from_attributes=True)
