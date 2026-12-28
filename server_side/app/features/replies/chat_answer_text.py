"""The parts of a chat answer that our own code writes (RAG §7.1).

A prompt is no proof. The model has told a reader how papers are "usually" sent, and
it has described a change that it had not made. So two parts never come from it:

1. When neither the letter nor an official source has the answer, a fixed text says so.
2. What has changed in the preview is read from the preview itself, never from the
   calls or the words of the model.

All functions are pure. No log line and no error holds a text (SECURITY §15).
"""

import re
import unicodedata
from collections.abc import Collection, Iterable
from typing import Final

from app.features.replies.preview_change_forms import PreviewChangeReason
from app.features.replies.preview_changes import (
    ChangedPreview,
    PreviewDifference,
    compare_previews,
)
from app.features.replies.preview_sections import ATTACHMENTS_HEADING
from app.features.replies.schemas import ReplyChatAnswerResult
from app.features.replies.tools import (
    UPDATE_REPLY_PREVIEW_TOOL,
    ReplyPreviewChangesRefusedToolOutput,
    UpdateReplyPreviewToolOutput,
)
from app.integrations.llm.tools import ToolOutput

NOT_FOUND_TEXT: Final = (
    "এই প্রশ্নের উত্তর আপনার চিঠিতে বা আমাদের সরকারি তথ্যে পাওয়া যায়নি। "
    "নিশ্চিত হতে সরাসরি কর্তৃপক্ষের কাছে জিজ্ঞেস করুন।"
)
CHANGES_HEADING: Final = "আপনার উত্তরে যা বদলেছে:"
NEW_TEXTS_HEADING: Final = "নতুন লেখা:"
REMOVED_TEXTS_HEADING: Final = "বাদ দেওয়া লেখা:"
NEW_QUESTIONS_HEADING: Final = "নতুন প্রশ্ন:"
NOTHING_CHANGED_TEXT: Final = "আপনার উত্তরে কিছু বদলানো হয়নি।"

# 112, and the TelefonSeelsorge in every usual spelling: "0800 1110111",
# "0800/111 0 111", "+49 800 1110111". A longer number or an amount is neither.
_BETWEEN_DIGITS: Final = r"[ \u00a0()/.‐‑–-]{0,3}"
_EMERGENCY_NUMBER: Final = re.compile(
    r"(?<![0-9])(?<![0-9][.,])"
    rf"(?:112|0?800{_BETWEEN_DIGITS}{_BETWEEN_DIGITS.join('1110111')})"
    r"(?![.,]?[0-9])"
)


def names_emergency_number(text: str) -> bool:
    """Find out whether a text holds a number for help in danger to life.

    Args:
        text: The text of the model.

    Returns:
        Whether 112 or 0800 1110111 stands there as a complete number, with the
        digits of any script.
    """
    plain_text = "".join(
        str(unicodedata.decimal(sign)) if sign.isdecimal() else sign
        for sign in text
        # An invisible sign inside the number would hide it.
        if unicodedata.category(sign) != "Cf"
    )
    return _EMERGENCY_NUMBER.search(plain_text) is not None


def build_complete_answer_text(
    answer: ReplyChatAnswerResult,
    *,
    old_preview: ChangedPreview,
    tool_outputs: Iterable[ToolOutput],
    failed_tool_names: Collection[str],
) -> str:
    """Build the text that the user sees and that the chat keeps.

    Args:
        answer: The checked answer.
        old_preview: The preview and the questions that the model got.
        tool_outputs: What the tools of this answer gave, in their order.
        failed_tool_names: The tools that were called without a result.

    Returns:
        The text of the answer, an empty line, and what has changed. Each part only
        when there is one. It is never empty: an answer without a text has a new
        preview.
    """
    new_preview = old_preview
    # A broken input was no empty call, so the model has wanted something.
    is_change_wanted = UPDATE_REPLY_PREVIEW_TOOL.name in failed_tool_names
    for output in tool_outputs:
        if isinstance(output, UpdateReplyPreviewToolOutput):
            # The last one has the changes of every accepted call before it.
            new_preview = ChangedPreview(
                preview_text=output.preview_text, open_questions=output.open_questions
            )
            is_change_wanted = True
        elif isinstance(output, ReplyPreviewChangesRefusedToolOutput):
            is_change_wanted |= any(
                refused_change.reason != PreviewChangeReason.NOTHING_CHANGED
                for refused_change in output.refused_changes
            )

    change_text = _build_change_text(compare_previews(old_preview, new_preview))
    if not change_text and is_change_wanted:
        change_text = NOTHING_CHANGED_TEXT
    return "\n\n".join(text for text in (answer.answer_text, change_text) if text)


def _build_change_text(difference: PreviewDifference) -> str:
    parts = (
        (
            NEW_TEXTS_HEADING,
            difference.new_sentences,
            difference.new_attachments,
        ),
        (
            REMOVED_TEXTS_HEADING,
            difference.removed_sentences,
            difference.removed_attachments,
        ),
        (NEW_QUESTIONS_HEADING, difference.new_questions, ()),
    )
    lines: list[str] = []
    for heading, texts, attachments in parts:
        if texts or attachments:
            lines.append(heading)
            lines += [f"- {text}" for text in texts]
            lines += [f"- {ATTACHMENTS_HEADING} {text}" for text in attachments]
    return "\n".join([CHANGES_HEADING, *lines]) if lines else ""
