"""Routes of the `authorities` feature for users (API_DESIGN §4.4)."""

from fastapi import APIRouter

from app.core.dependencies import CurrentUser, DatabaseSession
from app.features.authorities import service
from app.features.authorities.schemas import (
    AuthorityListResponse,
    AuthorityResponse,
)

router = APIRouter(tags=["authorities"])


@router.get("/authorities", operation_id="list_active_authorities")
async def read_active_authorities(
    current_user: CurrentUser, database_session: DatabaseSession
) -> AuthorityListResponse:
    """List the active authorities (API_DESIGN §4.4).

    Access: User. The frontend uses the list when a user changes the
    authority of a letter; an upload needs no authority (PRD U-08, E-09).

    Args:
        current_user: The account and its checked token; only the access
            check needs it.
        database_session: The session of the request.

    Returns:
        The active authorities, sorted by name, case ignored, then by id.
    """
    active_authorities = await service.list_active_authorities(database_session)
    return AuthorityListResponse(
        items=[
            AuthorityResponse.model_validate(active_authority, from_attributes=True)
            for active_authority in active_authorities
        ]
    )
