"""The AI tool of the `replies` feature (RAG §7.8).

`app/tool_registry.py` finds the definition by itself. The tool saves nothing: it
works on the preview in the holder of the caller, and the chat saves the last new
version together with its answer (T-256). So a chat that fails never leaves a
changed preview without an answer.
"""

from typing import Annotated, Final, Literal

from app.features.replies.preview_change_forms import (
    RefusedPreviewChange,
    UpdateReplyPreviewToolInput,
)
from app.features.replies.preview_changes import ChangedPreview, apply_preview_changes
from app.integrations.llm.tools import (
    HIDDEN_FROM_MODEL,
    ToolDefinition,
    ToolErrorCode,
    ToolExposure,
    ToolOutput,
    ToolResources,
    ToolScope,
)


class UpdateReplyPreviewToolOutput(ToolOutput):
    """The model only hears that it worked. The chat saves the two texts.

    They hold the result of every accepted call of this answer, not only of the last
    one.
    """

    updated: Literal[True] = True
    preview_text: Annotated[str, HIDDEN_FROM_MODEL]
    open_questions: Annotated[tuple[str, ...], HIDDEN_FROM_MODEL]


class ReplyPreviewChangesRefusedToolOutput(ToolOutput):
    """No change of the call was applied, because at least one is wrong.

    A class of its own: the chat saves only an `UpdateReplyPreviewToolOutput`, so
    it can never save this result.
    """

    updated: Literal[False] = False
    refused_changes: tuple[RefusedPreviewChange, ...]


async def update_reply_preview(
    tool_input: UpdateReplyPreviewToolInput,
    scope: ToolScope,
    resources: ToolResources,
) -> (
    UpdateReplyPreviewToolOutput
    | ReplyPreviewChangesRefusedToolOutput
    | Literal[ToolErrorCode.NOT_FOUND]
):
    """Apply changes to the preview of the letter in the scope. Nothing is saved.

    Args:
        tool_input: The checked changes.
        scope: The user and the letter.
        resources: The holder with the current preview.

    Returns:
        The new text and questions for the chat, the changes that are wrong, or
        `NOT_FOUND` when the letter has no ready preview.
    """
    _, letter_id = scope.require_user_and_letter_ids()
    holder = resources.find_reply_preview_holder(letter_id)
    if holder is None:
        return ToolErrorCode.NOT_FOUND
    result = apply_preview_changes(
        holder.preview_text,
        holder.open_questions,
        tool_input,
        source_texts=holder.source_texts,
    )
    if not isinstance(result, ChangedPreview):
        return ReplyPreviewChangesRefusedToolOutput(refused_changes=result)

    # The next call of the same answer works on this version.
    holder.preview_text = result.preview_text
    holder.open_questions = result.open_questions
    return UpdateReplyPreviewToolOutput(
        preview_text=result.preview_text, open_questions=result.open_questions
    )


UPDATE_REPLY_PREVIEW_TOOL: Final = ToolDefinition(
    name="update_reply_preview",
    description=(
        "Change the preview of the reply. Use it when the user wants to change what "
        "the reply says, or answers an open question. Send only the changes, never "
        "the whole preview: everything that you do not name stays as it is. Copy each "
        "old text exactly and completely. A new text can only have a date, an amount "
        "or another number that stands in the blocks of the request, never one that "
        "only a tool has given. Without this tool, nothing changes. With 'updated' "
        "true, all changes of the call count, and the next call works on the new "
        "version. With 'updated' false, no change of the call counts: "
        "'refused_changes' names the list, the position in it and the reason of each "
        "wrong one."
    ),
    input_class=UpdateReplyPreviewToolInput,
    exposure=ToolExposure.USER_SCOPED,
    needs_authority=False,
    # Its result depends on the calls before, so an old result can be wrong.
    runs_again_when_repeated=True,
    handler=update_reply_preview,
)
