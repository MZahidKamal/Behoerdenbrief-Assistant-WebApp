"""Queries of the `mcp_access` feature (RULES §4.1).

No function commits: the caller owns the transaction.
"""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.mcp_access.models import McpAccessToken


async def add_token(
    database_session: AsyncSession, access_token: McpAccessToken
) -> McpAccessToken:
    """Insert one access token.

    Args:
        database_session: The session of the caller.
        access_token: The new row, with the hash and never with the token.

    Returns:
        The same row with the values that the database sets.
    """
    database_session.add(access_token)
    await database_session.flush()
    return access_token


async def get_token_by_hash(
    database_session: AsyncSession, token_hash: str
) -> McpAccessToken | None:
    """Find the row of a token, also when it is revoked or expired.

    Args:
        database_session: The session of the caller.
        token_hash: The SHA-256 hash in hex.

    Returns:
        The row, or `None`.
    """
    return await database_session.scalar(
        select(McpAccessToken)
        .where(McpAccessToken.token_hash == token_hash)
        # A revoke of another session must count, also when this session has
        # read the row before.
        .execution_options(populate_existing=True)
    )


async def update_last_used_at(
    database_session: AsyncSession,
    token_id: UUID,
    *,
    used_at: datetime,
    outdated_before: datetime,
) -> None:
    """Save the last use, but only when the saved time is empty or outdated.

    One statement: when two requests come together, the second one waits, reads
    the new time and writes nothing.

    Args:
        database_session: The session of the caller.
        token_id: The id of the token.
        used_at: The time of this use.
        outdated_before: A saved time before this moment is replaced.
    """
    await database_session.execute(
        update(McpAccessToken)
        .where(
            McpAccessToken.id == token_id,
            McpAccessToken.revoked_at.is_(None),
            or_(
                McpAccessToken.last_used_at.is_(None),
                McpAccessToken.last_used_at < outdated_before,
            ),
        )
        .values(last_used_at=used_at)
        .execution_options(synchronize_session=False)
    )


async def count_tokens(database_session: AsyncSession) -> int:
    """Count all access tokens.

    Args:
        database_session: The session of the caller.

    Returns:
        The number, with the revoked and expired tokens.
    """
    result = await database_session.execute(
        select(func.count()).select_from(McpAccessToken)
    )
    return result.scalar_one()


async def list_tokens(
    database_session: AsyncSession, *, offset: int, limit: int
) -> Sequence[McpAccessToken]:
    """Read one page of the access tokens, the newest first.

    Args:
        database_session: The session of the caller.
        offset: How many rows come before the page.
        limit: The most rows of the page.

    Returns:
        The rows. With equal times the id decides, so no row is on two pages.
    """
    tokens = await database_session.scalars(
        select(McpAccessToken)
        .order_by(McpAccessToken.created_at.desc(), McpAccessToken.id)
        .offset(offset)
        .limit(limit)
    )
    return tokens.all()


async def revoke_token(
    database_session: AsyncSession, token_id: UUID, *, revoked_at: datetime
) -> McpAccessToken | None:
    """Revoke a token that is not revoked yet.

    One statement with its condition: of two clicks at the same moment, only one
    changes the row.

    Args:
        database_session: The session of the caller.
        token_id: The id of the token.
        revoked_at: The time of the revoke.

    Returns:
        The row after the change, or `None` when nothing was changed.
    """
    result = await database_session.scalars(
        update(McpAccessToken)
        .where(McpAccessToken.id == token_id, McpAccessToken.revoked_at.is_(None))
        .values(revoked_at=revoked_at)
        .returning(McpAccessToken),
        execution_options={"populate_existing": True},
    )
    return result.one_or_none()


async def has_token(database_session: AsyncSession, token_id: UUID) -> bool:
    """Tell whether a token with this id exists.

    Args:
        database_session: The session of the caller.
        token_id: The id from the request.

    Returns:
        Whether the row exists, revoked or not.
    """
    found_id = await database_session.scalar(
        select(McpAccessToken.id).where(McpAccessToken.id == token_id)
    )
    return found_id is not None
