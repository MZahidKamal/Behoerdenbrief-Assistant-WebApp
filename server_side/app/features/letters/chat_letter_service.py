"""What a chat answer or a step of the reply needs from its letter (RAG §7.3).

A module of its own, because `letters/service.py` is for the pages of the user.
Only the worker uses it: the owner was checked when the work was saved.
"""

from dataclasses import dataclass
from typing import Any, cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import (
    EncryptionKeys,
    decrypt_json_column_value,
    decrypt_text_column_value,
)
from app.features.letters import repository
from app.features.letters.constants import LetterProcessingStatus
from app.features.letters.models import Letter


# `repr=False`: the text of a letter must not reach a log line (SECURITY §15).
@dataclass(frozen=True, kw_only=True, repr=False)
class LetterForChat:
    """One letter, readable for a chat answer.

    Attributes:
        user_id: The owner.
        authority_id: The authority in use. A ready letter always has one.
        letter_text: The text of all pages; `None` for a composed letter.
        source_chunk_ids: The chunks behind the explanation, in their order.
            Some of them can be gone.
    """

    user_id: UUID
    authority_id: UUID | None
    letter_text: str | None
    source_chunk_ids: tuple[UUID, ...]


@dataclass(frozen=True, kw_only=True, repr=False)
class LetterForReply(LetterForChat):
    """The same letter for the preview and the German letter.

    Attributes:
        is_ready: Whether the work on the letter itself has ended well.
        search_queries: The queries of the first search, for a new search when a
            source is gone (RAG §6.2). Empty for a letter without queries.
    """

    is_ready: bool
    search_queries: tuple[str, ...]


async def find_letter_for_chat(
    database_session: AsyncSession,
    *,
    letter_id: UUID,
    encryption_keys: EncryptionKeys,
) -> LetterForChat | None:
    """Read and decrypt what a chat answer needs from its letter.

    Args:
        database_session: The session of the worker. It is only read.
        letter_id: The letter of the chat.
        encryption_keys: The keys for the text.

    Returns:
        The letter, or `None` when the user has deleted it.

    Raises:
        DecryptionFailedError: The stored text cannot be read.
    """
    found = await repository.find_letter_with_source_references(
        database_session, letter_id
    )
    return None if found is None else _build_letter_for_chat(*found, encryption_keys)


async def find_letter_for_reply(
    database_session: AsyncSession,
    *,
    letter_id: UUID,
    encryption_keys: EncryptionKeys,
) -> LetterForReply | None:
    """Read and decrypt what the preview and the German letter need.

    Args:
        database_session: The session of the worker. It is only read.
        letter_id: The letter of the reply.
        encryption_keys: The keys for the texts.

    Returns:
        The letter, or `None` when the user has deleted it.

    Raises:
        DecryptionFailedError: A stored text cannot be read.
    """
    found = await repository.find_letter_with_source_references(
        database_session, letter_id
    )
    if found is None:
        return None
    letter = found[0]
    letter_for_chat = _build_letter_for_chat(*found, encryption_keys)
    search_queries = decrypt_json_column_value(
        letter.search_queries_encrypted,
        Letter.__tablename__,
        "search_queries_encrypted",
        letter.id,
        encryption_keys,
    )
    return LetterForReply(
        user_id=letter_for_chat.user_id,
        authority_id=letter_for_chat.authority_id,
        letter_text=letter_for_chat.letter_text,
        source_chunk_ids=letter_for_chat.source_chunk_ids,
        is_ready=letter.processing_status == LetterProcessingStatus.READY,
        search_queries=tuple(cast(list[str], search_queries or [])),
    )


def _build_letter_for_chat(
    letter: Letter,
    source_references: list[dict[str, Any]],
    encryption_keys: EncryptionKeys,
) -> LetterForChat:
    return LetterForChat(
        user_id=letter.user_id,
        authority_id=letter.authority_id,
        letter_text=decrypt_text_column_value(
            letter.extracted_text_encrypted,
            Letter.__tablename__,
            "extracted_text_encrypted",
            letter.id,
            encryption_keys,
        ),
        source_chunk_ids=tuple(
            UUID(reference["knowledge_chunk_id"]) for reference in source_references
        ),
    )
