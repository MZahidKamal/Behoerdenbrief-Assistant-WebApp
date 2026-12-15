"""Request and response schemas of the `authorities` feature.

User routes: API_DESIGN §4.4. Admin routes: API_DESIGN §5.2, with the field
limits of API_DESIGN §1.12.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StrictBool, StringConstraints
from pydantic_core import PydanticCustomError

from app.core.exceptions import FieldErrorCode

# Field limits of API_DESIGN §1.12 (MEMORY D-175).
DISPLAY_NAME_MAX_CHARACTERS = 100
DESCRIPTION_MAX_CHARACTERS = 1000
ALTERNATIVE_NAME_MAX_CHARACTERS = 100
ALTERNATIVE_NAMES_MAX_COUNT = 20


def convert_empty_description_to_none(description: str | None) -> str | None:
    """Turn an empty description into `None` (MEMORY D-175).

    Args:
        description: The trimmed description, or `None`.

    Returns:
        The description, or `None` when it is empty.
    """
    if description == "":
        return None
    return description


def reject_duplicate_alternative_names(alternative_names: list[str]) -> list[str]:
    """Refuse other names that repeat, case ignored (API_DESIGN §1.12).

    Args:
        alternative_names: The trimmed other names.

    Returns:
        The same names.

    Raises:
        PydanticCustomError: `invalid_format`: two names are equal after
            `casefold()`.
    """
    folded_names = [
        alternative_name.casefold() for alternative_name in alternative_names
    ]
    if len(set(folded_names)) != len(folded_names):
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The other names repeat, case ignored."
        )
    return alternative_names


DisplayName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=DISPLAY_NAME_MAX_CHARACTERS
    ),
]
DescriptionText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=DESCRIPTION_MAX_CHARACTERS),
]
AlternativeName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=ALTERNATIVE_NAME_MAX_CHARACTERS
    ),
]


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


class AuthorityCreateRequest(BaseModel):
    """The body of `POST /api/v1/admin/authorities` (API_DESIGN §5.2).

    Every text is trimmed before its limit is checked (API_DESIGN §1.12).

    Attributes:
        display_name: The name of the authority, 1-100 characters.
        description: A short text, 0-1,000 characters; an empty text becomes
            `None`.
        alternative_names: At most 20 other names, each 1-100 characters, no
            two equal when case is ignored.
        is_active: Whether users and the AI see the authority.
    """

    display_name: DisplayName
    description: Annotated[
        DescriptionText | None, AfterValidator(convert_empty_description_to_none)
    ] = None
    alternative_names: Annotated[
        list[AlternativeName],
        Field(default_factory=list, max_length=ALTERNATIVE_NAMES_MAX_COUNT),
        AfterValidator(reject_duplicate_alternative_names),
    ]
    is_active: StrictBool


class AdminAuthorityResponse(BaseModel):
    """One authority in the admin view (API_DESIGN §5.2).

    Attributes:
        id: The authority id.
        display_name: The name of the authority.
        description: A short text, or `None` when it has none.
        alternative_names: The other names for the recognition by the AI.
        is_active: Whether users and the AI see the authority.
        knowledge_source_count: The number of knowledge sources.
        indexed_knowledge_source_count: The number of indexed knowledge
            sources.
        created_at: When the authority was created.
        updated_at: When the authority was changed last.
    """

    id: UUID
    display_name: str
    description: str | None
    alternative_names: list[str]
    is_active: bool
    knowledge_source_count: int
    indexed_knowledge_source_count: int
    created_at: datetime
    updated_at: datetime


class AdminAuthorityListResponse(BaseModel):
    """The body of `GET /api/v1/admin/authorities` (API_DESIGN §5.2).

    Attributes:
        items: All authorities, active or not, sorted by name, case ignored,
            then by authority id (MEMORY D-201).
    """

    items: list[AdminAuthorityResponse]
