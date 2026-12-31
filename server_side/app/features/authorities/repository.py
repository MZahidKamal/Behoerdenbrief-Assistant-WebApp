"""Database queries of the `authorities` feature (ARCHITECTURE §5)."""

from collections.abc import Collection, Mapping
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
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


async def get_authority_by_id(
    database_session: AsyncSession, authority_id: UUID
) -> Authority | None:
    """Load one authority by its id, active or not.

    Args:
        database_session: The session of the current request.
        authority_id: The authority id.

    Returns:
        The authority, or `None` when no row has this id.
    """
    return await database_session.scalar(
        select(Authority).where(Authority.id == authority_id)
    )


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


async def list_all_authorities(database_session: AsyncSession) -> list[Authority]:
    """Load all authorities, active or not (API_DESIGN §5.2).

    Args:
        database_session: The session of the current request.

    Returns:
        All authorities, in no fixed order.
    """
    authorities = await database_session.scalars(select(Authority))
    return list(authorities)


async def list_authorities_by_ids(
    database_session: AsyncSession, authority_ids: Collection[UUID]
) -> list[Authority]:
    """Load the authorities with these ids, active or not.

    Args:
        database_session: The session of the current request.
        authority_ids: The authority ids.

    Returns:
        The found authorities, in no fixed order.
    """
    authorities = await database_session.scalars(
        select(Authority).where(Authority.id.in_(authority_ids))
    )
    return list(authorities)


_DISPLAY_NAME_UNIQUE_INDEX_NAME = "uq_authorities_display_name_case_insensitive"


async def create_authority(
    database_session: AsyncSession,
    *,
    display_name: str,
    description: str | None,
    alternative_names: list[str],
    is_active: bool,
) -> Authority | None:
    """Save a new authority (API_DESIGN §5.2).

    A savepoint holds the INSERT, so a name that exists already undoes only
    the INSERT, and the session stays usable (MEMORY D-201).

    Args:
        database_session: The session of the current request.
        display_name: The name, already trimmed.
        description: The description, already trimmed, or `None`.
        alternative_names: The other names, each already trimmed.
        is_active: Whether the authority is offered to users and the AI.

    Returns:
        The new authority, or `None` when another authority has this name,
        case ignored.

    Raises:
        IntegrityError: Another constraint fails.
    """
    authority = Authority(
        display_name=display_name,
        description=description,
        alternative_names=alternative_names,
        is_active=is_active,
    )
    try:
        async with database_session.begin_nested():
            database_session.add(authority)
            await database_session.flush()
    except IntegrityError as error:
        # `error.orig` holds only the database message; `str(error)` would
        # also hold the SQL parameters. Neither text is logged.
        if _DISPLAY_NAME_UNIQUE_INDEX_NAME not in str(error.orig):
            raise
        return None
    return authority


async def get_authority_id_by_name(
    database_session: AsyncSession, display_name: str
) -> UUID:
    """Find the authority that already has this name, case ignored.

    The seed calls it only after `create_authority` returned `None`.

    Args:
        database_session: The session of the seed.
        display_name: The name to look for.

    Returns:
        The id of the authority, active or not.

    Raises:
        NoResultFound: No authority has this name.
    """
    authority_ids = await database_session.scalars(
        select(Authority.id).where(
            func.lower(Authority.display_name) == func.lower(display_name)
        )
    )
    return authority_ids.one()


async def get_authority_by_id_for_update(
    database_session: AsyncSession, authority_id: UUID
) -> Authority | None:
    """Load one authority, active or not, and lock its row (API_DESIGN §5.2).

    `FOR UPDATE` holds the row until the transaction of the request ends, so a
    parallel change cannot make the old values of the audit entry wrong.

    Args:
        database_session: The session of the current request.
        authority_id: The authority id.

    Returns:
        The authority, or `None` when no row has this id.
    """
    return await database_session.scalar(
        select(Authority).where(Authority.id == authority_id).with_for_update()
    )


async def update_authority(
    database_session: AsyncSession,
    *,
    authority: Authority,
    changed_values: Mapping[str, object],
) -> Authority | None:
    """Save new values of a loaded authority (API_DESIGN §5.2).

    A savepoint holds the UPDATE, so a name that another authority has
    already undoes only the UPDATE (MEMORY D-201). The model reads the new
    `updated_at` of the trigger back at once (`eager_defaults`).

    Args:
        database_session: The session that loaded the authority.
        authority: The loaded authority.
        changed_values: The new values by column name, already checked.

    Returns:
        The changed authority, or `None` when another authority has the new
        name, case ignored.

    Raises:
        IntegrityError: Another constraint fails.
    """
    try:
        async with database_session.begin_nested():
            for column_name, new_value in changed_values.items():
                setattr(authority, column_name, new_value)
            await database_session.flush()
    except IntegrityError as error:
        # `error.orig` holds only the database message; `str(error)` would
        # also hold the SQL parameters. Neither text is logged.
        if _DISPLAY_NAME_UNIQUE_INDEX_NAME not in str(error.orig):
            raise
        return None
    return authority
