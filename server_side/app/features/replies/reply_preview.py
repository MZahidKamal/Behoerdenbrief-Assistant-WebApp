"""The reply preview step: the request to the model and the checks of its answer.

The preview says in Bengali what the reply will say. The German letter is made
from it later, so the user reads and changes only the preview (PRD R-01).

The rules for a preview text are one function. The tool `update_reply_preview`
uses the same function, so the chat can never save a text that this step would
refuse (SECURITY §10a.1).

All functions are pure: no database and no call of a model. No log line and no
error holds a text of the letter or of the preview (SECURITY §15).
"""

from collections.abc import Sequence

from app.features.letters.answer_checks import (
    collapse_spaces,
    cut_text,
    has_enough_bengali,
    has_visible_text,
    log_shorter_field,
)
from app.features.replies.constants import (
    MAX_OPEN_QUESTION_CHARACTERS,
    MAX_OPEN_QUESTIONS,
    MAX_REPLY_PREVIEW_CHARACTERS,
    REPLY_PREVIEW_MAX_OUTPUT_TOKENS,
    REPLY_PREVIEW_TEMPERATURE,
)
from app.features.replies.schemas import ReplyPreviewAnswer, ReplyPreviewResult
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
    LlmThinkingEffort,
    LlmUserMessage,
)
from app.integrations.llm.prompt_building import (
    DataBlockName,
    KnowledgeBlock,
    TextBlock,
    build_optional_text_blocks,
    build_user_message_text,
)
from app.integrations.llm.prompt_files import PromptFile


def build_reply_preview_request(
    letter_text: str,
    explanation_block: TextBlock,
    knowledge_blocks: Sequence[KnowledgeBlock],
    prompt_file: PromptFile,
) -> LlmRequest:
    """Build the request that writes the preview of one reply.

    Args:
        letter_text: The stored text of all pages.
        explanation_block: The stored explanation, from `build_explanation_block`.
        knowledge_blocks: The chunks of the explanation; empty when there are
            none.
        prompt_file: The loaded prompt of the step `reply_preview`.

    Returns:
        The request, for the primary and for the fallback model.

    Raises:
        ValueError: The letter has no text, or the second block is no
            explanation. Both are mistakes in our code: a letter without a text
            has no such step.
    """
    if explanation_block.block_name != DataBlockName.EXPLANATION:
        raise ValueError("The preview needs the block of the explanation.")
    message_text = build_user_message_text(
        [
            TextBlock(block_name=DataBlockName.LETTER_TEXT, text=letter_text),
            explanation_block,
            *knowledge_blocks,
        ]
    )
    return LlmRequest(
        system_prompt=prompt_file.text,
        messages=(LlmUserMessage(parts=(LlmTextPart(text=message_text),)),),
        answer_json_schema=build_answer_json_schema(ReplyPreviewAnswer),
        temperature=REPLY_PREVIEW_TEMPERATURE,
        max_output_tokens=REPLY_PREVIEW_MAX_OUTPUT_TOKENS,
        thinking_effort=LlmThinkingEffort.LOW,
    )


def read_reply_preview_answer(llm_result: LlmResult) -> ReplyPreviewResult:
    """Read and check the answer of the model with the preview.

    Args:
        llm_result: What the model gave back.

    Returns:
        The preview and its open questions.

    Raises:
        LlmAnswerInvalidError: The answer has a wrong form, or its text breaks
            one of the rules of `find_preview_text_problem`.
    """
    answer = restore_answer_brackets(parse_llm_answer(llm_result, ReplyPreviewAnswer))
    problem = find_preview_text_problem(answer.preview_text)
    if problem is not None:
        raise LlmAnswerInvalidError(problem)
    return ReplyPreviewResult(
        preview_text=answer.preview_text.strip(),
        open_questions=tidy_open_questions(answer.open_questions),
    )


def find_preview_text_problem(preview_text: str) -> LlmAnswerProblem | None:
    """Check the rules for every text of a preview.

    This step turns a problem into invalid output. The tool of the chat turns it
    into `invalid_tool_input`.

    Args:
        preview_text: The complete text. Spaces around it do not count.

    Returns:
        The rule that the text breaks, or `None` when it is good.
    """
    if not has_visible_text(preview_text):
        return LlmAnswerProblem.MISSING_TEXT
    # Never cut: the user would not see that the end of the reply is missing.
    if len(preview_text.strip()) > MAX_REPLY_PREVIEW_CHARACTERS:
        return LlmAnswerProblem.TOO_LONG
    if not has_enough_bengali(preview_text):
        return LlmAnswerProblem.NOT_BENGALI
    return None


def tidy_open_questions(questions: Sequence[str]) -> tuple[str, ...]:
    """Bring the open questions into their stored form.

    Args:
        questions: The questions as the model wrote them.

    Returns:
        At most 10 questions, each on one line, cut at its limit and only once.
        An empty one is dropped.
    """
    different_questions = tuple(
        dict.fromkeys(
            collapse_spaces(question)
            for question in questions
            if has_visible_text(question)
        )
    )
    if len(different_questions) > MAX_OPEN_QUESTIONS:
        # Here the two numbers of the log line count questions.
        log_shorter_field(
            "reply_preview.open_questions", len(different_questions), MAX_OPEN_QUESTIONS
        )
    # Cut only the ones that stay, so an answer can never fill the log.
    return tuple(
        cut_text(question, MAX_OPEN_QUESTION_CHARACTERS, "reply_preview.open_question")
        for question in different_questions[:MAX_OPEN_QUESTIONS]
    )


def build_open_question_blocks(open_questions: Sequence[str]) -> tuple[TextBlock, ...]:
    """Build the block of the open questions for a later step.

    Args:
        open_questions: The current list; empty when nothing is open.

    Returns:
        One block with one question on each line, or no block.
    """
    question_lines = "\n".join(f"- {question}" for question in open_questions)
    return build_optional_text_blocks(DataBlockName.OPEN_QUESTIONS, question_lines)
