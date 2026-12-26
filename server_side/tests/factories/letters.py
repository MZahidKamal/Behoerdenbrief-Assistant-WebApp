"""Factories for rows of the `letters` feature with invented data."""

from uuid import UUID, uuid4

from app.features.letters.constants import (
    ExplanationConfidenceLevel,
    LetterErrorCode,
    LetterHeaderVersionSource,
    LetterKind,
    LetterPageContentType,
    LetterProcessingStatus,
)
from app.features.letters.models import (
    Letter,
    LetterExplanation,
    LetterHeaderVersion,
    LetterPage,
    LetterTranslation,
)

# Stands for an encrypted value: the key version 1 and invented bytes. The
# database never reads it, so no test needs a real key for it.
INVENTED_ENCRYPTED_VALUE = b"\x01invented encrypted bytes"


def build_letter_column_values(
    user_id: UUID,
    letter_kind: str = LetterKind.UPLOADED,
    processing_status: str = LetterProcessingStatus.QUEUED,
    **column_values: object,
) -> dict[str, object]:
    """Build the column values of a letter with invented data.

    The values fit the kind and the status: a failed letter has an error code,
    and a ready uploaded letter has its text. Only the authority is missing. A
    ready letter needs it, so its caller also gives `authority_id`.

    Args:
        user_id: The id of a saved user, who owns the letter.
        letter_kind: How the letter came into the app.
        processing_status: The state of the background work.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that this kind and status need.
    """
    is_failed = processing_status == LetterProcessingStatus.FAILED
    has_text = (
        letter_kind == LetterKind.UPLOADED
        and processing_status == LetterProcessingStatus.READY
    )
    invented_column_values: dict[str, object] = {
        "user_id": user_id,
        "letter_kind": letter_kind,
        "processing_status": processing_status,
        "error_code": LetterErrorCode.INTERNAL_ERROR if is_failed else None,
        "extracted_text_encrypted": INVENTED_ENCRYPTED_VALUE if has_text else None,
    }
    return invented_column_values | column_values


def build_letter(
    user_id: UUID,
    letter_kind: str = LetterKind.UPLOADED,
    processing_status: str = LetterProcessingStatus.QUEUED,
    **column_values: object,
) -> Letter:
    """Build a new, unsaved `Letter` with invented data.

    Args:
        user_id: The id of a saved user, who owns the letter.
        letter_kind: How the letter came into the app.
        processing_status: The state of the background work.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The letter. Add it to a session to save it.
    """
    return Letter(
        **build_letter_column_values(
            user_id, letter_kind, processing_status, **column_values
        )
    )


def build_letter_page_column_values(
    letter_id: UUID, **column_values: object
) -> dict[str, object]:
    """Build the column values of the first page of a letter.

    Args:
        letter_id: The id of a saved letter.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all required columns. Each call has its own path.
    """
    invented_column_values: dict[str, object] = {
        "letter_id": letter_id,
        "page_number": 1,
        "storage_path": f"{uuid4()}/{letter_id}/{uuid4()}",
        "content_type": LetterPageContentType.JPEG,
    }
    return invented_column_values | column_values


def build_letter_page(letter_id: UUID, **column_values: object) -> LetterPage:
    """Build a new, unsaved `LetterPage` with invented data.

    Args:
        letter_id: The id of a saved letter.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The page. Add it to a session to save it.
    """
    return LetterPage(**build_letter_page_column_values(letter_id, **column_values))


def build_letter_explanation_column_values(
    letter_id: UUID, **column_values: object
) -> dict[str, object]:
    """Build the column values of a sure explanation with invented data.

    Args:
        letter_id: The id of a saved letter.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all required columns.
    """
    invented_column_values: dict[str, object] = {
        "letter_id": letter_id,
        "summary_encrypted": INVENTED_ENCRYPTED_VALUE,
        "required_actions_encrypted": INVENTED_ENCRYPTED_VALUE,
        "confidence_level": ExplanationConfidenceLevel.HIGH,
        "source_references": [
            {
                "knowledge_chunk_id": str(uuid4()),
                "title": "Invented source",
                "url": "https://example.invalid/source",
            }
        ],
        "is_uncertain": False,
        "official_sources_found": True,
    }
    return invented_column_values | column_values


def build_letter_explanation(
    letter_id: UUID, **column_values: object
) -> LetterExplanation:
    """Build a new, unsaved `LetterExplanation` with invented data.

    Args:
        letter_id: The id of a saved letter.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The explanation. Add it to a session to save it.
    """
    return LetterExplanation(
        **build_letter_explanation_column_values(letter_id, **column_values)
    )


def build_letter_header_version_column_values(
    letter_id: UUID, user_id: UUID, **column_values: object
) -> dict[str, object]:
    """Build the column values of version 1 from the AI, not confirmed yet.

    Args:
        letter_id: The id of a saved letter.
        user_id: The id of the user who owns this letter.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all required columns.
    """
    invented_column_values: dict[str, object] = {
        "letter_id": letter_id,
        "user_id": user_id,
        "version_number": 1,
        "version_source": LetterHeaderVersionSource.EXTRACTED,
        "header_encrypted": INVENTED_ENCRYPTED_VALUE,
    }
    return invented_column_values | column_values


def build_letter_header_version(
    letter_id: UUID, user_id: UUID, **column_values: object
) -> LetterHeaderVersion:
    """Build a new, unsaved `LetterHeaderVersion` with invented data.

    Args:
        letter_id: The id of a saved letter.
        user_id: The id of the user who owns this letter.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The header version. Add it to a session to save it.
    """
    return LetterHeaderVersion(
        **build_letter_header_version_column_values(letter_id, user_id, **column_values)
    )


def build_letter_translation(
    letter_id: UUID, **column_values: object
) -> LetterTranslation:
    """Build a new, unsaved `LetterTranslation` with invented data.

    Args:
        letter_id: The id of a saved letter.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The translation. Add it to a session to save it.
    """
    invented_column_values: dict[str, object] = {
        "letter_id": letter_id,
        "translation_encrypted": INVENTED_ENCRYPTED_VALUE,
    }
    return LetterTranslation(**(invented_column_values | column_values))
