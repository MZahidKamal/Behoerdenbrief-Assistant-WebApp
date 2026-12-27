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
from app.features.replies.reply_preview import (
    find_preview_text_problem,
    tidy_open_questions,
)
from app.features.replies.reply_state_service import is_preview_ready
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


async def update_reply_preview(
    tool_input: UpdateReplyPreviewToolInput,
    scope: ToolScope,
    resources: ToolResources,
) -> UpdateReplyPreviewToolOutput | Literal[ToolErrorCode.NOT_FOUND]:
    """Accept a new preview for the letter in the scope. Nothing is saved.

    Args:
        tool_input: The checked text and questions.
        scope: The user and the letter.
        resources: The session.

    Returns:
        The text and the questions for the chat, or `NOT_FOUND` when the letter
        has no ready preview.
    """
    user_id, letter_id = scope.require_user_and_letter_ids()
    if not await is_preview_ready(
        resources.database_session, user_id=user_id, letter_id=letter_id
    ):
        return ToolErrorCode.NOT_FOUND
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
        "true, the new version counts. After 'invalid_tool_input', the text was "
        "empty, too long or not in Bengali, and the old version still counts."
    ),
    input_class=UpdateReplyPreviewToolInput,
    exposure=ToolExposure.USER_SCOPED,
    needs_authority=False,
    handler=update_reply_preview,
)
