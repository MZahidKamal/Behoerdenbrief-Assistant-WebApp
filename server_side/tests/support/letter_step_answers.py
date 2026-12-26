"""Invented answers for the steps after the letter reading.

They go through the fake provider, like a real answer. The letters, authorities
and numbers do not exist.
"""

import json
from collections.abc import Mapping, Sequence
from typing import Final

from app.features.letters.letter_translation import (
    build_letter_translation_request,
    read_translation_answer,
)
from app.features.letters.schemas import LetterTranslationResult
from app.integrations.llm.answers import (
    LlmAnswer,
    LlmAnswerInvalidError,
    LlmAnswerProblem,
    build_answer_json_schema,
)
from app.integrations.llm.base import LlmAnswerEndReason, LlmRequest, LlmResult
from app.integrations.llm.prompt_files import PromptStep, load_prompt_file
from app.integrations.llm.providers.fake import FakeLlmProvider
from tests.support.letter_answers import INVENTED_LETTER_TEXT

INVENTED_BENGALI_TEXT: Final = "আপনার গ্রাহক নম্বর "


async def send_to_fake_model(
    request: LlmRequest,
    answer: object,
    end_reason: LlmAnswerEndReason = LlmAnswerEndReason.COMPLETE,
) -> LlmResult:
    """Send a request to the fake provider, which gives an answer as JSON.

    Args:
        request: The request of the step.
        answer: The values that the fake model writes.
        end_reason: Why the fake model stopped.

    Returns:
        The result of the provider.
    """
    provider = FakeLlmProvider(
        [
            LlmResult(
                text=json.dumps(answer),
                input_tokens=9,
                output_tokens=8,
                end_reason=end_reason,
            )
        ]
    )
    return await provider.generate_answer(request, "invented-model")


def build_segment(text: str, reference_value: str | None = None) -> dict[str, object]:
    """Build one segment of a translation.

    Args:
        text: The text of the segment.
        reference_value: The marked number, or `None`.

    Returns:
        The segment as the model writes it.
    """
    return {"text": text, "reference_value": reference_value}


async def read_translation(
    paragraphs: Sequence[Sequence[Mapping[str, object]]],
    letter_text: str = INVENTED_LETTER_TEXT,
    end_reason: LlmAnswerEndReason = LlmAnswerEndReason.COMPLETE,
) -> LetterTranslationResult:
    """Read an answer with these paragraphs.

    Args:
        paragraphs: The segments of each paragraph.
        letter_text: The letter that was translated.
        end_reason: Why the fake model stopped.

    Returns:
        The checked translation.
    """
    request = build_letter_translation_request(
        letter_text or "Leer", load_prompt_file(PromptStep.TRANSLATION, 1)
    )
    answer = {"paragraphs": [{"segments": segments} for segments in paragraphs]}
    llm_result = await send_to_fake_model(request, answer, end_reason)
    return read_translation_answer(llm_result, letter_text)


async def find_translation_problem(
    paragraphs: Sequence[Sequence[Mapping[str, object]]],
    letter_text: str = INVENTED_LETTER_TEXT,
) -> LlmAnswerProblem | None:
    """Find out why a translation is refused.

    Args:
        paragraphs: The segments of each paragraph.
        letter_text: The letter that was translated.

    Returns:
        The reason, or `None` when the translation is accepted.
    """
    try:
        await read_translation(paragraphs, letter_text)
    except LlmAnswerInvalidError as error:
        return error.problem
    return None


def count_nullable_fields(answer_class: type[LlmAnswer]) -> int:
    """Check that the JSON schema of an answer is simple, and count its nulls.

    Both providers know only a part of JSON Schema.

    Args:
        answer_class: The form of the step.

    Returns:
        How many fields can be `null`. One provider allows at most 16.
    """
    nullable_field_count = 0
    open_schemas: list[object] = [build_answer_json_schema(answer_class)]
    while open_schemas:
        schema = open_schemas.pop()
        assert isinstance(schema, dict)
        assert schema.get("description")
        assert set(schema) <= {
            "type",
            "description",
            "properties",
            "required",
            "additionalProperties",
            "items",
            "enum",
            "anyOf",
        }
        nullable_field_count += "anyOf" in schema
        open_schemas.extend(schema.get("properties", {}).values())
        inner_schemas = [schema.get("items"), *schema.get("anyOf", [])]
        open_schemas.extend(
            inner_schema
            for inner_schema in inner_schemas
            if isinstance(inner_schema, dict) and "properties" in inner_schema
        )
    return nullable_field_count
