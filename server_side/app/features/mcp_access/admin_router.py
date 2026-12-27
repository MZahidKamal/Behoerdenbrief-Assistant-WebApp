"""Admin routes of the `mcp_access` feature (API_DESIGN §5.9).

The app includes this router with the prefix `/api/v1/admin` (API_DESIGN §5).
Every route needs an admin with the second factor.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from fastapi.exceptions import RequestValidationError

from app.core.date_and_time import Clock
from app.core.dependencies import AdminUser, DatabaseSession, get_clock
from app.core.exceptions import FieldErrorCode
from app.core.pagination import (
    PaginatedResponse,
    PaginationParameters,
    get_pagination_parameters,
)
from app.features.admin import repository as admin_repository
from app.features.mcp_access import service
from app.features.mcp_access.schemas import (
    McpAccessTokenCreatedResponse,
    McpAccessTokenCreateRequest,
    McpAccessTokenResponse,
)

router = APIRouter(tags=["admin"])


def _require_future_expiry(expires_at: datetime | None, clock: Clock) -> None:
    # Field validation, not a business rule (RULES §4.1): a schema cannot get
    # the clock of the app (MEMORY D-189).
    if expires_at is not None and expires_at <= clock.now():
        raise RequestValidationError(
            [
                {
                    "type": FieldErrorCode.OUT_OF_RANGE,
                    "loc": ("body", "expires_at"),
                    "msg": "The time must be later than now.",
                }
            ]
        )


@router.get("/mcp-access-tokens", operation_id="list_mcp_access_tokens")
async def list_mcp_access_tokens(
    admin_user: AdminUser,
    database_session: DatabaseSession,
    pagination: Annotated[PaginationParameters, Depends(get_pagination_parameters)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> PaginatedResponse[McpAccessTokenResponse]:
    """List the MCP access tokens, the newest first (API_DESIGN §5.9).

    Access: Admin. The list has the revoked and expired tokens too, and never
    the full token. This view writes no audit entry (API_DESIGN §5).

    Args:
        admin_user: The admin account and its checked token; only the access
            check needs it.
        database_session: The session of the request.
        pagination: The page that the admin wants.
        clock: Tells "now" for `is_valid`.

    Returns:
        One page of the access tokens.
    """
    token_page = await service.list_access_tokens(
        database_session, pagination=pagination, clock=clock
    )
    return PaginatedResponse[McpAccessTokenResponse].create(
        items=[
            McpAccessTokenResponse.model_validate(access_token, from_attributes=True)
            for access_token in token_page.access_tokens
        ],
        total_items=token_page.total_items,
        pagination=pagination,
    )


@router.post(
    "/mcp-access-tokens",
    status_code=status.HTTP_201_CREATED,
    operation_id="create_mcp_access_token",
)
async def create_mcp_access_token(
    create_request: McpAccessTokenCreateRequest,
    admin_user: AdminUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
) -> McpAccessTokenCreatedResponse:
    """Create an MCP access token for a partner (API_DESIGN §5.9).

    Access: Admin. Only this answer has the full token; nobody can read it again
    later. The new token and its audit entry are saved in the same database
    transaction (PRD AD-13).

    Args:
        create_request: The checked values. Without `expires_at` the token is
            valid until it is revoked.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.
        clock: Tells "now" for the check of `expires_at`.

    Returns:
        The new access token with the full token.
    """
    _require_future_expiry(create_request.expires_at, clock)
    created_token = await service.create_access_token(
        database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.user.id,
        partner_name=create_request.partner_name,
        expires_at=create_request.expires_at,
        clock=clock,
    )
    token_response = McpAccessTokenResponse.model_validate(
        created_token.admin_view, from_attributes=True
    )
    return McpAccessTokenCreatedResponse(
        **token_response.model_dump(), token=created_token.token
    )


@router.post(
    "/mcp-access-tokens/{mcp_access_token_id}/revoke",
    operation_id="revoke_mcp_access_token",
)
async def revoke_mcp_access_token(
    mcp_access_token_id: UUID,
    admin_user: AdminUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
) -> McpAccessTokenResponse:
    """Revoke an MCP access token (API_DESIGN §5.9).

    Access: Admin. The token stops working at once, and a revoke is never taken
    back. An expired token can still be revoked. The change and its audit entry
    are saved in the same database transaction (PRD AD-13). An unknown id gives
    `404 not_found`, a token that is revoked already `409 invalid_state`.

    Args:
        mcp_access_token_id: The id of the access token.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.
        clock: Tells the time of the revoke.

    Returns:
        The access token after the change, without the full token.
    """
    access_token = await service.revoke_access_token(
        database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.user.id,
        token_id=mcp_access_token_id,
        clock=clock,
    )
    return McpAccessTokenResponse.model_validate(access_token, from_attributes=True)
