"""Request and response schemas of the `knowledge` feature (API_DESIGN §5.3).

The field limits are in API_DESIGN §1.12.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import UploadFile
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
    ValidationInfo,
    field_validator,
)
from pydantic_core import PydanticCustomError

from app.core.exceptions import FieldErrorCode
from app.core.public_web_address import (
    PublicWebAddressFormatError,
    PublicWebAddressTooLongError,
    normalize_public_web_address,
)
from app.core.schema_validators import (
    refuse_hidden_characters,
    refuse_nul_character,
    refuse_null_value,
)
from app.features.knowledge.constants import (
    RECRAWL_INTERVAL_MAX_DAYS,
    RECRAWL_INTERVAL_MIN_DAYS,
    IndexingStatus,
    KnowledgeSourceErrorCode,
    KnowledgeSourceType,
)

# Field limits of API_DESIGN §1.12.
TITLE_MAX_CHARACTERS = 300
TEXT_CONTENT_MAX_CHARACTERS = 200_000


def convert_source_url(source_url: str) -> str:
    """Bring the address of a source into its fixed form (API_DESIGN §5.3).

    Args:
        source_url: The trimmed address from the request.

    Returns:
        The address as the database stores it.

    Raises:
        PydanticCustomError: `invalid_format`: this is no public web page.
            `too_long`: the fixed form has more than 2,000 characters.
    """
    try:
        return normalize_public_web_address(source_url)
    except PublicWebAddressFormatError as error:
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The address is no public https page."
        ) from error
    except PublicWebAddressTooLongError as error:
        raise PydanticCustomError(
            FieldErrorCode.TOO_LONG, "The address is too long."
        ) from error


SourceTitle = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=TITLE_MAX_CHARACTERS
    ),
    AfterValidator(refuse_hidden_characters),
]
SourceText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=TEXT_CONTENT_MAX_CHARACTERS
    ),
    AfterValidator(refuse_nul_character),
]
SourceUrl = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
    AfterValidator(convert_source_url),
]

# The field that a new source of this type needs.
_CONTENT_FIELD_NAMES = {
    KnowledgeSourceType.TEXT: "text_content",
    KnowledgeSourceType.URL: "source_url",
}


class KnowledgeSourceCreateRequest(BaseModel):
    """The body of `POST /api/v1/admin/knowledge-sources` (API_DESIGN §5.3).

    Every text is trimmed before its limit is checked. A PDF has its own route,
    so the type `pdf` is refused here. The service refuses a content that does
    not fit the type.

    Attributes:
        authority_id: The authority that owns the source.
        source_type: `text` or `url`.
        title: The name of the source, 1-300 characters.
        source_url: The address of the web page, needed for `url`.
        text_content: The text, 1-200,000 characters, needed for `text`.
    """

    model_config = ConfigDict(extra="forbid")

    authority_id: UUID
    # The type comes before the contents, because their check needs it.
    source_type: Literal[KnowledgeSourceType.TEXT, KnowledgeSourceType.URL]
    title: SourceTitle
    source_url: SourceUrl | None = Field(default=None, validate_default=True)
    text_content: SourceText | None = Field(default=None, validate_default=True)

    @field_validator("source_url", "text_content")
    @classmethod
    def require_content_of_type(
        cls, content: str | None, info: ValidationInfo
    ) -> str | None:
        """Refuse a source without the content that its type needs."""
        # A wrong type is missing in `info.data`, and it has its own error.
        source_type = info.data.get("source_type")
        if (
            content is None
            and source_type is not None
            and _CONTENT_FIELD_NAMES[source_type] == info.field_name
        ):
            raise PydanticCustomError(
                FieldErrorCode.REQUIRED, "This type of source needs the field."
            )
        return content


class KnowledgeSourceUpdateRequest(BaseModel):
    """The body of `PATCH /api/v1/admin/knowledge-sources/{id}` (API_DESIGN §5.3).

    Every field can be left out, but a sent `null` is refused. Authority and
    type never change. The service refuses a content that does not fit the
    type of the source.

    Attributes:
        title: The name of the source, 1-300 characters.
        source_url: The address of the web page, only for `url`.
        text_content: The text, 1-200,000 characters, only for `text`.
    """

    model_config = ConfigDict(extra="forbid")

    title: SourceTitle | None = None
    source_url: SourceUrl | None = None
    text_content: SourceText | None = None

    @field_validator("title", "source_url", "text_content", mode="before")
    @classmethod
    def refuse_null(cls, value: object) -> object:
        """Refuse a sent `null` with `refuse_null_value`."""
        return refuse_null_value(value)


class KnowledgeSourcePdfCreateRequest(BaseModel):
    """The form of `POST /api/v1/admin/knowledge-sources/pdf-uploads`.

    The checks of the file itself are in the service (API_DESIGN §5.3).

    Attributes:
        authority_id: The authority that owns the source.
        title: The name of the source, 1-300 characters.
        file: One PDF. Its name and content type are never used, because a
            client can write anything there (SECURITY §7, §8).
    """

    model_config = ConfigDict(extra="forbid")

    authority_id: UUID
    title: SourceTitle
    file: UploadFile


class KnowledgeSourcePdfReplaceRequest(BaseModel):
    """The form of `POST /api/v1/admin/knowledge-sources/{id}/pdf-file`.

    Attributes:
        file: The new PDF. Its name and content type are never used.
    """

    model_config = ConfigDict(extra="forbid")

    file: UploadFile


class ApplicationSettingsUpdateRequest(BaseModel):
    """The body of `PATCH /api/v1/admin/settings` (API_DESIGN §5.4).

    Attributes:
        recrawl_interval_days: After how many days a web page is read again,
            a whole number from 1 to 365. A text or `14.0` is refused.
    """

    model_config = ConfigDict(extra="forbid")

    recrawl_interval_days: (
        Annotated[
            StrictInt,
            Field(ge=RECRAWL_INTERVAL_MIN_DAYS, le=RECRAWL_INTERVAL_MAX_DAYS),
        ]
        | None
    ) = None

    @field_validator("recrawl_interval_days", mode="before")
    @classmethod
    def refuse_null(cls, value: object) -> object:
        """Refuse a sent `null` with `refuse_null_value`."""
        return refuse_null_value(value)


class ApplicationSettingsResponse(BaseModel):
    """The global settings (API_DESIGN §5.4).

    Attributes:
        recrawl_interval_days: After how many days a web page is read again.
    """

    recrawl_interval_days: int


class KnowledgeSourceResponse(BaseModel):
    """One knowledge source in the admin view (API_DESIGN §5.3).

    Attributes:
        id: The id of the source.
        authority_id: The authority that owns the source.
        source_type: Where the text comes from: `pdf`, `text` or `url`.
        title: The name of the source.
        source_url: The address of a web page; `None` for other types.
        text_content: The text of a text source. Only the route for one
            source returns it; every other answer has `None`.
        indexing_status: The state of the background work.
        error_code: Why the last indexing failed, or `None`.
        chunk_count: How many pieces of this source are saved.
        page_count: The pages of all PDFs in the last good run, or `None`
            when no PDF was read.
        empty_page_count: How many of these pages have no text, or `None`.
        skipped_document_count: How many linked PDFs of a web page the last
            good run did not read; `None` for the other types.
        last_indexed_at: When the source was indexed last, or `None`.
        next_crawl_at: When the web page is read again, or `None`.
        searchable_until: Until when the search uses the saved pieces of a web
            page; `None` for the other types, without pieces, and when the
            saved re-crawl interval is broken.
        created_at: When the source was created.
        updated_at: When the source was changed last.
    """

    id: UUID
    authority_id: UUID
    source_type: KnowledgeSourceType
    title: str
    source_url: str | None
    text_content: str | None
    indexing_status: IndexingStatus
    error_code: KnowledgeSourceErrorCode | None
    chunk_count: int
    page_count: int | None
    empty_page_count: int | None
    skipped_document_count: int | None
    last_indexed_at: datetime | None
    next_crawl_at: datetime | None
    searchable_until: datetime | None
    created_at: datetime
    updated_at: datetime
