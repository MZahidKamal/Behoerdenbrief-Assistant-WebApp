"""The part of the first request that is the same in both chats (RAG §7.5).

Each chat decides itself which blocks about the letter the model gets. After
them come the earlier messages and the new message, in this order. The function
is pure: no database and no call of a model.
"""

from collections.abc import Sequence

from app.integrations.llm.base import LlmTextPart, LlmUserMessage
from app.integrations.llm.prompt_building import (
    ChatHistoryBlock,
    ChatMessage,
    DataBlock,
    DataBlockName,
    TextBlock,
    build_user_message_text,
)


def build_chat_message(
    letter_blocks: Sequence[DataBlock],
    *,
    earlier_messages: Sequence[ChatMessage],
    user_message: str,
    history_message_limit: int,
) -> LlmUserMessage:
    """Build the first message to the model for one chat answer.

    Args:
        letter_blocks: What this chat tells the model about the letter.
        earlier_messages: The messages of this chat before the new one, the
            oldest first. The new message is never one of them.
        user_message: The new message.
        history_message_limit: How many of the earlier messages the model reads,
            from the setting `REPLY_CHAT_HISTORY_MESSAGES`.

    Returns:
        One message with all blocks.

    Raises:
        ValueError: The limit is below 1, or the new message is empty. Both are
            mistakes in our code.
    """
    # A limit of 0 would send the whole chat, because `[-0:]` is everything.
    if history_message_limit < 1:
        raise ValueError("The history needs a limit of at least one message.")

    data_blocks = list(letter_blocks)
    if earlier_messages:
        data_blocks.append(
            ChatHistoryBlock(messages=tuple(earlier_messages[-history_message_limit:]))
        )
    data_blocks.append(
        TextBlock(block_name=DataBlockName.USER_MESSAGE, text=user_message)
    )
    message_text = build_user_message_text(data_blocks)
    return LlmUserMessage(parts=(LlmTextPart(text=message_text),))
