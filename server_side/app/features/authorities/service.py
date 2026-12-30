"""Business rules of the `authorities` feature (ARCHITECTURE §5).

Other features read authorities only through this module (DATA_MODEL §10).
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.admin.constants import AdminAuditActionType
from app.features.admin.service import (
    AdminAuditRepository,
    FieldChange,
    record_admin_action,
)
from app.features.authorities import repository
from app.features.authorities.exceptions import (
    AuthorityNameExistsError,
    AuthorityNotFoundError,
    AuthorityToChangeNotFoundError,
)
from app.features.authorities.models import Authority
from app.features.knowledge.searchable_source_service import (
    SearchableSource,
    list_searchable_sources,
)
from app.features.knowledge.source_count_service import (
    count_knowledge_sources_by_authority,
)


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


async def require_authority_by_id(
    database_session: AsyncSession, authority_id: UUID
) -> AuthoritySummary:
    """Return the summary of one authority, active or not (API_DESIGN §5.3).

    Only for admin routes: an admin prepares the knowledge sources before the
    authority is activated. Users may see only active authorities.

    Args:
        database_session: The session of the current request.
        authority_id: The authority id.

    Returns:
        The summary of the authority.

    Raises:
        AuthorityNotFoundError: The authority is unknown.
    """
    authority = await repository.get_authority_by_id(database_session, authority_id)
    if authority is None:
        raise AuthorityNotFoundError
    return AuthoritySummary(id=authority.id, display_name=authority.display_name)


async def get_authority_summaries(
    database_session: AsyncSession, authority_ids: Collection[UUID]
) -> dict[UUID, AuthoritySummary]:
    """Return the summaries of several authorities, with one query for all.

    They can be inactive: a letter keeps its authority when an admin switches
    the authority off.

    Args:
        database_session: The session of the current request.
        authority_ids: The authority ids. An empty collection asks nothing.

    Returns:
        The summary per id. An unknown id is missing.
    """
    if not authority_ids:
        return {}
    authorities = await repository.list_authorities_by_ids(
        database_session, authority_ids
    )
    return {
        authority.id: AuthoritySummary(
            id=authority.id, display_name=authority.display_name
        )
        for authority in authorities
    }


@dataclass(frozen=True, kw_only=True)
class ActiveAuthority:
    """One active authority for users and AI tools (API_DESIGN §4.4, RAG §7.8).

    The route for users shows no other names; only the AI tool does.
    """

    id: UUID
    display_name: str
    alternative_names: tuple[str, ...]
    description: str | None


async def list_active_authorities(
    database_session: AsyncSession,
) -> list[ActiveAuthority]:
    """Return the active authorities in list order (API_DESIGN §4.4, RAG §7.8).

    The order is the name without case, then the id (MEMORY D-201).

    Args:
        database_session: The session of the current request.

    Returns:
        The active authorities, sorted.
    """
    authorities = await repository.list_active_authorities(database_session)
    active_authorities = [
        ActiveAuthority(
            id=authority.id,
            display_name=authority.display_name,
            alternative_names=tuple(authority.alternative_names),
            description=authority.description,
        )
        for authority in authorities
    ]
    return sorted(
        active_authorities,
        key=lambda active_authority: (
            active_authority.display_name.casefold(),
            active_authority.id,
        ),
    )


@dataclass(frozen=True, kw_only=True)
class ActiveAuthorityDetails:
    """One active authority with the sources that the search can use (RAG §7.8)."""

    display_name: str
    alternative_names: tuple[str, ...]
    description: str | None
    searchable_sources: tuple[SearchableSource, ...]


async def get_active_authority_details(
    database_session: AsyncSession,
    authority_id: UUID,
    *,
    embedding_model_name: str,
    now: datetime,
) -> ActiveAuthorityDetails:
    """Return one active authority with its searchable sources (RAG §7.8).

    Args:
        database_session: The session of the caller.
        authority_id: The authority id. It can come from a model.
        embedding_model_name: The full name of the current embedding model.
        now: The current time, for the age of web pages.

    Returns:
        The authority and its sources.

    Raises:
        AuthorityNotFoundError: The authority is unknown or not active.
    """
    authority = await repository.get_active_authority_by_id(
        database_session, authority_id
    )
    if authority is None:
        raise AuthorityNotFoundError
    searchable_sources = await list_searchable_sources(
        database_session,
        authority_ids=[authority_id],
        embedding_model_name=embedding_model_name,
        now=now,
    )
    return ActiveAuthorityDetails(
        display_name=authority.display_name,
        alternative_names=tuple(authority.alternative_names),
        description=authority.description,
        searchable_sources=searchable_sources[authority_id],
    )


@dataclass(frozen=True, kw_only=True)
class AuthorityWithSources:
    """One active authority of the catalog for MCP clients (RAG §7.10)."""

    authority: ActiveAuthority
    searchable_sources: tuple[SearchableSource, ...]


async def list_active_authorities_with_sources(
    database_session: AsyncSession, *, embedding_model_name: str, now: datetime
) -> list[AuthorityWithSources]:
    """Return all active authorities, each with its searchable sources (RAG §7.10).

    Args:
        database_session: The session of the caller.
        embedding_model_name: The full name of the current embedding model.
        now: The current time, for the age of web pages.

    Returns:
        The active authorities in list order. One without a searchable source
        is there too, with no source.
    """
    active_authorities = await list_active_authorities(database_session)
    searchable_sources = await list_searchable_sources(
        database_session,
        authority_ids=[authority.id for authority in active_authorities],
        embedding_model_name=embedding_model_name,
        now=now,
    )
    return [
        AuthorityWithSources(
            authority=authority, searchable_sources=searchable_sources[authority.id]
        )
        for authority in active_authorities
    ]


@dataclass(frozen=True, kw_only=True)
class AdminAuthority:
    """One authority in the admin view (API_DESIGN §5.2)."""

    id: UUID
    display_name: str
    description: str | None
    alternative_names: list[str]
    is_active: bool
    knowledge_source_count: int
    indexed_knowledge_source_count: int
    created_at: datetime
    updated_at: datetime


async def _build_admin_authorities(
    database_session: AsyncSession, authorities: list[Authority]
) -> list[AdminAuthority]:
    # One query counts the sources of all authorities together. The number of
    # queries must not grow with the number of authorities (API_DESIGN §5.2).
    source_counts = await count_knowledge_sources_by_authority(
        database_session, [authority.id for authority in authorities]
    )
    return [
        AdminAuthority(
            id=authority.id,
            display_name=authority.display_name,
            description=authority.description,
            alternative_names=list(authority.alternative_names),
            is_active=authority.is_active,
            knowledge_source_count=source_counts[authority.id].source_count,
            indexed_knowledge_source_count=(
                source_counts[authority.id].indexed_source_count
            ),
            created_at=authority.created_at,
            updated_at=authority.updated_at,
        )
        for authority in authorities
    ]


async def _build_admin_authority(
    database_session: AsyncSession, authority: Authority
) -> AdminAuthority:
    [admin_authority] = await _build_admin_authorities(database_session, [authority])
    return admin_authority


async def list_all_authorities(database_session: AsyncSession) -> list[AdminAuthority]:
    """Return all authorities, active or not, in list order (API_DESIGN §5.2).

    The order is the name without case, then the id (MEMORY D-201).

    Args:
        database_session: The session of the current request.

    Returns:
        All authorities, sorted.
    """
    authorities = await repository.list_all_authorities(database_session)
    return sorted(
        await _build_admin_authorities(database_session, authorities),
        key=lambda admin_authority: (
            admin_authority.display_name.casefold(),
            admin_authority.id,
        ),
    )


@dataclass(frozen=True, kw_only=True)
class NewAuthority:
    """The checked values of a new authority (API_DESIGN §5.2)."""

    display_name: str
    description: str | None
    alternative_names: list[str]
    is_active: bool


async def create_authority(
    database_session: AsyncSession,
    *,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    new_authority: NewAuthority,
) -> AdminAuthority:
    """Save a new authority and its audit entry together (PRD AD-01, AD-13).

    Args:
        database_session: The session of the current request.
        admin_audit_repository: The audit write: the module
            `app.features.admin.repository` or a fake.
        admin_user_id: The id of the admin who acts.
        new_authority: The checked values.

    Returns:
        The new authority in the admin view.

    Raises:
        AuthorityNameExistsError: Another authority has this name, case
            ignored.
    """
    authority = await repository.create_authority(
        database_session,
        display_name=new_authority.display_name,
        description=new_authority.description,
        alternative_names=new_authority.alternative_names,
        is_active=new_authority.is_active,
    )
    if authority is None:
        raise AuthorityNameExistsError
    # `authorities` is a configuration table, so its values may be logged
    # (DATA_MODEL §3.10).
    await record_admin_action(
        database_session,
        admin_audit_repository=admin_audit_repository,
        admin_user_id=admin_user_id,
        action_type=AdminAuditActionType.CREATE,
        target_model=Authority,
        target_id=authority.id,
        field_changes={
            "display_name": FieldChange(
                old_value=None, new_value=authority.display_name
            ),
            "description": FieldChange(old_value=None, new_value=authority.description),
            "alternative_names": FieldChange(
                old_value=None, new_value=list(authority.alternative_names)
            ),
            "is_active": FieldChange(old_value=None, new_value=authority.is_active),
        },
    )
    return await _build_admin_authority(database_session, authority)


@dataclass(frozen=True, kw_only=True)
class AuthorityChange:
    """The checked values that an admin sent to change (API_DESIGN §5.2).

    `None` means "not sent". A description can also be removed, so
    `description_is_sent` tells a sent `None` from a missing one.
    """

    display_name: str | None = None
    description: str | None = None
    description_is_sent: bool = False
    alternative_names: list[str] | None = None
    is_active: bool | None = None


def _collect_field_changes(
    authority: Authority, authority_change: AuthorityChange
) -> dict[str, FieldChange]:
    # Keep only the sent values that differ from the stored values.
    sent_values: dict[str, object] = {}
    if authority_change.display_name is not None:
        sent_values["display_name"] = authority_change.display_name
    if authority_change.description_is_sent:
        sent_values["description"] = authority_change.description
    if authority_change.alternative_names is not None:
        sent_values["alternative_names"] = authority_change.alternative_names
    if authority_change.is_active is not None:
        sent_values["is_active"] = authority_change.is_active
    stored_values: dict[str, object] = {
        "display_name": authority.display_name,
        "description": authority.description,
        "alternative_names": list(authority.alternative_names),
        "is_active": authority.is_active,
    }
    return {
        field_name: FieldChange(
            old_value=stored_values[field_name], new_value=new_value
        )
        for field_name, new_value in sent_values.items()
        if new_value != stored_values[field_name]
    }


async def update_authority(
    database_session: AsyncSession,
    *,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    authority_id: UUID,
    authority_change: AuthorityChange,
) -> AdminAuthority:
    """Change an authority and save its audit entry together (PRD AD-01, AD-13).

    Only the fields whose value really changes are saved and logged. When no
    value changes, nothing is written and the stored authority is returned.

    Args:
        database_session: The session of the current request.
        admin_audit_repository: The audit write: the module
            `app.features.admin.repository` or a fake.
        admin_user_id: The id of the admin who acts.
        authority_id: The id of the authority to change.
        authority_change: The checked values that the admin sent.

    Returns:
        The authority in the admin view, after the change.

    Raises:
        AuthorityToChangeNotFoundError: No authority has this id.
        AuthorityNameExistsError: Another authority has the new name, case
            ignored.
    """
    authority = await repository.get_authority_by_id_for_update(
        database_session, authority_id
    )
    if authority is None:
        raise AuthorityToChangeNotFoundError
    field_changes = _collect_field_changes(authority, authority_change)
    if not field_changes:
        return await _build_admin_authority(database_session, authority)
    updated_authority = await repository.update_authority(
        database_session,
        authority=authority,
        changed_values={
            field_name: field_change.new_value
            for field_name, field_change in field_changes.items()
        },
    )
    if updated_authority is None:
        raise AuthorityNameExistsError
    # `authorities` is a configuration table, so its values may be logged
    # (DATA_MODEL §3.10).
    await record_admin_action(
        database_session,
        admin_audit_repository=admin_audit_repository,
        admin_user_id=admin_user_id,
        action_type=AdminAuditActionType.UPDATE,
        target_model=Authority,
        target_id=authority_id,
        field_changes=field_changes,
    )
    return await _build_admin_authority(database_session, updated_authority)
