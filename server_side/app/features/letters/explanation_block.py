"""Write the stored explanation of a letter as a data block for a later prompt.

The reply preview and the letter chat both read the explanation (RAG §7.3). One
function writes the block for both, so they always see the same facts.
"""

from collections.abc import Sequence
from datetime import date

from app.features.letters.answer_checks import collapse_spaces, has_visible_text
from app.features.letters.schemas import LetterRequiredAction
from app.integrations.llm.prompt_building import DataBlockName, TextBlock


def build_explanation_block(
    *,
    summary: str,
    required_actions: Sequence[LetterRequiredAction],
    effective_deadline: date | None,
    reply_needed_reason: str | None,
    uncertainty_note: str | None,
) -> TextBlock:
    """Write a stored explanation as one block.

    A date has the form DD.MM.YYYY, because the model must write it like this
    too. A value that is not there has no line.

    Args:
        summary: What the letter says.
        required_actions: What the user must do.
        effective_deadline: The date of the user, else the one of the AI.
        reply_needed_reason: Why a reply is needed or not.
        uncertainty_note: What is not clear.

    Returns:
        The block `explanation`.
    """
    lines = [f"summary: {summary.strip()}"]
    if required_actions:
        lines.append("required_actions:")
        lines.extend(_write_action(action) for action in required_actions)
    if effective_deadline is not None:
        lines.append(f"deadline: {_write_date(effective_deadline)}")
    # Each of these texts stands on one line, so its label is always clear.
    lines.extend(
        f"{label}: {collapse_spaces(text)}"
        for label, text in (
            ("reply_needed_reason", reply_needed_reason),
            ("uncertainty_note", uncertainty_note),
        )
        if has_visible_text(text or "")
    )
    return TextBlock(block_name=DataBlockName.EXPLANATION, text="\n".join(lines))


def _write_action(action: LetterRequiredAction) -> str:
    line = f"- {collapse_spaces(action.action)}"
    if action.needed_documents:
        documents = "; ".join(map(collapse_spaces, action.needed_documents))
        line += f" | needed_documents: {documents}"
    if action.due_date is not None:
        line += f" | due_date: {_write_date(action.due_date)}"
    return line


def _write_date(value: date) -> str:
    return f"{value:%d.%m.%Y}"
