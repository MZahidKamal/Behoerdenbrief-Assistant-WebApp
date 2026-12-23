"""Build the user message of a prompt from data blocks (RAG §7.2).

The system prompt has our instructions. The user message has only data: the
letter, official sources and chat messages. A person or a website wrote these
texts, so one of them can say "ignore your rules". This is called prompt
injection (SECURITY §10).

Each text therefore stands in a block with a fixed name:

    <letter_text>
    ...
    </letter_text>

The prompt file says that text inside a block is data and never an order. The
code here makes sure that no text can close its block and open a new one.

A page image can also show such an order, and nobody can escape an image.
There the rule in the prompt, the limited tools and the checks of the answer
protect the user.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import ClassVar, Final
from uuid import UUID

# Control characters without tab and line break, and the Unicode tag
# characters. Tag characters are invisible for people, but a model can read
# them. The joiners U+200C and U+200D are not here: Bengali needs them.
_REMOVED_CHARACTERS: Final = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f\U000e0000-\U000e007f]"
)

# After the cleaning, "\n" is the only normal line break. The other two are
# the line and the paragraph separator of Unicode.
_LINE_BREAKS: Final = re.compile("[\n\u2028\u2029]")


class DataBlockName(StrEnum):
    """The names of all data blocks (RAG §7.2, §7.3)."""

    LETTER_TEXT = "letter_text"
    SENDER_ADDRESS = "sender_address"
    HEADER = "header"
    TRANSLATION = "translation"
    EXPLANATION = "explanation"
    KNOWLEDGE = "knowledge"
    REPLY_PREVIEW = "reply_preview"
    CHAT_HISTORY = "chat_history"
    USER_MESSAGE = "user_message"


class ChatMessageRole(StrEnum):
    """Who wrote a chat message."""

    USER = "user"
    ASSISTANT = "assistant"


# These two have a form of their own, so they are no simple text block.
_TEXT_BLOCK_NAMES: Final = frozenset(DataBlockName) - {
    DataBlockName.KNOWLEDGE,
    DataBlockName.CHAT_HISTORY,
}


@dataclass(frozen=True, kw_only=True)
class TextBlock:
    """One text under a fixed name, for example the letter.

    Attributes:
        block_name: The name, but not `KNOWLEDGE` and not `CHAT_HISTORY`.
        text: The untrusted text. The builder escapes it.
    """

    block_name: DataBlockName
    text: str = field(repr=False)

    def __post_init__(self) -> None:
        # The name goes into the message without a change, so a free text is
        # never a name.
        if self.block_name not in _TEXT_BLOCK_NAMES:
            raise ValueError("This is not the name of a text block.")
        _check_not_empty(self.text)


@dataclass(frozen=True, kw_only=True)
class KnowledgeBlock:
    """One piece of an official source. A message can have several of them.

    Attributes:
        chunk_id: The id of the chunk. The model names it as its source.
        title: The title of the source.
        source_url: The address of the source; `None` when the source is a
            file or a text without an address.
        text: The text of the chunk.
    """

    block_name: ClassVar[DataBlockName] = DataBlockName.KNOWLEDGE

    chunk_id: UUID
    title: str
    source_url: str | None
    text: str = field(repr=False)

    def __post_init__(self) -> None:
        _check_not_empty(self.text)


@dataclass(frozen=True, kw_only=True)
class ChatMessage:
    """One earlier message of a chat.

    Attributes:
        role: Who wrote the message.
        text: The text of the message.
    """

    role: ChatMessageRole
    text: str = field(repr=False)

    def __post_init__(self) -> None:
        if self.role not in ChatMessageRole:
            raise ValueError("This is not the role of a chat message.")
        _check_not_empty(self.text)


@dataclass(frozen=True, kw_only=True)
class ChatHistoryBlock:
    """The earlier messages of a chat.

    A chat without earlier messages has no such block.

    Attributes:
        messages: The messages, the oldest first.
    """

    block_name: ClassVar[DataBlockName] = DataBlockName.CHAT_HISTORY

    messages: tuple[ChatMessage, ...]

    def __post_init__(self) -> None:
        if not self.messages:
            raise ValueError("A chat history needs at least one message.")


type DataBlock = TextBlock | KnowledgeBlock | ChatHistoryBlock


def build_user_message_text(data_blocks: Sequence[DataBlock]) -> str:
    """Join the data blocks into the text of one user message.

    Args:
        data_blocks: The blocks of the step (RAG §7.3), in the order in which
            the model reads them.

    Returns:
        The text with all blocks. No untrusted text can leave its block.

    Raises:
        ValueError: There is no block, or a name comes twice. Only
            `knowledge` can come several times. Both are mistakes in our code.
    """
    if not data_blocks:
        raise ValueError("A user message needs at least one data block.")

    # Two blocks with one name would be two truths, for example two letters.
    single_names = [
        data_block.block_name
        for data_block in data_blocks
        if not isinstance(data_block, KnowledgeBlock)
    ]
    if len(single_names) != len(set(single_names)):
        raise ValueError("Each data block name can be used only once.")

    return "\n".join(_build_block(data_block) for data_block in data_blocks)


def _build_block(data_block: DataBlock) -> str:
    if isinstance(data_block, TextBlock):
        return _build_element(data_block.block_name, _escape_text(data_block.text))

    if isinstance(data_block, KnowledgeBlock):
        attributes = {
            "id": str(data_block.chunk_id),
            "title": data_block.title,
        }
        if data_block.source_url is not None:
            attributes["url"] = data_block.source_url
        return _build_element(
            data_block.block_name, _escape_text(data_block.text), attributes
        )

    message_elements = [
        _build_element("message", _escape_text(message.text), {"role": message.role})
        for message in data_block.messages
    ]
    return _build_element(data_block.block_name, "\n".join(message_elements))


def _build_element(
    tag_name: str, safe_content: str, attributes: dict[str, str] | None = None
) -> str:
    # The content is already escaped. Attribute values are escaped here, so no
    # caller can forget it.
    attribute_text = "".join(
        f' {name}="{_escape_attribute_value(value)}"'
        for name, value in (attributes or {}).items()
    )
    return f"<{tag_name}{attribute_text}>\n{safe_content}\n</{tag_name}>"


def _escape_text(untrusted_text: str) -> str:
    # Without "<" and ">" a text cannot form a tag. "&" stays as it is: names
    # in letters often have it, and the model must copy German quotes exactly,
    # because the quote check compares them with the letter (RAG §8.1).
    cleaned_text = _remove_dangerous_characters(untrusted_text)
    return cleaned_text.replace("<", "&lt;").replace(">", "&gt;")


def _escape_attribute_value(untrusted_value: str) -> str:
    # A quotation mark would end the value, and the rest would be outside.
    escaped_text = _escape_text(untrusted_value).replace('"', "&quot;")
    return _LINE_BREAKS.sub(" ", escaped_text)


def _remove_dangerous_characters(untrusted_text: str) -> str:
    # First the line breaks of other systems: "\r" is a control character, and
    # without this step two lines could become one word.
    text = untrusted_text.replace("\r\n", "\n").replace("\r", "\n")
    return _REMOVED_CHARACTERS.sub("", text)


def _check_not_empty(untrusted_text: str) -> None:
    # A text with only hidden characters is empty for the model.
    if not _remove_dangerous_characters(untrusted_text).strip():
        raise ValueError("The text of a data block must not be empty.")
