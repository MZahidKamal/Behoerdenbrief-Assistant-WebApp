"""Request and response schemas of the `mcp_access` feature (API_DESIGN §5.9)."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
)
from pydantic_core import PydanticCustomError

from app.core.exceptions import FieldErrorCode
from app.core.schema_validators import (
    refuse_hidden_characters,
    require_iso_moment_text,
)
from app.features.mcp_access.constants import (
    LATEST_EXPIRY,
    PARTNER_NAME_MAX_CHARACTERS,
)


def _refuse_late_expiry(expires_at: datetime | None) -> datetime | None:
    if expires_at is not None and expires_at > LATEST_EXPIRY:
        raise PydanticCustomError(
            FieldErrorCode.OUT_OF_RANGE, "The time must not be after the year 2100."
        )
    return expires_at


class McpAccessTokenCreateRequest(BaseModel):
    """The body of `POST /admin/mcp-access-tokens` (API_DESIGN §5.9)."""

    model_config = ConfigDict(extra="forbid")

    partner_name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=PARTNER_NAME_MAX_CHARACTERS
        ),
        AfterValidator(refuse_hidden_characters),
    ]
    # The router checks that the time is later than now, because a schema cannot
    # get the clock of the app.
    expires_at: Annotated[
        AwareDatetime | None,
        BeforeValidator(require_iso_moment_text),
        AfterValidator(_refuse_late_expiry),
    ] = None


class McpAccessTokenResponse(BaseModel):
    """One MCP access token in the admin view, never with the token itself."""

    id: UUID
    partner_name: str
    token_prefix: str
    expires_at: datetime | None
    revoked_at: datetime | None
    last_used_at: datetime | None
    is_valid: bool
    created_at: datetime


class McpAccessTokenCreatedResponse(McpAccessTokenResponse):
    """The answer to a creation, the only one with the full token.

    A model of its own, so the list and the revoke cannot return the token by
    mistake (SECURITY §10a.2).
    """

    token: str = Field(repr=False)
