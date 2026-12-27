"""Invented German letters of the model. No person and no number exists."""

from collections.abc import Sequence

from app.features.replies.german_letter import (
    build_german_letter_request,
    read_german_letter_answer,
)
from app.features.replies.schemas import GermanLetterResult
from app.integrations.llm.base import LlmAnswerEndReason
from app.integrations.llm.prompt_files import PromptStep, load_prompt_file
from tests.support.letter_answers import INVENTED_LETTER_TEXT
from tests.support.letter_step_answers import send_to_fake_model
from tests.support.reply_step_answers import INVENTED_PREVIEW_TEXT


def build_german_letter_answer(**values: object) -> dict[str, object]:
    """Build a letter that fits to the invented preview.

    Args:
        **values: Fields to set instead of the invented ones.

    Returns:
        The values in the form that the model must write.
    """
    answer: dict[str, object] = {
        "subject": "Unterlagen zu meinem Antrag",
        "body_paragraphs": [
            "ich sende Ihnen das ausgefüllte Formular.",
            "Meine Miete beträgt 450,00 €.",
        ],
        "attachments": ["Mietvertrag"],
    }
    return answer | values


async def read_german_letter(
    *,
    reply_preview: str = INVENTED_PREVIEW_TEXT,
    letter_text: str | None = INVENTED_LETTER_TEXT,
    reference_numbers: Sequence[str] = (),
    end_reason: LlmAnswerEndReason = LlmAnswerEndReason.COMPLETE,
    **values: object,
) -> GermanLetterResult:
    """Read an answer of the German letter step.

    Args:
        reply_preview: The preview that was sent.
        letter_text: The letter that was sent, or `None`.
        reference_numbers: The numbers of the header.
        end_reason: Why the fake model stopped.
        **values: Fields to set instead of the invented ones.

    Returns:
        The checked letter.
    """
    request = build_german_letter_request(
        letter_text=letter_text,
        knowledge_blocks=[],
        reply_preview=reply_preview,
        open_questions=[],
        prompt_file=load_prompt_file(PromptStep.GERMAN_LETTER, 1),
    )
    llm_result = await send_to_fake_model(
        request, build_german_letter_answer(**values), end_reason
    )
    return read_german_letter_answer(
        llm_result,
        reply_preview=reply_preview,
        letter_text=letter_text,
        reference_numbers=reference_numbers,
    )
