"""Database queries of the `authorities` feature (ARCHITECTURE §5)."""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authorities.models import Authority


async def get_active_authority_by_id(
    database_session: AsyncSession, authority_id: UUID
) -> Authority | None:
    """Load one active authority by its id.

    Args:
        database_session: The session of the current request.
        authority_id: The authority id.

    Returns:
        The authority, or `None` when no active row has this id.
    """
    return await database_session.scalar(
        select(Authority).where(
            Authority.id == authority_id, Authority.is_active.is_(True)
        )
    )


async def get_authorities_by_ids(
    database_session: AsyncSession, authority_ids: Collection[UUID]
) -> list[Authority]:
    """Load the authorities with these ids, active or not (MEMORY D-201).

    Args:
        database_session: The session of the current request.
        authority_ids: The authority ids; an id without a row is left out.

    Returns:
        The found authorities, in no fixed order.
    """
    authorities = await database_session.scalars(
        select(Authority).where(Authority.id.in_(authority_ids))
    )
    return list(authorities)


async def list_active_authorities(database_session: AsyncSession) -> list[Authority]:
    """Load all active authorities (API_DESIGN §4.4).

    Args:
        database_session: The session of the current request.

    Returns:
        The active authorities, in no fixed order.
    """
    authorities = await database_session.scalars(
        select(Authority).where(Authority.is_active.is_(True))
    )
    return list(authorities)
