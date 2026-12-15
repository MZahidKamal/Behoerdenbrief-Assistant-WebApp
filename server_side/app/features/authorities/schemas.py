"""Response schemas of the `authorities` feature (API_DESIGN §4.4)."""

from uuid import UUID

from pydantic import BaseModel


class AuthorityResponse(BaseModel):
    """One active authority (API_DESIGN §4.4).

    Attributes:
        id: The authority id.
        display_name: The name of the authority.
        description: A short text about the authority, or `None` when it has
            none (API_DESIGN §1.3).
    """

    id: UUID
    display_name: str
    description: str | None


class AuthorityListResponse(BaseModel):
    """The body of `GET /api/v1/authorities` (API_DESIGN §4.4).

    Attributes:
        items: The active authorities, sorted by name, case ignored, then by
            authority id (MEMORY D-201).
    """

    items: list[AuthorityResponse]
