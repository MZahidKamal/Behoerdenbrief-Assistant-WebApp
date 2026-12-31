"""The letter chat step: the first request to the model (RAG §7.3, §7.5).

The letter chat explains one letter and never changes the reply. So the model
gets neither the preview nor its open questions, and no tool that changes them.
The check of its answer is `read_chat_answer`, the same as in the reply chat.

The function is pure: no database and no call of a model. No error holds a text
of the chat (SECURITY §15).
"""

from collections.abc import Sequence

from app.features.replies.chat_request import build_chat_message
from app.features.replies.constants import (
    EXPLANATION_CHAT_TOOL_NAMES,
    REPLY_CHAT_MAX_OUTPUT_TOKENS,
    REPLY_CHAT_TEMPERATURE,
)
from app.features.replies.schemas import ReplyChatAnswer
from app.integrations.llm.answers import build_answer_json_schema
from app.integrations.llm.base import (
    LlmRequest,
    LlmThinkingEffort,
    LlmToolDefinition,
)
from app.integrations.llm.prompt_building import (
    ChatMessage,
    DataBlockName,
    KnowledgeBlock,
    TextBlock,
)
from app.integrations.llm.prompt_files import PromptFile


def build_explanation_chat_request(
    *,
    letter_text: str,
    explanation_block: TextBlock,
    knowledge_blocks: Sequence[KnowledgeBlock],
    earlier_messages: Sequence[ChatMessage],
    user_message: str,
    history_message_limit: int,
    tools: Sequence[LlmToolDefinition],
    prompt_file: PromptFile,
) -> LlmRequest:
    """Build the first request for one answer of the letter chat.

    Args:
        letter_text: The stored text of all pages.
        explanation_block: The stored explanation, from `build_explanation_block`.
        knowledge_blocks: The chunks of the explanation; empty when there are
            none.
        earlier_messages: The messages of this chat before the new one, the
            oldest first. The new message is never one of them.
        user_message: The new message.
        history_message_limit: How many of the earlier messages the model reads,
            from the setting `REPLY_CHAT_HISTORY_MESSAGES`.
        tools: The definitions of the two tools of the step `explanation_chat`.
        prompt_file: The loaded prompt of the same step.

    Returns:
        The request. The model may ask for a tool.

    Raises:
        ValueError: The tools are not exactly the two of this step, the limit
            is below 1, or a text is empty. All are mistakes in our code.
    """
    if {tool.name for tool in tools} != EXPLANATION_CHAT_TOOL_NAMES:
        raise ValueError("The letter chat needs exactly its two tools.")
    message = build_chat_message(
        [
            TextBlock(block_name=DataBlockName.LETTER_TEXT, text=letter_text),
            explanation_block,
            *knowledge_blocks,
        ],
        earlier_messages=earlier_messages,
        user_message=user_message,
        history_message_limit=history_message_limit,
    )
    return LlmRequest(
        system_prompt=prompt_file.text,
        messages=(message,),
        answer_json_schema=build_answer_json_schema(ReplyChatAnswer),
        temperature=REPLY_CHAT_TEMPERATURE,
        max_output_tokens=REPLY_CHAT_MAX_OUTPUT_TOKENS,
        thinking_effort=LlmThinkingEffort.LOW,
        tools=tuple(tools),
        tool_calls_allowed=True,
    )
