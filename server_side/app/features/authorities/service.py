"""Business rules of the `authorities` feature (ARCHITECTURE §5).

Other features read authorities only through this module (DATA_MODEL §10).
"""

from collections.abc import Collection
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authorities import repository
from app.features.authorities.exceptions import AuthorityNotFoundError


@dataclass(frozen=True, kw_only=True)
class AuthoritySummary:
    """The id and the name of one authority, for other features."""

    id: UUID
    display_name: str


async def require_active_authority_by_id(
    database_session: AsyncSession, authority_id: UUID
) -> AuthoritySummary:
    """Return the summary of one active authority (API_DESIGN §4.3).

    Args:
        database_session: The session of the current request.
        authority_id: The authority id.

    Returns:
        The summary of the active authority.

    Raises:
        AuthorityNotFoundError: The authority is unknown or not active.
    """
    authority = await repository.get_active_authority_by_id(
        database_session, authority_id
    )
    if authority is None:
        raise AuthorityNotFoundError
    return AuthoritySummary(id=authority.id, display_name=authority.display_name)


async def get_authority_summaries_by_ids(
    database_session: AsyncSession, authority_ids: Collection[UUID]
) -> dict[UUID, AuthoritySummary]:
    """Return the summaries of these authorities, active or not (MEMORY D-201).

    Args:
        database_session: The session of the current request.
        authority_ids: The authority ids; an id without a row is left out.

    Returns:
        The summaries, keyed by the authority id.
    """
    authorities = await repository.get_authorities_by_ids(
        database_session, authority_ids
    )
    return {
        authority.id: AuthoritySummary(
            id=authority.id, display_name=authority.display_name
        )
        for authority in authorities
    }
