"""Invented answers for the reply chat. The letters and the numbers do not exist."""

from collections.abc import Sequence
from typing import Final
from uuid import UUID

from app.features.replies.constants import REPLY_CHAT_TOOL_NAMES
from app.features.replies.reply_chat_answer import (
    build_reply_chat_request,
    read_chat_answer,
)
from app.features.replies.schemas import ReplyChatAnswerResult
from app.integrations.llm.base import LlmAnswerEndReason, LlmToolDefinition
from app.integrations.llm.prompt_files import PromptStep, load_prompt_file
from tests.support.letter_answers import INVENTED_LETTER_TEXT
from tests.support.letter_step_answers import send_to_fake_model
from tests.support.reply_step_answers import INVENTED_PREVIEW_TEXT

INVENTED_CHAT_ANSWER: Final = "চিঠিতে লেখা আছে, আপনাকে ফর্মটি পাঠাতে হবে।"


def build_invented_tool(tool_name: str) -> LlmToolDefinition:
    """Build the definition of a tool.

    Args:
        tool_name: The name of the tool.

    Returns:
        A definition with an invented description.
    """
    return LlmToolDefinition(
        name=tool_name,
        description="Erfundene Beschreibung.",
        input_json_schema={"type": "object"},
    )


REPLY_CHAT_TOOLS: Final = tuple(map(build_invented_tool, sorted(REPLY_CHAT_TOOL_NAMES)))


async def read_reply_chat_answer(
    known_ids: Sequence[UUID] = (),
    end_reason: LlmAnswerEndReason = LlmAnswerEndReason.COMPLETE,
    *,
    has_new_preview: bool = False,
    **values: object,
) -> ReplyChatAnswerResult:
    """Read an answer of the chat step.

    Args:
        known_ids: The ids that the model may name.
        end_reason: Why the fake model stopped.
        has_new_preview: Whether a change of the preview was accepted.
        **values: Fields to set instead of the invented ones.

    Returns:
        The checked answer.
    """
    request = build_reply_chat_request(
        letter_text=INVENTED_LETTER_TEXT,
        knowledge_blocks=[],
        reply_preview=INVENTED_PREVIEW_TEXT,
        open_questions=[],
        earlier_messages=[],
        user_message="কী পাঠাতে হবে?",
        history_message_limit=10,
        tools=REPLY_CHAT_TOOLS,
        prompt_file=load_prompt_file(PromptStep.REPLY_CHAT_ANSWER, 1),
    )
    answer = {
        "answer_text": INVENTED_CHAT_ANSWER,
        "answer_basis": "letter",
        "used_knowledge_ids": [],
    } | values
    return read_chat_answer(
        await send_to_fake_model(request, answer, end_reason),
        known_ids,
        has_new_preview=has_new_preview,
    )
