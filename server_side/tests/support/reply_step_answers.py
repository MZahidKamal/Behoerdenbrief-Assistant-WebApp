"""Invented answers for the preview of a reply, and one helper for all reply steps.

They go through the fake provider, like a real answer. The letters, authorities,
people and numbers do not exist.
"""

from collections.abc import Awaitable
from typing import Final

from app.features.letters.explanation_block import build_explanation_block
from app.features.replies.reply_preview import (
    build_reply_preview_request,
    read_reply_preview_answer,
)
from app.features.replies.schemas import ReplyPreviewResult
from app.integrations.llm.answers import LlmAnswerInvalidError, LlmAnswerProblem
from app.integrations.llm.base import LlmAnswerEndReason
from app.integrations.llm.prompt_building import TextBlock
from app.integrations.llm.prompt_files import PromptStep, load_prompt_file
from tests.support.letter_answers import INVENTED_LETTER_TEXT
from tests.support.letter_step_answers import send_to_fake_model

INVENTED_PREVIEW_TEXT: Final = (
    "উদ্দেশ্য:\nআমি ফর্মটি পাঠাচ্ছি।\n\n"
    "বিষয়বস্তু:\nআমার ভাড়া ৪৫০ ইউরো। আমি 03.12.2026 তারিখে উত্তর দিচ্ছি।\n\n"
    "সংযুক্তি:\nভাড়ার চুক্তি (Mietvertrag)"
)


def build_invented_explanation_block() -> TextBlock:
    """Build the block of a short explanation.

    Returns:
        The block `explanation` with only a summary.
    """
    return build_explanation_block(
        summary="অফিস একটি ফর্ম চায়।",
        required_actions=[],
        effective_deadline=None,
        reply_needed_reason=None,
        uncertainty_note=None,
    )


async def find_answer_problem(reading: Awaitable[object]) -> LlmAnswerProblem | None:
    """Find out why an answer is refused.

    Args:
        reading: The call of a function that reads an answer.

    Returns:
        The reason, or `None` when the answer is accepted.
    """
    try:
        await reading
    except LlmAnswerInvalidError as error:
        return error.problem
    return None


async def read_reply_preview(
    end_reason: LlmAnswerEndReason = LlmAnswerEndReason.COMPLETE, **values: object
) -> ReplyPreviewResult:
    """Read an answer of the preview step.

    Args:
        end_reason: Why the fake model stopped.
        **values: Fields to set instead of the invented ones.

    Returns:
        The checked preview.
    """
    request = build_reply_preview_request(
        INVENTED_LETTER_TEXT,
        build_invented_explanation_block(),
        [],
        load_prompt_file(PromptStep.REPLY_PREVIEW, 1),
    )
    answer = {"preview_text": INVENTED_PREVIEW_TEXT, "open_questions": []} | values
    return read_reply_preview_answer(
        await send_to_fake_model(request, answer, end_reason)
    )
