"""Invented answers for the steps after the letter reading.

They go through the fake provider, like a real answer. The letters, authorities
and numbers do not exist.
"""

import json
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Final
from uuid import UUID

from app.features.letters.letter_explanation import (
    build_letter_explanation_request,
    read_explanation_answer,
)
from app.features.letters.letter_translation import (
    build_letter_translation_request,
    read_translation_answer,
)
from app.features.letters.schemas import (
    LetterExplanationResult,
    LetterTranslationResult,
)
from app.integrations.llm.answers import (
    LlmAnswer,
    LlmAnswerInvalidError,
    LlmAnswerProblem,
    build_answer_json_schema,
)
from app.integrations.llm.base import LlmAnswerEndReason, LlmRequest, LlmResult
from app.integrations.llm.prompt_building import KnowledgeBlock
from app.integrations.llm.prompt_files import PromptStep, load_prompt_file
from app.integrations.llm.providers.fake import FakeLlmProvider
from tests.support.letter_answers import INVENTED_DEADLINE, INVENTED_LETTER_TEXT

INVENTED_BENGALI_TEXT: Final = "আপনার গ্রাহক নম্বর "
INVENTED_SUMMARY: Final = "আপনার চিঠি থেকে: অফিস একটি ফর্ম চায়।"
INVENTED_LETTER_DATE: Final = date(2026, 11, 2)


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


def build_explanation_answer(**values: object) -> dict[str, object]:
    """Build a complete explanation of the invented letter.

    Args:
        **values: Fields to set instead of the invented ones.

    Returns:
        The values in the form that the model must write.
    """
    answer: dict[str, object] = {
        "summary": INVENTED_SUMMARY,
        "required_actions": [
            {
                "action": "ফর্মটি পূরণ করুন",
                "needed_documents": ["আয়ের প্রমাণ"],
                "due_date": "2026-12-03",
            }
        ],
        "deadline": INVENTED_DEADLINE,
        "reply_needed": True,
        "reply_needed_reason": "ফর্মটি ফেরত পাঠাতে হবে।",
        "confidence_level": "high",
        "uncertainty_note": None,
        "used_knowledge_ids": [],
    }
    return answer | values


async def read_explanation(
    answer: Mapping[str, object],
    letter_text: str = INVENTED_LETTER_TEXT,
    letter_date: date | None = INVENTED_LETTER_DATE,
    knowledge_ids: Sequence[UUID] = (),
    end_reason: LlmAnswerEndReason = LlmAnswerEndReason.COMPLETE,
) -> LetterExplanationResult:
    """Read an explanation that is given as values.

    Args:
        answer: The values, for example from `build_explanation_answer`.
        letter_text: The letter that was explained.
        letter_date: The date of the letter.
        knowledge_ids: The ids of the knowledge blocks that were sent.
        end_reason: Why the fake model stopped.

    Returns:
        The checked explanation.
    """
    request = build_letter_explanation_request(
        letter_text or "Leer",
        [
            KnowledgeBlock(
                chunk_id=knowledge_id,
                title="Erfundene Quelle",
                source_url=None,
                text="Erfundener Text einer Quelle.",
            )
            for knowledge_id in knowledge_ids
        ],
        load_prompt_file(PromptStep.EXPLANATION, 1),
    )
    llm_result = await send_to_fake_model(request, answer, end_reason)
    return read_explanation_answer(llm_result, letter_text, letter_date, knowledge_ids)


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
