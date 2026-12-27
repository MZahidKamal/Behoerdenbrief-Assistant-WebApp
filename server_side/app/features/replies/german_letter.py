"""The German letter step: the request to the model and the checks of its answer.

This text goes to an authority, and the user may not be able to read it. So the
checks are strict: one wrong value refuses the whole letter, and the caller tries
again. Nothing is corrected and nothing is cut (RAG §8.1).

The template adds the sender, the recipient, the date, the reference numbers, the
salutation and the closing (RAG §7.6). The model writes none of them.

Known limits: numbers in words and numbers without a currency are not checked.
Nobody can see here whether the text says the same as the preview, or whether it
holds the name of the user, because this step does not know the name.

All functions are pure: no database and no call of a model. No log line and no
error holds a text of the letter (SECURITY §15).
"""

import logging
import re
import unicodedata
from collections.abc import Sequence
from typing import Final

from app.features.letters.answer_checks import (
    collapse_spaces,
    has_bengali_sign,
    has_visible_text,
)
from app.features.letters.letter_text_comparison import (
    is_number_in_letter_text,
    remove_spaces,
)
from app.features.replies.attachment_claims import (
    claims_attachment,
    count_preview_attachments,
)
from app.features.replies.constants import (
    GERMAN_LETTER_MAX_OUTPUT_TOKENS,
    GERMAN_LETTER_TEMPERATURE,
    MAX_GERMAN_ATTACHMENT_CHARACTERS,
    MAX_GERMAN_ATTACHMENTS,
    MAX_GERMAN_BODY_CHARACTERS,
    MAX_GERMAN_BODY_PARAGRAPHS,
    MAX_GERMAN_SUBJECT_CHARACTERS,
    MIN_CHECKED_REFERENCE_NUMBER_SIGNS,
    GermanLetterPlaceholder,
)
from app.features.replies.letter_facts import (
    KnownFacts,
    has_invented_amount,
    has_invented_date,
    read_known_facts,
)
from app.features.replies.reply_preview import build_open_question_blocks
from app.features.replies.schemas import GermanLetterAnswer, GermanLetterResult
from app.features.replies.template_phrases import remove_template_phrases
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

_ALLOWED_PLACEHOLDER: Final = re.compile(
    "|".join(map(re.escape, GermanLetterPlaceholder))
)

logger = logging.getLogger(__name__)


def build_german_letter_request(
    *,
    letter_text: str | None,
    knowledge_blocks: Sequence[KnowledgeBlock],
    reply_preview: str,
    open_questions: Sequence[str],
    prompt_file: PromptFile,
) -> LlmRequest:
    """Build the request that writes the German subject and body.

    Args:
        letter_text: The stored text of all pages, or `None` for a composed
            letter (MEMORY D-255).
        knowledge_blocks: The chunks of the explanation; empty when there are
            none.
        reply_preview: The current Bengali preview.
        open_questions: What the user has not answered yet. The letter must say
            nothing about it.
        prompt_file: The loaded prompt of the step `german_letter`.

    Returns:
        The request, for the primary and for the fallback model.

    Raises:
        ValueError: The preview is empty. This is a mistake in our code: without
            a preview there is nothing to write.
    """
    message_text = build_user_message_text(
        [
            *build_optional_text_blocks(DataBlockName.LETTER_TEXT, letter_text),
            *knowledge_blocks,
            TextBlock(block_name=DataBlockName.REPLY_PREVIEW, text=reply_preview),
            *build_open_question_blocks(open_questions),
        ]
    )
    return LlmRequest(
        system_prompt=prompt_file.text,
        messages=(LlmUserMessage(parts=(LlmTextPart(text=message_text),)),),
        answer_json_schema=build_answer_json_schema(GermanLetterAnswer),
        temperature=GERMAN_LETTER_TEMPERATURE,
        max_output_tokens=GERMAN_LETTER_MAX_OUTPUT_TOKENS,
        thinking_effort=LlmThinkingEffort.LOW,
    )


def read_german_letter_answer(
    llm_result: LlmResult,
    *,
    reply_preview: str,
    letter_text: str | None,
    reference_numbers: Sequence[str],
) -> GermanLetterResult:
    """Read and check the answer of the model with the German letter.

    Args:
        llm_result: What the model gave back.
        reply_preview: The preview that was sent.
        letter_text: The letter that was sent, or `None`.
        reference_numbers: The values of all reference numbers of the current
            header.

    Returns:
        The letter without the parts of the template. Its placeholders are not
        filled yet.

    Raises:
        LlmAnswerInvalidError: The answer has a wrong form, or one of the checks
            of `check_german_letter_answer` failed.
    """
    answer = parse_llm_answer(llm_result, GermanLetterAnswer)
    return check_german_letter_answer(
        restore_answer_brackets(answer),
        reply_preview=reply_preview,
        letter_text=letter_text,
        reference_numbers=reference_numbers,
    )


def check_german_letter_answer(
    answer: GermanLetterAnswer,
    *,
    reply_preview: str,
    letter_text: str | None,
    reference_numbers: Sequence[str],
) -> GermanLetterResult:
    """Check a German letter against its preview, its letter and its header.

    Args:
        answer: The answer in its right form.
        reply_preview: The preview that was sent.
        letter_text: The letter that was sent, or `None`.
        reference_numbers: The values of the header.

    Returns:
        The checked letter.

    Raises:
        LlmAnswerInvalidError: A text is missing or too long, or it holds a
            Bengali sign, a wrong placeholder, a reference number, or a date, an
            amount or an attachment that no source has.
    """
    subject = _tidy_german_text(answer.subject)
    body_texts = [_tidy_german_text(text) for text in answer.body_paragraphs]
    attachments = tuple(
        _tidy_german_text(text) for text in answer.attachments if has_visible_text(text)
    )

    # The limits come first, so the slow checks never read a huge answer.
    _check_limits(subject, body_texts, attachments)
    known_facts = read_known_facts(reply_preview, letter_text)
    for text in (subject, *body_texts, *attachments):
        problem = _find_problem(text, known_facts, reference_numbers)
        if problem is not None:
            raise LlmAnswerInvalidError(problem)

    # Each line is a paragraph of its own, so a salutation in the first line of
    # a longer text is found too.
    paragraphs = tuple(
        _tidy_german_text(line)
        for text in answer.body_paragraphs
        for line in text.split("\n")
        if has_visible_text(line)
    )
    body_paragraphs = remove_template_phrases(paragraphs)
    removed_count = len(paragraphs) - len(body_paragraphs)
    if removed_count:
        logger.info(
            "Paragraphs that the letter template writes itself were removed.",
            extra={"removed_paragraph_count": removed_count},
        )

    if not has_visible_text(subject) or not body_paragraphs:
        raise LlmAnswerInvalidError(LlmAnswerProblem.MISSING_TEXT)
    if len(body_paragraphs) > MAX_GERMAN_BODY_PARAGRAPHS:
        raise LlmAnswerInvalidError(LlmAnswerProblem.TOO_MANY_VALUES)
    if _has_invented_attachment(subject, body_paragraphs, attachments, reply_preview):
        raise LlmAnswerInvalidError(LlmAnswerProblem.INVENTED_ATTACHMENT)

    printed_text = "\n".join((subject, *body_paragraphs, *attachments))
    return GermanLetterResult(
        subject=subject,
        body_paragraphs=body_paragraphs,
        attachments=attachments,
        used_placeholders=tuple(
            placeholder
            for placeholder in GermanLetterPlaceholder
            if placeholder in printed_text
        ),
    )


def has_wrong_placeholder(text: str) -> bool:
    """Find out whether a text has a brace that is no allowed placeholder.

    The authority would see it in the letter. So the rendering uses this check
    too, before it fills the placeholders (SECURITY §9.1).

    Args:
        text: One text of the letter with its placeholders.

    Returns:
        Whether a brace is left when the three allowed placeholders are gone.
    """
    # One pass only: two halves that join to a new placeholder stay a mistake.
    other_text = _ALLOWED_PLACEHOLDER.sub("", text)
    return "{" in other_text or "}" in other_text


def _tidy_german_text(text: str) -> str:
    # German needs no invisible signs, and one inside a number or a placeholder
    # would hide it from the checks.
    return collapse_spaces(
        "".join(sign for sign in text if unicodedata.category(sign) != "Cf")
    )


def _check_limits(
    subject: str, body_texts: Sequence[str], attachments: Sequence[str]
) -> None:
    # Never cut: the user would not see that a part of the letter is missing.
    if (
        len(subject) > MAX_GERMAN_SUBJECT_CHARACTERS
        or sum(map(len, body_texts)) > MAX_GERMAN_BODY_CHARACTERS
        or any(len(text) > MAX_GERMAN_ATTACHMENT_CHARACTERS for text in attachments)
    ):
        raise LlmAnswerInvalidError(LlmAnswerProblem.TOO_LONG)
    if len(attachments) > MAX_GERMAN_ATTACHMENTS:
        raise LlmAnswerInvalidError(LlmAnswerProblem.TOO_MANY_VALUES)


def _has_invented_attachment(
    subject: str,
    body_paragraphs: Sequence[str],
    attachments: Sequence[str],
    reply_preview: str,
) -> bool:
    known_count = count_preview_attachments(reply_preview)
    if len(attachments) > known_count:
        return True
    # With one known document, a sentence about it is right.
    return known_count == 0 and (
        claims_attachment(subject, is_subject=True)
        or any(map(claims_attachment, body_paragraphs))
    )


def _find_problem(
    text: str, known_facts: KnownFacts, reference_numbers: Sequence[str]
) -> LlmAnswerProblem | None:
    # PRD R-13: no Bengali in the German letter.
    if has_bengali_sign(text):
        return LlmAnswerProblem.HAS_BENGALI
    if has_wrong_placeholder(text):
        return LlmAnswerProblem.WRONG_PLACEHOLDER
    # The reference block of the template lists the numbers (MEMORY D-250).
    if any(
        is_number_in_letter_text(number, text)
        for number in reference_numbers
        if len(remove_spaces(number)) >= MIN_CHECKED_REFERENCE_NUMBER_SIGNS
    ):
        return LlmAnswerProblem.HAS_REFERENCE_NUMBER
    if has_invented_date(text, known_facts):
        return LlmAnswerProblem.INVENTED_DATE
    if has_invented_amount(text, known_facts):
        return LlmAnswerProblem.INVENTED_AMOUNT
    return None
