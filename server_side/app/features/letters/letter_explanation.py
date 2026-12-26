"""The explanation step: the request to the model and the checks of its answer.

The answer goes through two steps, like the letter reading (RAG §8.1):

1. What makes it useless is refused, and the caller tries again: a wrong form,
   no summary, a summary that is not Bengali.
2. Every date and every source is checked. A wrong one is dropped, and the
   explanation says that it is not sure.

The checks can only lower the confidence of the model, never raise it.

Nobody checks the numbers and dates inside the Bengali texts, and nobody can see
a statement about a rule that names no source. The evaluation measures both
(T-354).

All functions are pure: no database and no call of a model. No log line and no
error holds a text of the letter or of the explanation (SECURITY §15).
"""

from collections.abc import Collection, Sequence
from datetime import date
from uuid import UUID

from app.features.letters.answer_checks import (
    check_deadline,
    cut_text,
    has_enough_bengali,
    has_visible_text,
    read_answer_date,
    read_answer_id,
    tidy_line,
)
from app.features.letters.constants import (
    EXPLANATION_MAX_OUTPUT_TOKENS,
    EXPLANATION_TEMPERATURE,
    MAX_ACTION_CHARACTERS,
    MAX_NEEDED_DOCUMENT_CHARACTERS,
    MAX_NEEDED_DOCUMENTS,
    MAX_REPLY_NEEDED_REASON_CHARACTERS,
    MAX_REQUIRED_ACTIONS,
    MAX_SUMMARY_CHARACTERS,
    MAX_UNCERTAINTY_NOTE_CHARACTERS,
    ExplanationConfidenceLevel,
)
from app.features.letters.letter_text_comparison import prepare_letter_text
from app.features.letters.printed_dates import (
    PrintedDate,
    find_printed_dates,
    is_printed_date,
)
from app.features.letters.schemas import (
    LetterExplanationAnswer,
    LetterExplanationResult,
    LetterRequiredAction,
    RequiredActionAnswer,
)
from app.integrations.llm.answers import (
    LlmAnswerInvalidError,
    LlmAnswerProblem,
    build_answer_json_schema,
    parse_llm_answer,
    restore_answer_brackets,
)
from app.integrations.llm.base import (
    LlmRequest,
    LlmResult,
    LlmTextPart,
    LlmUserMessage,
)
from app.integrations.llm.prompt_building import (
    DataBlockName,
    KnowledgeBlock,
    TextBlock,
    build_user_message_text,
)
from app.integrations.llm.prompt_files import PromptFile


def build_letter_explanation_request(
    letter_text: str,
    knowledge_blocks: Sequence[KnowledgeBlock],
    prompt_file: PromptFile,
) -> LlmRequest:
    """Build the request that explains one letter.

    Args:
        letter_text: The stored text of all pages.
        knowledge_blocks: The chunks of the search, the best one first. None
            when the search was weak: then the model explains only the letter
            (RAG §8.2).
        prompt_file: The loaded prompt of the step `explanation`.

    Returns:
        The request, for the primary and for the fallback model.

    Raises:
        ValueError: The letter has no text. Such a letter ends before this step.
    """
    message_text = build_user_message_text(
        [
            TextBlock(block_name=DataBlockName.LETTER_TEXT, text=letter_text),
            *knowledge_blocks,
        ]
    )
    return LlmRequest(
        system_prompt=prompt_file.text,
        messages=(LlmUserMessage(parts=(LlmTextPart(text=message_text),)),),
        answer_json_schema=build_answer_json_schema(LetterExplanationAnswer),
        temperature=EXPLANATION_TEMPERATURE,
        max_output_tokens=EXPLANATION_MAX_OUTPUT_TOKENS,
    )


def read_explanation_answer(
    llm_result: LlmResult,
    letter_text: str,
    letter_date: date | None,
    knowledge_ids: Sequence[UUID],
) -> LetterExplanationResult:
    """Read and check the answer of the model with the explanation.

    Args:
        llm_result: What the model gave back.
        letter_text: The stored text of the letter that was sent.
        letter_date: The date of the letter from its header, or `None`.
        knowledge_ids: The ids of the knowledge blocks that were sent, in their
            order.

    Returns:
        The explanation with only the dates and sources that are proven.

    Raises:
        LlmAnswerInvalidError: The answer has a wrong form, no summary, or a
            summary that is not Bengali.
    """
    answer = parse_llm_answer(llm_result, LetterExplanationAnswer)
    return check_explanation_answer(
        restore_answer_brackets(answer), letter_text, letter_date, knowledge_ids
    )


def check_explanation_answer(
    answer: LetterExplanationAnswer,
    letter_text: str,
    letter_date: date | None,
    knowledge_ids: Sequence[UUID],
) -> LetterExplanationResult:
    """Check an explanation against its letter and its sources.

    Args:
        answer: The answer in its right form, with `<` and `>` turned back.
        letter_text: The stored text of the letter.
        letter_date: The date of the letter, or `None`.
        knowledge_ids: The ids of the knowledge blocks that were sent.

    Returns:
        The checked explanation. It says what was dropped.

    Raises:
        LlmAnswerInvalidError: There is no summary, or it is not Bengali.
    """
    if not has_visible_text(answer.summary):
        raise LlmAnswerInvalidError(LlmAnswerProblem.MISSING_TEXT)
    summary = cut_text(
        answer.summary.strip(), MAX_SUMMARY_CHARACTERS, "explanation.summary"
    )
    if not has_enough_bengali(summary):
        raise LlmAnswerInvalidError(LlmAnswerProblem.NOT_BENGALI)

    deadline = (
        check_deadline(answer.deadline, letter_date, prepare_letter_text(letter_text))
        if answer.deadline is not None
        else None
    )
    is_deadline_dropped = answer.deadline is not None and deadline is None

    # An action without a text tells the user nothing.
    filled_actions = [
        action
        for action in answer.required_actions
        if has_visible_text(action.action or "")
    ]
    shown_actions = filled_actions[:MAX_REQUIRED_ACTIONS]
    has_too_long_list = len(filled_actions) > MAX_REQUIRED_ACTIONS or any(
        len(_find_filled_documents(action)) > MAX_NEEDED_DOCUMENTS
        for action in shown_actions
    )
    # A due date has no quote, so the whole letter is searched, but only once.
    printed_dates = set(find_printed_dates(letter_text))
    required_actions = tuple(
        _check_action(action, printed_dates, letter_date) for action in shown_actions
    )
    dropped_due_date_count = sum(
        action.due_date is None and has_visible_text(answer_action.due_date or "")
        for action, answer_action in zip(required_actions, shown_actions, strict=True)
    )

    used_knowledge_ids = _keep_known_ids(answer.used_knowledge_ids, knowledge_ids)
    # The model named its sources, and all of them are invented.
    has_only_unknown_ids = bool(answer.used_knowledge_ids) and not used_knowledge_ids

    is_doubtful = is_deadline_dropped or has_too_long_list or has_only_unknown_ids
    return LetterExplanationResult(
        summary=summary,
        required_actions=required_actions,
        deadline=deadline,
        reply_needed=answer.reply_needed,
        reply_needed_reason=tidy_line(
            answer.reply_needed_reason,
            MAX_REPLY_NEEDED_REASON_CHARACTERS,
            "explanation.reply_needed_reason",
        ),
        confidence_level=(
            ExplanationConfidenceLevel.LOW
            if is_doubtful
            else _read_confidence(answer.confidence_level)
        ),
        uncertainty_note=tidy_line(
            answer.uncertainty_note,
            MAX_UNCERTAINTY_NOTE_CHARACTERS,
            "explanation.uncertainty_note",
        ),
        used_knowledge_ids=used_knowledge_ids,
        is_deadline_dropped=is_deadline_dropped,
        dropped_due_date_count=dropped_due_date_count,
    )


def _check_action(
    answer: RequiredActionAnswer,
    printed_dates: Collection[PrintedDate],
    letter_date: date | None,
) -> LetterRequiredAction:
    # A date of an official source is not printed in the letter, so it is never
    # a due date. The action itself is still right and stays.
    due_date = read_answer_date(answer.due_date)
    if due_date is not None and (
        (letter_date is not None and due_date < letter_date)
        or not is_printed_date(due_date, printed_dates, letter_date)
    ):
        due_date = None
    needed_documents = (
        tidy_line(
            document,
            MAX_NEEDED_DOCUMENT_CHARACTERS,
            "explanation.needed_documents",
        )
        for document in _find_filled_documents(answer)[:MAX_NEEDED_DOCUMENTS]
    )
    return LetterRequiredAction(
        action=tidy_line(answer.action, MAX_ACTION_CHARACTERS, "explanation.action")
        or "",
        needed_documents=tuple(document for document in needed_documents if document),
        due_date=due_date,
    )


def _find_filled_documents(answer: RequiredActionAnswer) -> list[str]:
    return [
        document for document in answer.needed_documents if has_visible_text(document)
    ]


def _keep_known_ids(
    named_ids: Sequence[str], knowledge_ids: Sequence[UUID]
) -> tuple[UUID, ...]:
    # In the order of the blocks, so the best source stands first.
    read_ids = {read_answer_id(named_id) for named_id in named_ids}
    return tuple(
        knowledge_id
        for knowledge_id in dict.fromkeys(knowledge_ids)
        if knowledge_id in read_ids
    )


def _read_confidence(confidence_text: str | None) -> ExplanationConfidenceLevel:
    # `LOW` is the careful choice: the app then shows that it is not sure.
    try:
        return ExplanationConfidenceLevel((confidence_text or "").strip().lower())
    except ValueError:
        return ExplanationConfidenceLevel.LOW
