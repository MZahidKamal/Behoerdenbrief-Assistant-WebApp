"""The translation step: the request to the model and the checks of its answer.

A translation cannot be repaired. So a wrong answer is refused as a whole, and
the caller tries again (RAG §8.1):

- an invented reference number, because the user could send it to an authority;
- a text that is not Bengali, empty or far too long.

Only one thing is repaired: a number that is right but marked in a wrong way
loses its mark. A missing bold number must not fail a whole letter.

Nobody checks here that the translation is complete, and nobody checks the
dates and amounts inside the Bengali text. The evaluation measures both (T-354).

All functions are pure: no database and no call of a model. No log line and no
error holds a text of the letter or of the translation (SECURITY §15).
"""

import logging
import unicodedata
from collections.abc import Sequence

from app.features.letters.answer_checks import (
    collapse_spaces,
    has_enough_bengali,
    has_visible_text,
)
from app.features.letters.constants import (
    MAX_MARKED_REFERENCE_NUMBERS,
    MAX_REFERENCE_NUMBER_VALUE_CHARACTERS,
    MAX_TRANSLATION_CHARACTERS,
    TRANSLATION_MAX_OUTPUT_TOKENS,
    TRANSLATION_TEMPERATURE,
)
from app.features.letters.letter_text_comparison import (
    is_number_in_letter_text,
    remove_spaces,
)
from app.features.letters.schemas import (
    LetterTranslationAnswer,
    LetterTranslationParagraph,
    LetterTranslationResult,
    LetterTranslationSegment,
    TranslationSegmentAnswer,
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
    LlmThinkingEffort,
    LlmUserMessage,
)
from app.integrations.llm.prompt_building import (
    DataBlockName,
    TextBlock,
    build_user_message_text,
)
from app.integrations.llm.prompt_files import PromptFile

logger = logging.getLogger(__name__)


def build_letter_translation_request(
    letter_text: str, prompt_file: PromptFile
) -> LlmRequest:
    """Build the request that translates one letter.

    The user message has only the text of the letter (SECURITY §9.1).

    Args:
        letter_text: The stored text of all pages.
        prompt_file: The loaded prompt of the step `translation`.

    Returns:
        The request, for the primary and for the fallback model.

    Raises:
        ValueError: The letter has no text. Such a letter ends before this step.
    """
    message_text = build_user_message_text(
        [TextBlock(block_name=DataBlockName.LETTER_TEXT, text=letter_text)]
    )
    return LlmRequest(
        system_prompt=prompt_file.text,
        messages=(LlmUserMessage(parts=(LlmTextPart(text=message_text),)),),
        answer_json_schema=build_answer_json_schema(LetterTranslationAnswer),
        temperature=TRANSLATION_TEMPERATURE,
        max_output_tokens=TRANSLATION_MAX_OUTPUT_TOKENS,
        thinking_effort=LlmThinkingEffort.LOW,
    )


def read_translation_answer(
    llm_result: LlmResult, letter_text: str
) -> LetterTranslationResult:
    """Read and check the answer of the model with the translation.

    Args:
        llm_result: What the model gave back.
        letter_text: The stored text of the letter that was sent.

    Returns:
        The translation in the form in which it is stored.

    Raises:
        LlmAnswerInvalidError: The answer has a wrong form, or one of the checks
            of `check_translation_answer` failed.
    """
    answer = parse_llm_answer(llm_result, LetterTranslationAnswer)
    return check_translation_answer(restore_answer_brackets(answer), letter_text)


def check_translation_answer(
    answer: LetterTranslationAnswer, letter_text: str
) -> LetterTranslationResult:
    """Check a translation against its letter.

    Args:
        answer: The answer in its right form, with `<` and `>` turned back.
        letter_text: The stored text of the letter.

    Returns:
        The translation without empty segments and paragraphs.

    Raises:
        LlmAnswerInvalidError: The translation is too long, has an invented
            number or too many of them, has no text or is not Bengali.
    """
    answer_segments = [
        segment for paragraph in answer.paragraphs for segment in paragraph.segments
    ]
    # First the length, because it costs nothing. A cut translation would look
    # complete, so it is refused.
    if sum(len(segment.text) for segment in answer_segments) > (
        MAX_TRANSLATION_CHARACTERS
    ):
        raise LlmAnswerInvalidError(LlmAnswerProblem.TOO_LONG)
    _check_marked_numbers(answer_segments, letter_text)

    paragraphs = tuple(
        LetterTranslationParagraph(segments=segments)
        for segments in (
            _build_segments(paragraph.segments) for paragraph in answer.paragraphs
        )
        if has_visible_text("".join(segment.text for segment in segments))
    )
    if not paragraphs:
        raise LlmAnswerInvalidError(LlmAnswerProblem.MISSING_TEXT)
    unmarked_text = "".join(
        segment.text
        for paragraph in paragraphs
        for segment in paragraph.segments
        if segment.reference_value is None
    )
    if not has_enough_bengali(unmarked_text):
        raise LlmAnswerInvalidError(LlmAnswerProblem.NOT_BENGALI)

    _log_removed_marks(answer_segments)
    return LetterTranslationResult(paragraphs=paragraphs)


def _check_marked_numbers(
    answer_segments: Sequence[TranslationSegmentAnswer], letter_text: str
) -> None:
    values = [
        collapse_spaces(segment.reference_value)
        for segment in answer_segments
        if _has_reference_value(segment)
    ]
    # No number of a letter is so long.
    if any(len(value) > MAX_REFERENCE_NUMBER_VALUE_CHARACTERS for value in values):
        raise LlmAnswerInvalidError(LlmAnswerProblem.INVENTED_VALUE)
    # The same number often stands in several places. It is searched once.
    different_numbers = {_build_number_key(value) for value in values}
    if len(different_numbers) > MAX_MARKED_REFERENCE_NUMBERS:
        raise LlmAnswerInvalidError(LlmAnswerProblem.TOO_MANY_VALUES)
    if not all(
        is_number_in_letter_text(number, letter_text) for number in different_numbers
    ):
        raise LlmAnswerInvalidError(LlmAnswerProblem.INVENTED_VALUE)


def _build_segments(
    answer_segments: Sequence[TranslationSegmentAnswer],
) -> tuple[LetterTranslationSegment, ...]:
    # A segment with only a space stays: it stands between two numbers.
    return tuple(
        LetterTranslationSegment(
            text=segment.text,
            reference_value=(
                collapse_spaces(segment.reference_value)
                if _is_marked_right(segment)
                else None
            ),
        )
        for segment in answer_segments
        if segment.text
    )


def _has_reference_value(segment: TranslationSegmentAnswer) -> bool:
    # A model can write an empty text in place of `null`.
    return bool(collapse_spaces(segment.reference_value))


def _is_marked_right(segment: TranslationSegmentAnswer) -> bool:
    return _has_reference_value(segment) and (
        _build_number_key(segment.reference_value) == _build_number_key(segment.text)
    )


def _build_number_key(number: str | None) -> str:
    # The same rule as the search in the letter: NFC and without spaces.
    return remove_spaces(unicodedata.normalize("NFC", number or ""))


def _log_removed_marks(answer_segments: Sequence[TranslationSegmentAnswer]) -> None:
    # The stored translation does not show it, so only the log can.
    removed_mark_count = sum(
        _has_reference_value(segment) and not _is_marked_right(segment)
        for segment in answer_segments
    )
    if removed_mark_count:
        logger.warning(
            "A translation has reference numbers with a wrong mark.",
            extra={"removed_mark_count": removed_mark_count},
        )
