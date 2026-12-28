"""The preview of a reply while the model works on it (RAG §7.8).

The model sends only changes, and it can call the tool several times for one
answer. Each call must work on the result of the one before. So the caller creates
a new holder for each answer, with the preview that the model got, and the tool
replaces its content after every accepted call. Nothing is saved here.

It stands in `core`, because `integrations/llm` gives it to the tools and must not
import a feature (ARCHITECTURE §4.2).
"""

from dataclasses import dataclass
from uuid import UUID


# `repr=False`: the data are texts of the user (SECURITY §15).
@dataclass(kw_only=True, repr=False)
class ReplyPreviewHolder:
    """The current preview of one letter in one answer of the chat.

    Attributes:
        letter_id: The letter of the preview. The tool compares it with its scope.
        preview_text: The text with all changes that were accepted so far.
        open_questions: The questions with the same changes.
        source_texts: What the model got beside them before its first tool call: the
            letter, the messages and the official sources. A new date or number must
            stand in one of these texts. The output of a tool is never one of them.
    """

    letter_id: UUID
    preview_text: str
    open_questions: tuple[str, ...]
    source_texts: tuple[str, ...]
