"""Invented answers of a model about a letter, sent through the fake provider.

The letter, the authority, the people and the numbers do not exist.
"""

import json
from collections.abc import Mapping
from typing import Final

from app.features.letters.letter_reading import (
    build_letter_reading_request,
    read_letter_answer,
)
from app.features.letters.schemas import LetterReadingResult
from app.integrations.llm.base import (
    LlmAnswerEndReason,
    LlmImagePart,
    LlmImageType,
    LlmResult,
)
from app.integrations.llm.prompt_files import PromptStep, load_prompt_file
from app.integrations.llm.providers.fake import FakeLlmProvider

INVENTED_LETTER_TEXT: Final = (
    "Amt für Beispiele Musterstadt\n"
    "Kundennummer: K 123 456\n"
    "Musterstadt, 02.11.2026\n"
    "Bitte schicken Sie das Formular bis zum 03.12.2026 zurück."
)
INVENTED_DEADLINE: Final = {"date": "2026-12-03", "quote": "bis zum 03.12.2026"}
INVENTED_REFERENCE_NUMBER: Final = {
    "kind": "kundennummer",
    "label": "Kundennummer",
    "value": "K 123 456",
}


def build_page_image(image_content: bytes = b"invented page") -> LlmImagePart:
    """Build one page image with invented bytes.

    Args:
        image_content: The bytes, so a test can tell the pages apart.

    Returns:
        The image part for a request.
    """
    return LlmImagePart(image_type=LlmImageType.JPEG, image_content=image_content)


def build_letter_answer(
    header: Mapping[str, object] | None = None,
    sender: Mapping[str, object] | None = None,
    receiver: Mapping[str, object] | None = None,
    **values: object,
) -> dict[str, object]:
    """Build the values of a complete answer about the invented letter.

    Args:
        header: Fields of the header to set instead of the invented ones.
        sender: The same for the sender.
        receiver: The same for the receiver.
        **values: The same for the outer fields, for example `readability`.

    Returns:
        The values in the form that the model must write.
    """
    answer: dict[str, object] = {
        "extracted_text": INVENTED_LETTER_TEXT,
        "header": {
            "sender": {
                "authority_name": "Amt für Beispiele Musterstadt",
                "department": "Abteilung Muster",
                "officer_name": "Frau Beispiel",
                "phone": "030 000 000",
                "email": "kontakt@musteramt.example",
                "address": "Beispielweg 1\n12345 Musterstadt",
                **(sender or {}),
            },
            "receiver": {
                "name": "Karim Musterperson",
                "address": "Erfundener Weg 2\n12345 Musterstadt",
                **(receiver or {}),
            },
            "letter_date": "2026-11-02",
            "deadlines": [INVENTED_DEADLINE],
            "reference_numbers": [INVENTED_REFERENCE_NUMBER],
            **(header or {}),
        },
        "detected_topic": "Formular einreichen",
        "search_queries": ["Formular Frist", "Unterlagen nachreichen"],
        "readability": "good",
    }
    return answer | values


async def read_answer_text(
    answer_text: str,
    end_reason: LlmAnswerEndReason = LlmAnswerEndReason.COMPLETE,
) -> LetterReadingResult:
    """Send the letter request to the fake provider and read its answer.

    Args:
        answer_text: What the fake model writes.
        end_reason: Why the fake model stopped.

    Returns:
        The checked result.
    """
    provider = FakeLlmProvider(
        [
            LlmResult(
                text=answer_text, input_tokens=9, output_tokens=8, end_reason=end_reason
            )
        ]
    )
    request = build_letter_reading_request(
        [build_page_image()], load_prompt_file(PromptStep.LETTER_READING, 1)
    )
    return read_letter_answer(await provider.generate_answer(request, "invented-model"))


async def read_answer(answer: Mapping[str, object]) -> LetterReadingResult:
    """Read an answer that is given as values.

    Args:
        answer: The values, for example from `build_letter_answer`.

    Returns:
        The checked result.
    """
    return await read_answer_text(json.dumps(answer))
