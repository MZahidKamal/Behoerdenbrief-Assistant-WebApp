"""The stored explanation of one letter, readable for a later step.

A module of its own, because `letters/service.py` is for the pages of the user.
The tool `get_letter_details` and the reply preview use it (RAG §7.3, §7.8).
"""

from datetime import date
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import (
    EncryptionKeys,
    decrypt_json_column_value,
    decrypt_text_column_value,
)
from app.core.hidden_values_model import HiddenValuesModel
from app.features.letters import repository
from app.features.letters.models import LetterExplanation
from app.features.letters.schemas import LetterRequiredAction


class ExplanationFacts(HiddenValuesModel):
    """What the explanation says, without its German quote and its sources.

    Attributes:
        summary: What the letter says, in Bengali.
        required_actions: What the user must do.
        deadline: The date of the user, else the one that the AI has found.
        reply_needed: Whether the letter wants a reply; `None` when unknown.
        reply_needed_reason: Why a reply is needed or not.
        uncertainty_note: What is not clear. The tool does not give it to the model.
    """

    summary: str
    required_actions: tuple[LetterRequiredAction, ...]
    deadline: date | None
    reply_needed: bool | None
    reply_needed_reason: str | None
    uncertainty_note: str | None


async def find_explanation_facts(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    encryption_keys: EncryptionKeys,
) -> ExplanationFacts | None:
    """Read and decrypt the explanation of one letter of this user.

    Args:
        database_session: The session of the caller. It is only read.
        user_id: The user who must own the letter.
        letter_id: The letter.
        encryption_keys: The keys for the texts.

    Returns:
        The facts, or `None` when the letter has no explanation, belongs to
        another user or does not exist. All three look the same.

    Raises:
        DecryptionFailedError: One stored text cannot be read.
    """
    found = await repository.find_explanation_of_user(
        database_session, letter_id, user_id
    )
    if found is None:
        return None

    explanation = found.explanation

    def decrypt_text(value: bytes | None, column_name: str) -> str | None:
        return decrypt_text_column_value(
            value,
            LetterExplanation.__tablename__,
            column_name,
            explanation.id,
            encryption_keys,
        )

    required_actions = decrypt_json_column_value(
        explanation.required_actions_encrypted,
        LetterExplanation.__tablename__,
        "required_actions_encrypted",
        explanation.id,
        encryption_keys,
    )
    return ExplanationFacts.model_validate(
        {
            "summary": decrypt_text(explanation.summary_encrypted, "summary_encrypted"),
            "required_actions": required_actions,
            "deadline": found.effective_deadline,
            "reply_needed": found.reply_needed,
            "reply_needed_reason": decrypt_text(
                explanation.reply_needed_reason_encrypted,
                "reply_needed_reason_encrypted",
            ),
            "uncertainty_note": decrypt_text(
                explanation.uncertainty_note_encrypted, "uncertainty_note_encrypted"
            ),
        }
    )
