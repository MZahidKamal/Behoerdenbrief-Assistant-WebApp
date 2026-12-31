"""The knowledge sources of the seed file: their rules and their INSERT (RAG §3.2).

A web page may only come from the hosts of `SEED_PAGE_HOSTS`, because only
their terms of use allow the crawler. All other facts are our own text blocks
in `seed/texts/`.

The seed never changes and never deletes a source. A source that was inserted
or found once has its record in `seed_records` (DATA_MODEL §12).
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authorities import repository as authorities_repository
from app.features.initial_data import repository as initial_data_repository
from app.features.initial_data.constants import (
    AUTHORITY_SEED_KEY_PATTERN,
    SEED_KEY_MAX_CHARACTERS,
    SOURCE_SEED_KEY_PATTERN,
)
from app.features.knowledge import repository as knowledge_repository
from app.features.knowledge.constants import KnowledgeSourceType
from app.features.knowledge.schemas import SourceText, SourceTitle, convert_source_url

# The exact hosts that the seed may name (SECURITY §12). A new host needs a
# check of its terms of use first (MEMORY D-279).
SEED_PAGE_HOSTS = frozenset({"www.gesetze-im-internet.de"})

# The key of the validation context with the folder of the seed file.
SEED_FOLDER_CONTEXT_KEY = "seed_folder"

# No part of the name can lead out of the folder.
_TEXT_FILE_PATTERN = re.compile(r"texts/[a-z0-9]+(-[a-z0-9]+)*\.txt")

AuthoritySeedKey = Annotated[
    str,
    StringConstraints(
        pattern=AUTHORITY_SEED_KEY_PATTERN, max_length=SEED_KEY_MAX_CHARACTERS
    ),
]
SourceSeedKey = Annotated[
    str,
    StringConstraints(
        pattern=SOURCE_SEED_KEY_PATTERN, max_length=SEED_KEY_MAX_CHARACTERS
    ),
]


def require_allowed_page(source_url: str) -> str:
    """Refuse every address that is no page of an allowed host.

    The address must already have its fixed form. So a user part, a port or
    another trick can never hide behind the conversion.

    Args:
        source_url: The address from the seed file.

    Returns:
        The same address.

    Raises:
        ValueError: The form is not fixed or the host is not allowed.
        PydanticCustomError: This is no public web page.
    """
    if convert_source_url(source_url) != source_url:
        raise ValueError("The address is not in its fixed form.")
    if urlsplit(source_url).hostname not in SEED_PAGE_HOSTS:
        raise ValueError("The seed may not name a page of this host.")
    return source_url


def read_seed_text(text_file: object, info: ValidationInfo) -> str:
    """Read one text block of the seed folder.

    Args:
        text_file: The value of the seed file, such as `texts/invented.txt`.
        info: Its context holds the folder of the seed file.

    Returns:
        The text of the file.

    Raises:
        ValueError: The name has a wrong form, the file is outside the seed
            folder, or it cannot be read as UTF-8.
    """
    if not isinstance(text_file, str) or not _TEXT_FILE_PATTERN.fullmatch(text_file):
        raise ValueError("A text file has the form `texts/<name>.txt`.")
    # Without the context this is a mistake in our code: it raises `KeyError`.
    validation_context: dict[str, Path] = info.context or {}
    seed_folder = validation_context[SEED_FOLDER_CONTEXT_KEY].resolve()
    # `resolve` follows a symbolic link, so a link cannot lead out either.
    text_file_path = (seed_folder / text_file).resolve()
    if not text_file_path.is_relative_to(seed_folder):
        raise ValueError("The text file is outside the seed folder.")
    try:
        return text_file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError("The text file cannot be read.") from error


class InitialKnowledgeSource(BaseModel):
    """What a web page and a text block of the seed file have in common.

    Attributes:
        seed_key: The fixed key of this source. It never changes, also when
            the title or the address changes.
        authority: The seed key of the authority that owns the source.
        title: The name of the source, 1-300 characters.
    """

    model_config = ConfigDict(extra="forbid")

    seed_key: SourceSeedKey
    authority: AuthoritySeedKey
    title: SourceTitle


class InitialWebPage(InitialKnowledgeSource):
    """One web page that the crawler reads.

    Attributes:
        source_url: The address in its fixed form, on an allowed host.
    """

    source_url: Annotated[str, AfterValidator(require_allowed_page)]


class InitialTextBlock(InitialKnowledgeSource):
    """One text of our own.

    Attributes:
        text_content: The text. The seed file names its file as `text_file`.
    """

    text_content: Annotated[SourceText, BeforeValidator(read_seed_text)] = Field(
        validation_alias="text_file"
    )


@dataclass(frozen=True)
class KnowledgeSourceSeedResult:
    """What the seed did with the knowledge sources.

    Attributes:
        inserted_keys: The seed keys of the new sources, in file order.
        skipped_keys: The seed keys of the sources that were inserted or found
            before.
        left_out_keys: The seed keys of the sources whose authority is gone.
    """

    inserted_keys: tuple[str, ...]
    skipped_keys: tuple[str, ...]
    left_out_keys: tuple[str, ...]


async def _insert_or_find_source(
    database_session: AsyncSession,
    initial_source: InitialWebPage | InitialTextBlock,
    authority_id: UUID,
) -> tuple[UUID, bool]:
    # Returns the id of the row and whether the row is new.
    if isinstance(initial_source, InitialWebPage):
        source_type = KnowledgeSourceType.URL
        source_url, text_content = initial_source.source_url, None
    else:
        source_type = KnowledgeSourceType.TEXT
        source_url, text_content = None, initial_source.text_content
        # No unique rule stops a second text with the same title.
        existing_source_id = await knowledge_repository.find_text_source_id_by_title(
            database_session, authority_id=authority_id, title=initial_source.title
        )
        if existing_source_id is not None:
            return existing_source_id, False

    created_source = await knowledge_repository.create_source(
        database_session,
        authority_id=authority_id,
        source_type=source_type,
        title=initial_source.title,
        source_url=source_url,
        text_content=text_content,
    )
    if created_source is not None:
        return created_source.id, True
    # Only a web page gets here: the authority has its address already.
    existing_source_id = await knowledge_repository.get_source_id_by_url(
        database_session,
        authority_id=authority_id,
        source_url=str(source_url),
    )
    return existing_source_id, False


async def insert_missing_knowledge_sources(
    database_session: AsyncSession,
    initial_sources: Sequence[InitialWebPage | InitialTextBlock],
) -> KnowledgeSourceSeedResult:
    """Insert each source whose seed key has no record yet.

    A source goes to the authority of the record, not to its name. So a renamed
    authority still gets its sources. An existing source with the same address,
    or with the same title for a text, only gets its record. The caller holds
    the lock of the seed, has recorded the authorities and commits.

    Args:
        database_session: The session to insert with.
        initial_sources: The sources of the seed file.

    Returns:
        The inserted, the skipped and the left out seed keys.
    """
    recorded_row_ids = await initial_data_repository.list_recorded_row_ids(
        database_session
    )
    existing_authority_ids = {
        authority.id
        for authority in await authorities_repository.list_all_authorities(
            database_session
        )
    }
    inserted_keys: list[str] = []
    skipped_keys: list[str] = []
    left_out_keys: list[str] = []
    for initial_source in initial_sources:
        if initial_source.seed_key in recorded_row_ids:
            skipped_keys.append(initial_source.seed_key)
            continue
        authority_id = recorded_row_ids[initial_source.authority]
        if authority_id not in existing_authority_ids:
            left_out_keys.append(initial_source.seed_key)
            continue
        knowledge_source_id, is_new = await _insert_or_find_source(
            database_session, initial_source, authority_id
        )
        await initial_data_repository.create_seed_record(
            database_session,
            seed_key=initial_source.seed_key,
            row_id=knowledge_source_id,
        )
        (inserted_keys if is_new else skipped_keys).append(initial_source.seed_key)
    return KnowledgeSourceSeedResult(
        inserted_keys=tuple(inserted_keys),
        skipped_keys=tuple(skipped_keys),
        left_out_keys=tuple(left_out_keys),
    )
