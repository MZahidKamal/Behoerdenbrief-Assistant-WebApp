"""The texts and PDFs of reply documents, for the job with a new encryption key.

Both must change together (MEMORY D-336). So the column of the text is not one
of the normal encrypted columns of the job.
"""

from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.key_rotation import RotatedFiles, RowWithFile
from app.features.letters.ownership_service import select_letter_against_deletion
from app.features.replies import repository
from app.features.replies.models import ReplyDocument
from app.integrations.storage.base import StorageBucket


async def lock_document_and_letter(
    database_session: AsyncSession, reply_document_id: UUID
) -> RowWithFile | None:
    """Lock a document, and first its letter.

    A deletion locks the letter before it reads the paths. So it either sees the
    new path, or this function finds no document any more.

    Args:
        database_session: The session of the job.
        reply_document_id: The document.

    Returns:
        The document as it is now. `None` when it is gone, or when a new text
        is being generated.
    """
    letter_id = await repository.find_letter_id_of_document(
        database_session, reply_document_id
    )
    if letter_id is None:
        return None
    await database_session.execute(select_letter_against_deletion(letter_id))
    return await repository.lock_document_file(database_session, reply_document_id)


async def _save_new_document_file(
    database_session: AsyncSession,
    old_row: RowWithFile,
    new_row: RowWithFile,
    _key_version: int,
) -> None:
    # The version is in the first byte of the text, so it has no column.
    await repository.save_new_document_file(database_session, old_row, new_row)


REPLY_DOCUMENT_FILES: Final = RotatedFiles(
    table_name=ReplyDocument.__tablename__,
    path_column_name=ReplyDocument.pdf_storage_path.key,
    text_column_name=ReplyDocument.german_text_encrypted.key,
    bucket=StorageBucket.REPLIES,
    find_next=repository.find_document_with_old_key,
    lock_row=lock_document_and_letter,
    save_new_file=_save_new_document_file,
)
