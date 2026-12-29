"""The letters of a user for the data export (PRD H-06, MEMORY D-371).

A module of its own, because `letters/service.py` is for the pages of the user.

Every field is named here one by one. So a new column never gets into the export
by itself: internal values such as storage paths, error codes and the search
queries stay out (SECURITY §16.3).
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.data_export_content import ExportedContent, ExportedFile
from app.core.download_tokens import FILE_NAME_ENDINGS
from app.core.encryption import (
    EncryptionKeys,
    decrypt_json_column_value,
    decrypt_text_column_value,
)
from app.features.authorities import service as authorities_service
from app.features.letters import export_repository, repository
from app.features.letters.constants import LetterPageContentType
from app.features.letters.models import (
    Letter,
    LetterExplanation,
    LetterHeaderVersion,
    LetterPage,
    LetterTranslation,
)
from app.features.letters.schemas import (
    LetterHeader,
    LetterRequiredAction,
    LetterTranslationResult,
)
from app.features.letters.service import is_letter_scanned
from app.features.transactions import service as transactions_service
from app.integrations.storage.base import StorageBucket

# The export gives the original file. Browsers cannot show HEIC, so the shared
# table for downloads does not have it.
_PAGE_FILE_NAME_ENDINGS: Final[Mapping[str, str]] = {
    **FILE_NAME_ENDINGS,
    LetterPageContentType.HEIC: "heic",
}

# Why a page is not in the export (SECURITY §8).
_NOT_SCANNED_FOR_MALWARE: Final = "not_scanned_for_malware"


@dataclass(frozen=True, kw_only=True)
class LetterForExport:
    """One letter that goes into the export."""

    letter_id: UUID
    uploaded_at: datetime


async def list_letters_for_export(
    database_session: AsyncSession, user_id: UUID
) -> list[LetterForExport]:
    """List all letters of a user in every status, the oldest first.

    Args:
        database_session: The session of the caller. It is only read.
        user_id: The account.

    Returns:
        The letters.
    """
    letters = await export_repository.list_letter_ids_with_time(
        database_session, user_id
    )
    return [
        LetterForExport(letter_id=letter_id, uploaded_at=uploaded_at)
        for letter_id, uploaded_at in letters
    ]


async def are_all_letters_kept(
    database_session: AsyncSession, *, user_id: UUID, letter_ids: Collection[UUID]
) -> bool:
    """Lock the exported letters and tell whether none of them was deleted.

    A deleted letter must not live on in an export (PRD H-04). After this call
    nobody can delete one of them until the caller's transaction ends.

    Args:
        database_session: The session that also saves the finished export.
        user_id: The user who must own the letters.
        letter_ids: The letters in the export.

    Returns:
        `False` when one of them is gone. Then the export must be built again.
    """
    kept_ids = await export_repository.lock_letters(
        database_session, user_id, letter_ids
    )
    return kept_ids == set(letter_ids)


async def read_letter_for_export(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    encryption_keys: EncryptionKeys,
) -> ExportedContent | None:
    """Read and decrypt everything that we know about one letter.

    A part that does not exist yet has no entry. A page file is given only after
    its malware scan, as in the app. The entry of the page then says why the
    file is missing.

    Args:
        database_session: The session of the caller. It is only read.
        user_id: The user who must own the letter.
        letter_id: The letter.
        encryption_keys: The keys for the texts.

    Returns:
        The values and the page files. `None` when this user has no letter with
        this id, for example because it was deleted just now.

    Raises:
        DecryptionFailedError: One stored text cannot be read. Then there is no
            export at all, because a missing text would look like an empty one.
    """
    letter = await repository.find_letter_of_user(database_session, letter_id, user_id)
    if letter is None:
        return None

    pages = await repository.list_letter_pages(database_session, letter_id)
    # This is the shared rule (SECURITY §8). A letter that waits or that failed
    # at the scan has pages that nobody may open.
    is_scanned = is_letter_scanned(
        letter.processing_status, letter.processing_step, letter.error_code
    )
    files = tuple(_build_page_file(page) for page in pages) if is_scanned else ()

    values: dict[str, object] = {
        **await _read_facts(database_session, letter),
        "pages": _build_page_entries(pages, files),
    }
    extracted_text = decrypt_text_column_value(
        letter.extracted_text_encrypted,
        Letter.__tablename__,
        "extracted_text_encrypted",
        letter.id,
        encryption_keys,
    )
    if extracted_text is not None:
        values["extracted_text"] = extracted_text

    explanation = await export_repository.find_explanation(
        database_session, letter_id, user_id
    )
    if explanation is not None:
        values["explanation"] = _build_explanation(explanation, encryption_keys)

    header_versions = await export_repository.list_header_versions(
        database_session, letter_id, user_id
    )
    if header_versions:
        values["header_versions"] = [
            _build_header_version(version, encryption_keys)
            for version in header_versions
        ]

    translation = await export_repository.find_translation(
        database_session, letter_id, user_id
    )
    if translation is not None:
        values["translation"] = _build_translation(translation, encryption_keys)
    return ExportedContent(values=values, files=files)


async def _read_facts(
    database_session: AsyncSession, letter: Letter
) -> dict[str, object]:
    transaction_numbers = await transactions_service.get_transaction_numbers(
        database_session, [letter.id]
    )
    authority_ids = [] if letter.authority_id is None else [letter.authority_id]
    authorities = await authorities_service.get_authority_summaries(
        database_session, authority_ids
    )
    # The authority of the letter, or `None` until the AI has recognised it.
    authority = next(iter(authorities.values()), None)
    return {
        "transaction_number": transaction_numbers.get(letter.id),
        "letter_kind": letter.letter_kind,
        "processing_status": letter.processing_status,
        "uploaded_at": letter.created_at,
        "authority": None if authority is None else authority.display_name,
        "authority_changed_by_user_at": letter.authority_changed_by_user_at,
        "letter_date": letter.letter_date,
        "extracted_deadline": letter.extracted_deadline,
        "user_deadline": letter.user_deadline,
        "reply_needed": letter.reply_needed,
    }


def _build_page_file(page: LetterPage) -> ExportedFile:
    ending = _PAGE_FILE_NAME_ENDINGS[page.content_type]
    return ExportedFile(
        bucket=StorageBucket.LETTERS,
        storage_path=page.storage_path,
        file_name=f"page-{page.page_number:02d}.{ending}",
    )


def _build_page_entries(
    pages: Sequence[LetterPage], files: Sequence[ExportedFile]
) -> list[dict[str, object]]:
    if not files:
        return [
            {
                "page_number": page.page_number,
                "content_type": page.content_type,
                "file_left_out_because": _NOT_SCANNED_FOR_MALWARE,
            }
            for page in pages
        ]
    return [
        {
            "page_number": page.page_number,
            "content_type": page.content_type,
            "file_name": file.file_name,
        }
        for page, file in zip(pages, files, strict=True)
    ]


def _build_explanation(
    explanation: LetterExplanation, encryption_keys: EncryptionKeys
) -> dict[str, object]:
    def decrypt_text(value: bytes | None, column_name: str) -> str | None:
        return decrypt_text_column_value(
            value,
            LetterExplanation.__tablename__,
            column_name,
            explanation.id,
            encryption_keys,
        )

    required_actions: Any = decrypt_json_column_value(
        explanation.required_actions_encrypted,
        LetterExplanation.__tablename__,
        "required_actions_encrypted",
        explanation.id,
        encryption_keys,
    )
    return {
        "summary": decrypt_text(explanation.summary_encrypted, "summary_encrypted"),
        # The schema names the fields, so nothing else can get in.
        "required_actions": [
            LetterRequiredAction.model_validate(action).model_dump()
            for action in required_actions
        ],
        "reply_needed_reason": decrypt_text(
            explanation.reply_needed_reason_encrypted, "reply_needed_reason_encrypted"
        ),
        "confidence_level": explanation.confidence_level,
        "is_uncertain": explanation.is_uncertain,
        "uncertainty_note": decrypt_text(
            explanation.uncertainty_note_encrypted, "uncertainty_note_encrypted"
        ),
        # Without the id of the chunk, because it is an id of another table.
        "sources": [
            {"title": reference["title"], "url": reference["url"]}
            for reference in explanation.source_references
        ],
        "created_at": explanation.created_at,
    }


def _build_header_version(
    version: LetterHeaderVersion, encryption_keys: EncryptionKeys
) -> dict[str, object]:
    header = decrypt_json_column_value(
        version.header_encrypted,
        LetterHeaderVersion.__tablename__,
        "header_encrypted",
        version.id,
        encryption_keys,
    )
    return {
        "version_number": version.version_number,
        "version_source": version.version_source,
        "confirmed_at": version.confirmed_at,
        "created_at": version.created_at,
        "header": LetterHeader.model_validate(header).model_dump(),
    }


def _build_translation(
    translation: LetterTranslation, encryption_keys: EncryptionKeys
) -> dict[str, object]:
    stored_translation = decrypt_json_column_value(
        translation.translation_encrypted,
        LetterTranslation.__tablename__,
        "translation_encrypted",
        # This table has no id of its own: the letter is its primary key.
        translation.letter_id,
        encryption_keys,
    )
    result = LetterTranslationResult.model_validate(stored_translation)
    return {
        # The pieces only mark the reference numbers. Together they are the text.
        "paragraphs": [
            "".join(segment.text for segment in paragraph.segments)
            for paragraph in result.paragraphs
        ],
        "created_at": translation.created_at,
    }
