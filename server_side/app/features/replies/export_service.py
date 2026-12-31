"""The reply to one letter for the data export (PRD H-06, MEMORY D-371).

A module of its own, because it needs the letter with its owner, and
`letters/service.py` calls `replies/service.py`. Both in one module would be a
circle.

Every field is named here one by one. So a new column never gets into the export
by itself (SECURITY §16.3).
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.data_export_content import ExportedContent, ExportedFile
from app.core.encryption import (
    EncryptionKeys,
    decrypt_json_column_value,
    decrypt_text_column_value,
)
from app.features.letters.ownership_service import select_own_letter_id
from app.features.replies import export_repository, repository
from app.features.replies.constants import ChatKind, DocumentStatus
from app.features.replies.models import LetterChatMessage, ReplyDocument, ReplyPreview
from app.integrations.storage.base import StorageBucket


async def read_reply_for_export(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    encryption_keys: EncryptionKeys,
) -> ExportedContent | None:
    """Read and decrypt both chats, the preview, the draft and the versions.

    The letter chat has a name of its own, so nobody takes it for a part of the
    reply. A part that does not exist yet has no entry. A chat answer that waits or
    that failed has no text, so it is left out.

    Args:
        database_session: The session of the caller. It is only read.
        user_id: The user who must own the letter.
        letter_id: The letter.
        encryption_keys: The keys for the texts.

    Returns:
        The values and the PDFs, or `None` when there is nothing yet. A letter
        of another user looks the same.

    Raises:
        DecryptionFailedError: One stored text cannot be read.
    """
    own_letter_id = select_own_letter_id(letter_id, user_id)
    preview = await repository.find_reply_preview(database_session, own_letter_id)
    explanation_messages = await repository.list_chat_messages(
        database_session, own_letter_id, ChatKind.EXPLANATION
    )
    reply_messages = await repository.list_chat_messages(
        database_session, own_letter_id, ChatKind.REPLY
    )
    documents = await export_repository.list_complete_reply_documents(
        database_session, own_letter_id
    )

    values: dict[str, object] = {}
    if preview is not None and preview.bengali_preview_encrypted is not None:
        values["preview"] = _build_preview(preview, encryption_keys)
    if explanation_chat := [
        _build_message(message, encryption_keys)
        for message in explanation_messages
        if message.message_text_encrypted is not None
    ]:
        values["explanation_chat"] = explanation_chat
    if reply_chat := [
        # Only an answer in this chat can change the preview.
        _build_message(message, encryption_keys)
        | {"preview_was_updated": message.preview_was_updated}
        for message in reply_messages
        if message.message_text_encrypted is not None
    ]:
        values["reply_chat"] = reply_chat

    files: list[ExportedFile] = []
    versions: list[dict[str, object]] = []
    for document in documents:
        # A first draft that waits or that failed has neither text nor PDF.
        if document.pdf_storage_path is None:
            continue
        file = _build_pdf_file(document, document.pdf_storage_path)
        files.append(file)
        document_values = _build_document(document, file.file_name, encryption_keys)
        if document.document_status == DocumentStatus.DRAFT:
            values["draft"] = document_values
        else:
            versions.append(document_values)
    if versions:
        values["versions"] = versions
    return ExportedContent(values=values, files=tuple(files)) if values else None


def _build_preview(
    preview: ReplyPreview, encryption_keys: EncryptionKeys
) -> dict[str, object]:
    return {
        "preview_text": decrypt_text_column_value(
            preview.bengali_preview_encrypted,
            ReplyPreview.__tablename__,
            "bengali_preview_encrypted",
            preview.id,
            encryption_keys,
        ),
        "open_questions": decrypt_json_column_value(
            preview.open_questions_encrypted,
            ReplyPreview.__tablename__,
            "open_questions_encrypted",
            preview.id,
            encryption_keys,
        ),
        "text_changed_at": preview.text_changed_at,
    }


def _build_message(
    message: LetterChatMessage, encryption_keys: EncryptionKeys
) -> dict[str, object]:
    return {
        "sender_role": message.sender_role,
        "message_text": decrypt_text_column_value(
            message.message_text_encrypted,
            LetterChatMessage.__tablename__,
            "message_text_encrypted",
            message.id,
            encryption_keys,
        ),
        "answer_basis": message.answer_basis,
        # Without the id of the chunk, because it is an id of another table.
        "sources": [
            {"title": reference["title"], "url": reference["url"]}
            for reference in message.source_references
        ],
        "created_at": message.created_at,
    }


def _build_pdf_file(document: ReplyDocument, storage_path: str) -> ExportedFile:
    # The draft has no number.
    name = (
        "reply-draft"
        if document.version_number is None
        else f"reply-version-{document.version_number}"
    )
    return ExportedFile(
        bucket=StorageBucket.REPLIES,
        storage_path=storage_path,
        file_name=f"{name}.pdf",
    )


def _build_document(
    document: ReplyDocument, file_name: str, encryption_keys: EncryptionKeys
) -> dict[str, object]:
    return {
        "version_number": document.version_number,
        "document_status": document.document_status,
        "german_text": decrypt_text_column_value(
            document.german_text_encrypted,
            ReplyDocument.__tablename__,
            "german_text_encrypted",
            document.id,
            encryption_keys,
        ),
        "file_name": file_name,
        "delivery_method": document.delivery_method,
        "locked_at": document.locked_at,
        "downloaded_at": document.downloaded_at,
        "emailed_at": document.emailed_at,
        "sent_on": document.sent_on,
        "created_at": document.created_at,
    }
