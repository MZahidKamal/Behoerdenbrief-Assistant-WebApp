"""The AI tool of the `replies` feature (RAG §7.8).

`app/tool_registry.py` finds the definition by itself. The tool saves nothing:
the chat saves the last new preview together with its answer (T-256). So a chat
that fails never leaves a changed preview without an answer.
"""

from typing import Annotated, Final, Literal

from pydantic import Field, field_validator

from app.features.replies.constants import (
    MAX_OPEN_QUESTIONS,
    MAX_REPLY_PREVIEW_CHARACTERS,
)
from app.features.replies.letter_facts import find_lost_values
from app.features.replies.reply_preview import (
    find_preview_text_problem,
    tidy_open_questions,
)
from app.features.replies.reply_state_service import read_ready_preview_text
from app.integrations.llm.answers import clean_model_text
from app.integrations.llm.prompt_building import restore_angle_brackets
from app.integrations.llm.tools import (
    HIDDEN_FROM_MODEL,
    ToolDefinition,
    ToolErrorCode,
    ToolExposure,
    ToolInput,
    ToolOutput,
    ToolResources,
    ToolScope,
)


class UpdateReplyPreviewToolInput(ToolInput):
    """The whole new preview. The same rules as for the first preview count."""

    # The limit is not in the JSON schema: it counts after the cleaning.
    preview_text: str = Field(
        description=(
            "The complete new preview in Bengali, not only the changed part. At most "
            f"{MAX_REPLY_PREVIEW_CHARACTERS} characters."
        )
    )
    open_questions: tuple[str, ...] = Field(
        description=(
            "The complete list of questions in Bengali that are still open, at most "
            f"{MAX_OPEN_QUESTIONS}. An empty list when nothing is open."
        )
    )
    # With a default: when the model leaves it out, the check names the values.
    removed_values: tuple[str, ...] = Field(
        default=(),
        description=(
            "Only the dates, amounts and other numbers of the current preview that "
            "the user wants to have removed or replaced, for example the old amount "
            "when the user corrects it. An empty list when there is none."
        ),
    )

    @field_validator("preview_text")
    @classmethod
    def check_preview_text(cls, preview_text: str) -> str:
        """Clean the text and check it like the text of the first preview.

        Args:
            preview_text: The text as the model wrote it.

        Returns:
            The text in the form that can be stored.

        Raises:
            ValueError: The text breaks a rule. `run_tool` turns this into
                `invalid_tool_input`.
        """
        clean_text = _clean(preview_text)
        problem = find_preview_text_problem(clean_text)
        if problem is not None:
            raise ValueError(problem.value)
        return clean_text.strip()

    @field_validator("open_questions")
    @classmethod
    def tidy_questions(cls, open_questions: tuple[str, ...]) -> tuple[str, ...]:
        """Clean the questions and bring them into their stored form.

        Args:
            open_questions: The questions as the model wrote them.

        Returns:
            The questions that stay.
        """
        return tidy_open_questions([_clean(question) for question in open_questions])


class UpdateReplyPreviewToolOutput(ToolOutput):
    """The model only hears that it worked. The chat saves the two texts."""

    updated: Literal[True] = True
    preview_text: Annotated[str, HIDDEN_FROM_MODEL]
    open_questions: Annotated[tuple[str, ...], HIDDEN_FROM_MODEL]


class ReplyPreviewValuesMissingToolOutput(ToolOutput):
    """The new preview was not accepted, because values of the old one are lost.

    A class of its own: the chat saves only an `UpdateReplyPreviewToolOutput`, so
    it can never save this result.
    """

    updated: Literal[False] = False
    missing_values: tuple[str, ...]


async def update_reply_preview(
    tool_input: UpdateReplyPreviewToolInput,
    scope: ToolScope,
    resources: ToolResources,
) -> (
    UpdateReplyPreviewToolOutput
    | ReplyPreviewValuesMissingToolOutput
    | Literal[ToolErrorCode.NOT_FOUND]
):
    """Accept a new preview for the letter in the scope. Nothing is saved.

    Args:
        tool_input: The checked text and questions.
        scope: The user and the letter.
        resources: The session and the encryption keys.

    Returns:
        The text and the questions for the chat, the values that are missing, or
        `NOT_FOUND` when the letter has no ready preview.
    """
    user_id, letter_id = scope.require_user_and_letter_ids()
    old_preview = await read_ready_preview_text(
        resources.database_session,
        user_id=user_id,
        letter_id=letter_id,
        encryption_keys=resources.require_encryption_keys(),
    )
    if old_preview is None:
        return ToolErrorCode.NOT_FOUND
    return check_new_preview(old_preview, tool_input)


def check_new_preview(
    old_preview: str, tool_input: UpdateReplyPreviewToolInput
) -> UpdateReplyPreviewToolOutput | ReplyPreviewValuesMissingToolOutput:
    """Accept a new preview only when it has lost no date and no number.

    A model that writes the whole text again can drop a sentence that the user did
    not want to change. The user would hardly see it (MEMORY D-347).

    Args:
        old_preview: The stored text.
        tool_input: The checked new text and the values that the user wants to
            have removed.

    Returns:
        The new version, or the values that are missing in it.
    """
    missing_values = find_lost_values(
        old_preview, tool_input.preview_text, tool_input.removed_values
    )
    if missing_values:
        return ReplyPreviewValuesMissingToolOutput(missing_values=missing_values)
    return UpdateReplyPreviewToolOutput(
        preview_text=tool_input.preview_text, open_questions=tool_input.open_questions
    )


def _clean(text: str) -> str:
    # The model reads `<` as `&lt;`, so it also writes it like this (MEMORY D-075).
    return restore_angle_brackets(clean_model_text(text))


UPDATE_REPLY_PREVIEW_TOOL: Final = ToolDefinition(
    name="update_reply_preview",
    description=(
        "Replace the preview of the reply with a new version. Use it when the user "
        "wants to change what the reply says, or answers an open question. Always "
        "send the complete new text in Bengali and the complete list of questions "
        "that are still open. Without this tool, nothing changes. With 'updated' "
        "true, the new version counts. With 'updated' false, the old version still "
        "counts: the new text has lost the 'missing_values' of the old one. After "
        "'invalid_tool_input', the text was empty, too long or not in Bengali, and "
        "the old version still counts."
    ),
    input_class=UpdateReplyPreviewToolInput,
    exposure=ToolExposure.USER_SCOPED,
    needs_authority=False,
    handler=update_reply_preview,
)
