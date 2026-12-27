"""Request and response schemas of the `authorities` feature.

User routes: API_DESIGN §4.4. Admin routes: API_DESIGN §5.2, with the field
limits of API_DESIGN §1.12.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    field_validator,
)
from pydantic_core import PydanticCustomError

from app.core.exceptions import FieldErrorCode
from app.core.schema_validators import (
    refuse_control_characters,
    refuse_hidden_characters,
    refuse_null_value,
)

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
    AfterValidator(refuse_hidden_characters),
]
DescriptionText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=DESCRIPTION_MAX_CHARACTERS),
    AfterValidator(refuse_control_characters),
]
AlternativeName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=ALTERNATIVE_NAME_MAX_CHARACTERS
    ),
    AfterValidator(refuse_hidden_characters),
]
# The create and the change request share these two field types.
OptionalDescription = Annotated[
    DescriptionText | None, AfterValidator(convert_empty_description_to_none)
]
AlternativeNameList = Annotated[
    list[AlternativeName],
    Field(max_length=ALTERNATIVE_NAMES_MAX_COUNT),
    AfterValidator(reject_duplicate_alternative_names),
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
    description: OptionalDescription = None
    alternative_names: AlternativeNameList = Field(default_factory=list)
    is_active: StrictBool


class AuthorityChangeRequest(BaseModel):
    """The body of `PATCH /api/v1/admin/authorities/{authority_id}`.

    A missing field keeps its stored value; an empty body changes nothing
    (API_DESIGN §5.2). A sent `null` is refused, except for `description`:
    there it removes the description, like an empty text. An unknown field is
    refused, so a typo does not pass as "change nothing".

    Attributes:
        display_name: The new name, 1-100 characters.
        description: The new short text, 0-1,000 characters; an empty text or
            `null` becomes `None`.
        alternative_names: The new other names: at most 20, each 1-100
            characters, no two equal when case is ignored.
        is_active: Whether users and the AI see the authority.
    """

    model_config = ConfigDict(extra="forbid")

    display_name: DisplayName | None = None
    description: OptionalDescription = None
    alternative_names: AlternativeNameList | None = None
    is_active: StrictBool | None = None

    @field_validator("display_name", "alternative_names", "is_active", mode="before")
    @classmethod
    def refuse_null(cls, value: object) -> object:
        """Refuse a sent `null` with `refuse_null_value`."""
        return refuse_null_value(value)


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
