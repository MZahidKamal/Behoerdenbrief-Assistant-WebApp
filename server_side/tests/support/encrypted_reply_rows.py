"""Save rows of a letter and its reply with values that can be decrypted.

The factories write invented bytes. A test of a reader needs a real value, and
the encryption binds it to the id of its row (SECURITY §5.3). So the id is made
here, before the row is saved.
"""

from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.encryption import (
    encrypt_json_column_value,
    encrypt_text_column_value,
)
from app.features.replies.constants import ChatSenderRole, GenerationStatus
from tests.factories.letters import build_letter_explanation
from tests.factories.replies import build_chat_message, build_reply_preview
from tests.support.database_rows import save_and_commit_rows
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS


async def save_ready_preview(
    engine: AsyncEngine,
    letter_id: UUID,
    preview_text: str,
    open_questions: Sequence[str] = (),
    **column_values: object,
) -> UUID:
    """Save a finished preview with its open questions.

    Args:
        engine: The engine for the TestDB.
        letter_id: The id of a saved letter.
        preview_text: The Bengali text.
        open_questions: The open questions.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The id of the preview.
    """
    preview_id = uuid4()
    encrypted_values: dict[str, object] = {
        "id": preview_id,
        "bengali_preview_encrypted": encrypt_text_column_value(
            preview_text,
            "reply_previews",
            "bengali_preview_encrypted",
            preview_id,
            TEST_ENCRYPTION_KEYS,
        ),
        "open_questions_encrypted": encrypt_json_column_value(
            list(open_questions),
            "reply_previews",
            "open_questions_encrypted",
            preview_id,
            TEST_ENCRYPTION_KEYS,
        ),
    }
    await save_and_commit_rows(
        engine,
        build_reply_preview(
            letter_id, GenerationStatus.READY, **(encrypted_values | column_values)
        ),
    )
    return preview_id


async def save_ready_chat_message(
    engine: AsyncEngine,
    letter_id: UUID,
    sender_role: str,
    message_text: str,
    *,
    message_id: UUID | None = None,
    **column_values: object,
) -> UUID:
    """Save a question of the user or a finished answer.

    Args:
        engine: The engine for the TestDB.
        letter_id: The id of a saved letter.
        sender_role: Who wrote the message.
        message_text: The text.
        message_id: The id of the message; `None` for a new one.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The id of the message.
    """
    message_id = message_id or uuid4()
    encrypted_values: dict[str, Any] = {
        "id": message_id,
        "message_text_encrypted": encrypt_text_column_value(
            message_text,
            "letter_chat_messages",
            "message_text_encrypted",
            message_id,
            TEST_ENCRYPTION_KEYS,
        ),
    }
    encrypted_values.update(column_values)
    await save_and_commit_rows(
        engine, build_chat_message(letter_id, sender_role, **encrypted_values)
    )
    return message_id


async def save_user_messages(engine: AsyncEngine, letter_id: UUID, count: int) -> None:
    """Save several questions of the user in the reply chat.

    Args:
        engine: The engine for the TestDB.
        letter_id: The id of a saved letter.
        count: How many questions.
    """
    for number in range(count):
        await save_ready_chat_message(
            engine, letter_id, ChatSenderRole.USER, f"Frage {number}"
        )


async def save_explanation(
    engine: AsyncEngine,
    letter_id: UUID,
    *,
    summary: str,
    required_actions: Sequence[dict[str, object]] = (),
    reply_needed_reason: str | None = None,
    uncertainty_note: str | None = None,
    **column_values: object,
) -> UUID:
    """Save the explanation of a letter.

    Args:
        engine: The engine for the TestDB.
        letter_id: The id of a saved letter.
        summary: The Bengali summary.
        required_actions: The actions, each with `action`, `needed_documents`
            and `due_date`.
        reply_needed_reason: Why a reply is needed or not.
        uncertainty_note: What is not clear.
        **column_values: Other columns to set, for example the sources.

    Returns:
        The id of the explanation.
    """
    explanation_id = uuid4()
    await save_and_commit_rows(
        engine,
        build_letter_explanation(
            letter_id,
            id=explanation_id,
            summary_encrypted=encrypt_text_column_value(
                summary,
                "letter_explanations",
                "summary_encrypted",
                explanation_id,
                TEST_ENCRYPTION_KEYS,
            ),
            required_actions_encrypted=encrypt_json_column_value(
                [dict(action) for action in required_actions],  # type: ignore[arg-type]  # Tests give only JSON values.
                "letter_explanations",
                "required_actions_encrypted",
                explanation_id,
                TEST_ENCRYPTION_KEYS,
            ),
            reply_needed_reason_encrypted=encrypt_text_column_value(
                reply_needed_reason,
                "letter_explanations",
                "reply_needed_reason_encrypted",
                explanation_id,
                TEST_ENCRYPTION_KEYS,
            ),
            uncertainty_note_encrypted=encrypt_text_column_value(
                uncertainty_note,
                "letter_explanations",
                "uncertainty_note_encrypted",
                explanation_id,
                TEST_ENCRYPTION_KEYS,
            ),
            **column_values,
        ),
    )
    return explanation_id
