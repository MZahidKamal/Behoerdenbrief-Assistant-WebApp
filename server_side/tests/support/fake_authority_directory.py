"""A fake of the authority reads, for users service unit tests."""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authorities.exceptions import AuthorityNotFoundError
from app.features.authorities.service import AuthoritySummary


class FakeAuthorityDirectory:
    """Knows active and inactive authorities by id.

    It matches `AuthorityDirectory` of the users service.
    """

    def __init__(
        self,
        *,
        active_authorities: Collection[AuthoritySummary] = (),
        inactive_authorities: Collection[AuthoritySummary] = (),
    ) -> None:
        self.active_authorities_by_id = {
            authority.id: authority for authority in active_authorities
        }
        self.all_authorities_by_id = {
            authority.id: authority
            for authority in (*active_authorities, *inactive_authorities)
        }

    async def require_active_authority_by_id(
        self, database_session: AsyncSession, authority_id: UUID
    ) -> AuthoritySummary:
        """Return an active authority, or raise like the real service."""
        authority_summary = self.active_authorities_by_id.get(authority_id)
        if authority_summary is None:
            raise AuthorityNotFoundError
        return authority_summary

    async def get_authority_summaries_by_ids(
        self, database_session: AsyncSession, authority_ids: Collection[UUID]
    ) -> dict[UUID, AuthoritySummary]:
        """Return the known authorities among these ids, active or not."""
        return {
            authority_id: self.all_authorities_by_id[authority_id]
            for authority_id in authority_ids
            if authority_id in self.all_authorities_by_id
        }
