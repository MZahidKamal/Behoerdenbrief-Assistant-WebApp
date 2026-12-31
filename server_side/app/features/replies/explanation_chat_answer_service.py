"""The work of the model for one answer of the letter chat (ARCHITECTURE §7.2).

Only `chat_answer_service.py` uses this module. It chooses the chat, and it saves
the answer in the same way for both. This chat reads the explanation, and it has
nothing to do with the preview of the reply (PRD E-14).
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.letters.explanation_block import build_explanation_block
from app.features.letters.explanation_facts_service import find_explanation_facts
from app.features.replies.chat_loop_service import (
    ChatLoopTools,
    ChatSnapshot,
    ChatStep,
    run_chat_loop,
)
from app.features.replies.exceptions import LetterNotUsableForChatError
from app.features.replies.explanation_chat_answer import build_explanation_chat_request
from app.features.replies.schemas import ReplyChatAnswerResult
from app.integrations.llm.base import LlmRequest
from app.integrations.llm.tool_calling import ToolLoopResult


async def build_first_request(
    session: AsyncSession,
    snapshot: ChatSnapshot,
    *,
    step: ChatStep,
    tools: ChatLoopTools,
) -> LlmRequest:
    """Read the explanation and build the first request.

    Args:
        session: The session of the snapshot, so the explanation is from the same
            moment as the messages.
        snapshot: The data that both chats need.
        step: What the model may do in the letter chat.
        tools: With what the loop works.

    Returns:
        The request, with the deadline of the user before the one of the AI.

    Raises:
        LetterNotUsableForChatError: The letter has no text or no explanation.
        DecryptionFailedError: One stored text cannot be read.
    """
    facts = await find_explanation_facts(
        session,
        user_id=snapshot.letter.user_id,
        letter_id=snapshot.letter_id,
        encryption_keys=tools.encryption_keys,
    )
    letter_text = snapshot.letter.letter_text
    # Checked before every call that costs money.
    if letter_text is None or facts is None:
        raise LetterNotUsableForChatError
    return build_explanation_chat_request(
        letter_text=letter_text,
        explanation_block=build_explanation_block(
            summary=facts.summary,
            required_actions=facts.required_actions,
            effective_deadline=facts.deadline,
            reply_needed_reason=facts.reply_needed_reason,
            uncertainty_note=facts.uncertainty_note,
        ),
        knowledge_blocks=snapshot.knowledge_blocks,
        earlier_messages=snapshot.earlier_messages,
        user_message=snapshot.question_text,
        history_message_limit=tools.history_message_limit,
        tools=step.step_tools.build_llm_tool_definitions(),
        prompt_file=step.prompt_file,
    )


async def ask_model(
    first_request: LlmRequest,
    snapshot: ChatSnapshot,
    *,
    step: ChatStep,
    tools: ChatLoopTools,
) -> ToolLoopResult[ReplyChatAnswerResult]:
    """Let the model answer the question about the letter.

    Args:
        first_request: The request of `build_first_request`.
        snapshot: The data that both chats need.
        step: What the model may do in the letter chat.
        tools: With what the loop works.

    Returns:
        The checked answer and the tool calls that worked. The cost is saved.

    Raises:
        LlmStepFailedError: The model gave no usable answer.
    """
    return await run_chat_loop(
        first_request,
        snapshot=snapshot,
        step=step,
        tools=tools,
        # Without a holder, no tool of this run can reach a preview.
        reply_preview_holder=None,
    )
