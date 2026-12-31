"""One invented answer for each AI step, for `LLM_PROVIDER=fake`.

The full-stack tests use them (ARCHITECTURE §9.3). All answers are about the
same invented letter, so the steps fit together. The authority, the people and
the numbers do not exist. A test sends each answer through the real checks of
its step.

The recognition can name no authority: its id is different in every database,
and a real answer needs a tool call first (TASKS T-361).
"""

import json
from collections.abc import Mapping
from functools import cache
from types import MappingProxyType
from typing import Final

from app.integrations.llm.base import LlmAnswerEndReason, LlmRequest, LlmResult
from app.integrations.llm.prompt_files import (
    PROMPT_FILES_DIRECTORY,
    PromptStep,
    load_prompt_file,
)

# The deadline is far away, so the letter is never overdue in a test.
FAKE_LETTER_TEXT: Final = (
    "Amt für Beispiele Musterstadt\n"
    "Kundennummer: K 123 456\n"
    "Musterstadt, 02.11.2026\n"
    "Bitte schicken Sie das Formular bis zum 03.12.2099 zurück."
)
_FAKE_DEADLINE: Final = {"date": "2099-12-03", "quote": "bis zum 03.12.2099"}

# Invented numbers, so the counting of the tokens has something to count.
_FAKE_INPUT_TOKENS: Final = 100
_FAKE_OUTPUT_TOKENS: Final = 50

# A step with a model and a prompt file needs its line here; a test finds a
# missing one.
FAKE_STEP_ANSWERS: Final[Mapping[PromptStep, Mapping[str, object]]] = MappingProxyType(
    {
        PromptStep.LETTER_READING: {
            "extracted_text": FAKE_LETTER_TEXT,
            "header": {
                "sender": {
                    "authority_name": "Amt für Beispiele Musterstadt",
                    "department": "Abteilung Muster",
                    "officer_name": "Frau Beispiel",
                    "phone": "030 000 000",
                    "email": "kontakt@musteramt.example",
                    "address": "Beispielweg 1\n12345 Musterstadt",
                },
                "receiver": {
                    "name": "Karim Musterperson",
                    "address": "Erfundener Weg 2\n12345 Musterstadt",
                },
                "letter_date": "2026-11-02",
                "deadlines": [_FAKE_DEADLINE],
                "reference_numbers": [
                    {
                        "kind": "kundennummer",
                        "label": "Kundennummer",
                        "value": "K 123 456",
                    }
                ],
            },
            "detected_topic": "Formular einreichen",
            "search_queries": ["Formular Frist", "Unterlagen nachreichen"],
            "readability": "good",
        },
        PromptStep.TRANSLATION: {
            "paragraphs": [
                {
                    "segments": [
                        {"text": "আপনার গ্রাহক নম্বর ", "reference_value": None},
                        {"text": "K 123 456", "reference_value": "K 123 456"},
                    ]
                },
                {
                    "segments": [
                        {
                            "text": "ফর্মটি 03.12.2099 তারিখের মধ্যে ফেরত পাঠান।",
                            "reference_value": None,
                        }
                    ]
                },
            ]
        },
        PromptStep.AUTHORITY_RECOGNITION: {
            "authority_id": None,
            "confidence_level": "low",
            "reason": "Das Amt ist erfunden.",
        },
        PromptStep.EXPLANATION: {
            "summary": "অফিস একটি ফর্ম চায়।",
            "required_actions": [
                {
                    "action": "ফর্মটি পূরণ করে ফেরত পাঠান",
                    "needed_documents": [],
                    "due_date": "2099-12-03",
                }
            ],
            "deadline": _FAKE_DEADLINE,
            "reply_needed": True,
            "reply_needed_reason": "ফর্মটি ফেরত পাঠাতে হবে।",
            "confidence_level": "high",
            "uncertainty_note": None,
            "used_knowledge_ids": [],
        },
        PromptStep.REPLY_PREVIEW: {
            "preview_text": (
                "উদ্দেশ্য:\nআমি ফর্মটি পাঠাচ্ছি।\n\n"
                "বিষয়বস্তু:\nআমি 03.12.2099 তারিখের আগে উত্তর দিচ্ছি।"
            ),
            "open_questions": [],
        },
        PromptStep.REPLY_CHAT_ANSWER: {
            "answer_text": "চিঠিতে লেখা আছে, আপনাকে ফর্মটি পাঠাতে হবে।",
            "answer_basis": "letter",
            "used_knowledge_ids": [],
        },
        PromptStep.EXPLANATION_CHAT: {
            "answer_text": "চিঠি অনুযায়ী উত্তর দেওয়ার শেষ তারিখ 03.12.2099।",
            "answer_basis": "letter",
            "used_knowledge_ids": [],
        },
        PromptStep.GERMAN_LETTER: {
            "subject": "Formular zu Ihrem Schreiben",
            "body_paragraphs": [
                "hiermit beantworte ich Ihr Schreiben.",
                "Das Formular habe ich ausgefüllt.",
            ],
            "attachments": [],
        },
    }
)


def build_fake_step_answer(request: LlmRequest) -> LlmResult:
    """Give the invented answer of the step that sent a request.

    Args:
        request: The request. Its system prompt tells the step, because each
            step has its own prompt files.

    Returns:
        The complete answer with invented token counts.

    Raises:
        AssertionError: The prompt belongs to no step with an answer.
    """
    prompt_step = _read_steps_by_prompt_text().get(request.system_prompt)
    if prompt_step is None:
        # The prompt is not repeated: no prompt goes into an error (RULES §8).
        raise AssertionError("The fake LLM provider has no invented answer here.")
    return LlmResult(
        text=json.dumps(FAKE_STEP_ANSWERS[prompt_step]),
        input_tokens=_FAKE_INPUT_TOKENS,
        output_tokens=_FAKE_OUTPUT_TOKENS,
        end_reason=LlmAnswerEndReason.COMPLETE,
    )


@cache
def _read_steps_by_prompt_text() -> Mapping[str, PromptStep]:
    # Every version of a prompt, because the settings choose the version.
    return {
        load_prompt_file(prompt_step, int(file.stem.rpartition("_v")[2])).text: (
            prompt_step
        )
        for prompt_step in FAKE_STEP_ANSWERS
        for file in PROMPT_FILES_DIRECTORY.glob(f"{prompt_step}_v*.md")
    }
