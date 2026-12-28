"""What the model sends to change the reply preview, and why a change is refused.

The model never sends the whole preview. Each change names the exact old text, so
everything that it does not name stays word for word (RAG §7.8, MEMORY D-348).

The docstring of an input class and the descriptions go to the model.
"""

from enum import StrEnum
from typing import Annotated

from pydantic import AfterValidator, Field

from app.features.replies.constants import MAX_OPEN_QUESTIONS
from app.integrations.llm.answers import clean_model_text
from app.integrations.llm.prompt_building import restore_angle_brackets
from app.integrations.llm.tools import ToolInput, ToolOutput


class PreviewChangeReason(StrEnum):
    """Why a change was refused. The model gets the value; the prompt explains it."""

    # One change of a list:
    OLD_TEXT_NOT_FOUND = "old_text_not_found"
    STANDS_MORE_THAN_ONCE = "stands_more_than_once"
    ALREADY_THERE = "already_there"
    NAMED_TWICE = "named_twice"
    EMPTY_TEXT = "empty_text"
    NOT_ONE_LINE = "not_one_line"
    HAS_SECTION_NAME = "has_section_name"
    QUESTION_TOO_LONG = "question_too_long"
    VALUE_NOT_NAMED = "value_not_named"
    VALUES_MISSING = "values_missing"
    # The whole call:
    NOTHING_CHANGED = "nothing_changed"
    SECTION_WOULD_BE_EMPTY = "section_would_be_empty"
    TOO_MANY_QUESTIONS = "too_many_questions"
    PREVIEW_TOO_LONG = "preview_too_long"
    PREVIEW_NOT_BENGALI = "preview_not_bengali"
    PREVIEW_EMPTY = "preview_empty"


class PreviewChangeList(StrEnum):
    """The lists of the input. The value is the name of the field."""

    REPLACED_SENTENCES = "replaced_sentences"
    REMOVED_SENTENCES = "removed_sentences"
    ADDED_SENTENCES = "added_sentences"
    REMOVED_ATTACHMENTS = "removed_attachments"
    ADDED_ATTACHMENTS = "added_attachments"
    ANSWERED_QUESTIONS = "answered_questions"
    NEW_QUESTIONS = "new_questions"


def _clean(text: str) -> str:
    # The model reads `<` as `&lt;`, so it also writes it like this (MEMORY D-075).
    return restore_angle_brackets(clean_model_text(text)).strip()


# No `type` statement: it would become a reference in the JSON schema.
_ModelText = Annotated[str, AfterValidator(_clean)]


class ReplacedSentence(ToolInput):
    """One old sentence and the new one."""

    old_sentence: _ModelText = Field(
        description="The complete old sentence, copied exactly from the preview."
    )
    new_sentence: _ModelText = Field(
        description="The complete new sentence in Bengali, on one line."
    )


class UpdateReplyPreviewToolInput(ToolInput):
    """Only the changes of the preview. Everything that is not named stays as it is."""

    # Every list has a default: a missing one changes nothing. The schema for the
    # provider still asks for each of them.
    replaced_sentences: tuple[ReplacedSentence, ...] = Field(
        default=(),
        description=(
            "Each sentence that gets another text. Empty when there is none, like "
            "every other list."
        ),
    )
    removed_sentences: tuple[_ModelText, ...] = Field(
        default=(),
        description=(
            "Each complete sentence that goes away, copied exactly from the preview."
        ),
    )
    added_sentences: tuple[_ModelText, ...] = Field(
        default=(),
        description=(
            "Each new sentence in Bengali, on one line. They go to the end of the "
            "section বিষয়বস্তু."
        ),
    )
    removed_attachments: tuple[_ModelText, ...] = Field(
        default=(),
        description=(
            "Each line of the section সংযুক্তি that goes away, copied exactly and "
            "completely, without the list sign."
        ),
    )
    added_attachments: tuple[_ModelText, ...] = Field(
        default=(),
        description=(
            "Each document that the user sends with this reply and that is not in the "
            "section সংযুক্তি yet. One document for each entry."
        ),
    )
    answered_questions: tuple[_ModelText, ...] = Field(
        default=(),
        description=(
            "Each open question that the user has answered or that is not needed any "
            "more, copied exactly."
        ),
    )
    new_questions: tuple[_ModelText, ...] = Field(
        default=(),
        description=(
            "Each new open question in Bengali. All open questions together are at "
            f"most {MAX_OPEN_QUESTIONS}."
        ),
    )
    removed_values: tuple[_ModelText, ...] = Field(
        default=(),
        description=(
            "Only the dates, amounts and other numbers of a replaced sentence that the "
            "user wants to have removed or replaced, for example the old amount when "
            "the user corrects it."
        ),
    )


class RefusedPreviewChange(ToolOutput):
    """One wrong change, without its text: the model knows what it has sent.

    Attributes:
        change_list: The list of the change; `None` for the whole call.
        position: The place in this list, counted from 1; `None` for the whole call.
        reason: Why it is wrong.
        missing_values: The dates and numbers that a replaced sentence has lost.
        unnamed_values: The dates and numbers of a new text that stand in no source.
    """

    change_list: PreviewChangeList | None
    position: int | None
    reason: PreviewChangeReason
    missing_values: tuple[str, ...] = ()
    unnamed_values: tuple[str, ...] = ()
