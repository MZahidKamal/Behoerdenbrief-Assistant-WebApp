"""Write the encrypted columns of a preview (SECURITY §5.3).

The first preview and the reply chat both save them, so the rules stand here once.
Nothing here sends anything to the database.
"""

from collections.abc import Sequence
from datetime import datetime

from app.core.encryption import (
    EncryptionKeys,
    encrypt_json_column_value,
    encrypt_text_column_value,
)
from app.features.replies.models import ReplyPreview


def set_preview_text(
    preview: ReplyPreview,
    preview_text: str,
    *,
    changed_at: datetime,
    encryption_keys: EncryptionKeys,
) -> None:
    """Set a new text together with the time of its change.

    The time makes an older German letter look outdated. So call it only when the
    text is really another one (MEMORY D-336).

    Args:
        preview: The locked row.
        preview_text: The new Bengali text.
        changed_at: The current time.
        encryption_keys: The keys for the text.
    """
    preview.bengali_preview_encrypted = encrypt_text_column_value(
        preview_text,
        ReplyPreview.__tablename__,
        "bengali_preview_encrypted",
        preview.id,
        encryption_keys,
    )
    preview.text_changed_at = changed_at


def set_open_questions(
    preview: ReplyPreview,
    open_questions: Sequence[str],
    *,
    encryption_keys: EncryptionKeys,
) -> None:
    """Set the list of the open questions.

    Args:
        preview: The locked row.
        open_questions: The whole new list. No question is an encrypted empty
            list, never an empty column.
        encryption_keys: The keys for the texts.
    """
    preview.open_questions_encrypted = encrypt_json_column_value(
        list(open_questions),
        ReplyPreview.__tablename__,
        "open_questions_encrypted",
        preview.id,
        encryption_keys,
    )
