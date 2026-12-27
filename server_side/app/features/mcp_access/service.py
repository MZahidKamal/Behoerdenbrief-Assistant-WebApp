"""Business rules of the MCP access tokens (SECURITY §10a.2, API_DESIGN §5.9).

An access token lets the AI client of a partner use our MCP server. Only its
SHA-256 hash and its first 8 characters are stored. A token is 32 random bytes,
so nobody can guess it, and the hash needs no secret key.

No function commits: the caller owns the transaction. No log line and no error
holds a token, a hash or the reason why a token was refused.
"""

import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import Clock
from app.core.pagination import PaginationParameters
from app.features.admin.constants import AdminAuditActionType
from app.features.admin.service import (
    AdminAuditRepository,
    FieldChange,
    record_admin_action,
)
from app.features.mcp_access import repository
from app.features.mcp_access.constants import (
    LAST_USE_WRITE_INTERVAL,
    MCP_ACCESS_TOKEN_FORM,
    MCP_ACCESS_TOKEN_PREFIX_CHARACTERS,
    MCP_ACCESS_TOKEN_RANDOM_BYTES,
)
from app.features.mcp_access.exceptions import (
    McpAccessTokenAlreadyRevokedError,
    McpAccessTokenNotFoundError,
    McpAccessTokenRefusedError,
)
from app.features.mcp_access.models import McpAccessToken


@dataclass(frozen=True, kw_only=True)
class AdminMcpAccessToken:
    """One access token in the admin view, without the token and its hash."""

    id: UUID
    partner_name: str
    token_prefix: str
    expires_at: datetime | None
    revoked_at: datetime | None
    last_used_at: datetime | None
    is_valid: bool
    created_at: datetime


@dataclass(frozen=True, kw_only=True)
class CreatedMcpAccessToken:
    """A new access token. Only here the full token exists.

    Attributes:
        admin_view: What the list shows too.
        token: The full token. `repr` does not show it.
    """

    admin_view: AdminMcpAccessToken
    token: str = field(repr=False)


@dataclass(frozen=True, kw_only=True)
class AdminMcpAccessTokenPage:
    """One page of the access tokens and the number of all of them."""

    access_tokens: list[AdminMcpAccessToken]
    total_items: int


def is_token_valid(
    *, expires_at: datetime | None, revoked_at: datetime | None, now: datetime
) -> bool:
    """Tell whether a stored token can be used (DATA_MODEL §3.11).

    The check of a request and the admin list both use this function, so the
    list can never say something else than the check.

    Args:
        expires_at: The end time, or `None` for a token without one.
        revoked_at: The time of the revoke, or `None`.
        now: The current time, from the app clock.

    Returns:
        `True` when the token is not revoked and its end time is later than now.
        At exactly the end time it is no longer valid.
    """
    return revoked_at is None and (expires_at is None or expires_at > now)


async def create_access_token(
    database_session: AsyncSession,
    *,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    partner_name: str,
    expires_at: datetime | None,
    clock: Clock,
) -> CreatedMcpAccessToken:
    """Create an access token and its audit entry together (PRD AD-13, AD-14).

    One partner can have several tokens: a partner gets the new one before the
    old one is revoked.

    Args:
        database_session: The session of the current request.
        admin_audit_repository: The audit write: the module
            `app.features.admin.repository` or a fake.
        admin_user_id: The id of the admin who acts.
        partner_name: The checked and trimmed name.
        expires_at: The checked end time, or `None`.
        clock: Tells "now" for the validity in the answer.

    Returns:
        The new row and the full token. Show the token once and never log it.
    """
    token = secrets.token_urlsafe(MCP_ACCESS_TOKEN_RANDOM_BYTES)
    access_token = await repository.add_token(
        database_session,
        McpAccessToken(
            partner_name=partner_name,
            token_hash=_build_token_hash(token),
            token_prefix=token[:MCP_ACCESS_TOKEN_PREFIX_CHARACTERS],
            # Always UTC in the answer and in the audit entry (API_DESIGN §1.4).
            expires_at=None if expires_at is None else expires_at.astimezone(UTC),
            created_by_admin_user_id=admin_user_id,
        ),
    )
    # Never the token, the hash or the prefix (SECURITY §12).
    await record_admin_action(
        database_session,
        admin_audit_repository=admin_audit_repository,
        admin_user_id=admin_user_id,
        action_type=AdminAuditActionType.CREATE,
        target_model=McpAccessToken,
        target_id=access_token.id,
        field_changes={
            "partner_name": FieldChange(
                old_value=None, new_value=access_token.partner_name
            ),
            "expires_at": FieldChange(
                old_value=None, new_value=_format_time(access_token.expires_at)
            ),
        },
    )
    return CreatedMcpAccessToken(
        admin_view=_build_admin_view(access_token, clock.now()), token=token
    )


async def check_access_token(
    database_session: AsyncSession, presented_token: str, *, clock: Clock
) -> UUID:
    """Check the token that a client sent (SECURITY §10a.2).

    Args:
        database_session: The session of the caller.
        presented_token: The text from the request, with any content.
        clock: Tells "now" for the end time; never the time of the database.

    Returns:
        The id of the token, for its limits, its usage and its last use.

    Raises:
        McpAccessTokenRefusedError: The text is no token of ours, or the token is
            unknown, revoked or expired. The error never tells which.
    """
    if MCP_ACCESS_TOKEN_FORM.fullmatch(presented_token) is None:
        raise McpAccessTokenRefusedError
    access_token = await repository.get_token_by_hash(
        database_session, _build_token_hash(presented_token)
    )
    if access_token is None or not is_token_valid(
        expires_at=access_token.expires_at,
        revoked_at=access_token.revoked_at,
        now=clock.now(),
    ):
        raise McpAccessTokenRefusedError
    return access_token.id


async def record_access_token_use(
    database_session: AsyncSession, token_id: UUID, *, clock: Clock
) -> None:
    """Save when a token was used, at most once a minute (DATA_MODEL §3.11).

    The saved time never goes back, and a revoked token is not touched.

    Args:
        database_session: The session of the caller.
        token_id: The id from `check_access_token`.
        clock: Tells "now".
    """
    now = clock.now()
    await repository.update_last_used_at(
        database_session,
        token_id,
        used_at=now,
        outdated_before=now - LAST_USE_WRITE_INTERVAL,
    )


async def list_access_tokens(
    database_session: AsyncSession, *, pagination: PaginationParameters, clock: Clock
) -> AdminMcpAccessTokenPage:
    """Return one page of the access tokens, the newest first (API_DESIGN §5.9).

    Args:
        database_session: The session of the current request.
        pagination: The page that the admin wants.
        clock: Tells "now" for `is_valid`.

    Returns:
        The page, with the revoked and expired tokens.
    """
    total_items = await repository.count_tokens(database_session)
    if pagination.is_beyond_last_page(total_items):
        return AdminMcpAccessTokenPage(access_tokens=[], total_items=total_items)
    access_tokens = await repository.list_tokens(
        database_session, offset=pagination.offset, limit=pagination.limit
    )
    now = clock.now()
    return AdminMcpAccessTokenPage(
        access_tokens=[
            _build_admin_view(access_token, now) for access_token in access_tokens
        ],
        total_items=total_items,
    )


async def revoke_access_token(
    database_session: AsyncSession,
    *,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    token_id: UUID,
    clock: Clock,
) -> AdminMcpAccessToken:
    """Revoke an access token and save the audit entry together (PRD AD-13, AD-14).

    An expired token can still be revoked. A revoke is never taken back.

    Args:
        database_session: The session of the current request.
        admin_audit_repository: The audit write: the module
            `app.features.admin.repository` or a fake.
        admin_user_id: The id of the admin who acts.
        token_id: The id from the request.
        clock: Tells the time of the revoke.

    Returns:
        The token after the change.

    Raises:
        McpAccessTokenNotFoundError: No token has this id.
        McpAccessTokenAlreadyRevokedError: The token was revoked before.
    """
    now = clock.now()
    access_token = await repository.revoke_token(
        database_session, token_id, revoked_at=now
    )
    if access_token is None:
        if await repository.has_token(database_session, token_id):
            raise McpAccessTokenAlreadyRevokedError
        raise McpAccessTokenNotFoundError
    await record_admin_action(
        database_session,
        admin_audit_repository=admin_audit_repository,
        admin_user_id=admin_user_id,
        action_type=AdminAuditActionType.UPDATE,
        target_model=McpAccessToken,
        target_id=token_id,
        field_changes={
            "revoked_at": FieldChange(
                old_value=None, new_value=_format_time(access_token.revoked_at)
            )
        },
    )
    return _build_admin_view(access_token, now)


def _build_token_hash(token: str) -> str:
    # The form allows only ASCII signs.
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _format_time(moment: datetime | None) -> str | None:
    # The audit entry is JSON, which has no type for a time.
    return None if moment is None else moment.isoformat()


def _build_admin_view(
    access_token: McpAccessToken, now: datetime
) -> AdminMcpAccessToken:
    return AdminMcpAccessToken(
        id=access_token.id,
        partner_name=access_token.partner_name,
        token_prefix=access_token.token_prefix,
        expires_at=access_token.expires_at,
        revoked_at=access_token.revoked_at,
        last_used_at=access_token.last_used_at,
        is_valid=is_token_valid(
            expires_at=access_token.expires_at,
            revoked_at=access_token.revoked_at,
            now=now,
        ),
        created_at=access_token.created_at,
    )
