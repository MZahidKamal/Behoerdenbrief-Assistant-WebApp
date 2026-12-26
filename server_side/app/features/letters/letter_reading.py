"""The letter reading step: the request to the model and the checks of its answer.

The answer goes through two steps (RAG §8.1, MEMORY D-334):

1. The form: complete, valid JSON, right types. Only here an answer can be
   invalid, and then the caller tries again.
2. The values: every date, quote and number is checked. A wrong value is
   dropped, and the letter goes on without it.

All functions are pure: no database and no call of a model. No log line and no
error holds a text of the letter (SECURITY §15).
"""

import logging
import re
from collections.abc import Sequence
from datetime import date
from typing import Final

from email_validator import EmailNotValidError, validate_email
from pydantic import JsonValue

from app.features.letters.constants import (
    DEFAULT_REFERENCE_NUMBER_LABELS,
    EARLIEST_LETTER_DATE,
    LATEST_LETTER_DATE,
    LETTER_READING_MAX_OUTPUT_TOKENS,
    LETTER_READING_TEMPERATURE,
    MAX_CHECKED_HEADER_ENTRIES,
    MAX_DEADLINE_QUOTE_CHARACTERS,
    MAX_DEPARTMENT_CHARACTERS,
    MAX_DETECTED_TOPIC_CHARACTERS,
    MAX_EXTRACTED_TEXT_CHARACTERS,
    MAX_HEADER_ADDRESS_CHARACTERS,
    MAX_HEADER_ADDRESS_LINES,
    MAX_HEADER_EMAIL_CHARACTERS,
    MAX_LETTER_PAGE_IMAGES,
    MAX_LETTER_SEARCH_QUERIES,
    MAX_OFFICER_NAME_CHARACTERS,
    MAX_PHONE_CHARACTERS,
    MAX_RECEIVER_NAME_CHARACTERS,
    MAX_REFERENCE_NUMBER_LABEL_CHARACTERS,
    MAX_REFERENCE_NUMBER_VALUE_CHARACTERS,
    MAX_REFERENCE_NUMBERS,
    MAX_SENDER_AUTHORITY_NAME_CHARACTERS,
    LetterReadability,
    ReferenceNumberKind,
)
from app.features.letters.letter_text_comparison import (
    is_number_in_letter_text,
    is_quote_in_letter_text,
    normalise_quote,
    prepare_letter_text,
    remove_spaces,
)
from app.features.letters.printed_dates import is_date_in_quote
from app.features.letters.schemas import (
    DeadlineAnswer,
    LetterHeader,
    LetterHeaderDeadline,
    LetterHeaderReceiver,
    LetterHeaderReferenceNumber,
    LetterHeaderSender,
    LetterReadingAnswer,
    LetterReadingResult,
    ReceiverAnswer,
    ReferenceNumberAnswer,
    SenderAnswer,
)
from app.integrations.llm.answers import build_answer_json_schema, parse_llm_answer
from app.integrations.llm.base import (
    LlmImagePart,
    LlmRequest,
    LlmResult,
    LlmUserMessage,
)
from app.integrations.llm.prompt_files import PromptFile

# Only the digits 0 to 9, because `\d` also finds digits of other scripts.
_ISO_DATE: Final = re.compile("[0-9]{4}-[0-9]{2}-[0-9]{2}")

logger = logging.getLogger(__name__)


def build_letter_reading_request(
    page_images: Sequence[LlmImagePart], prompt_file: PromptFile
) -> LlmRequest:
    """Build the request that reads all pages of one letter.

    The user message has only the images. No data of the user goes with them
    (SECURITY §9.1).

    Args:
        page_images: One image for each page, in the order of the pages.
        prompt_file: The loaded prompt of the step `letter_reading`.

    Returns:
        The request, for the primary and for the fallback model.

    Raises:
        ValueError: There is no page, or there are more than 10.
    """
    if not 1 <= len(page_images) <= MAX_LETTER_PAGE_IMAGES:
        raise ValueError(
            f"A letter must have from 1 to {MAX_LETTER_PAGE_IMAGES} page images."
        )
    return LlmRequest(
        system_prompt=prompt_file.text,
        messages=(LlmUserMessage(parts=tuple(page_images)),),
        answer_json_schema=build_answer_json_schema(LetterReadingAnswer),
        temperature=LETTER_READING_TEMPERATURE,
        max_output_tokens=LETTER_READING_MAX_OUTPUT_TOKENS,
    )


def read_letter_answer(llm_result: LlmResult) -> LetterReadingResult:
    """Read and check the answer of the model about a letter.

    Args:
        llm_result: What the model gave back.

    Returns:
        Only the values that passed the checks. `is_unreadable` is true when
        the model found no text; this is a valid answer.

    Raises:
        LlmAnswerInvalidError: The answer is not complete or has a wrong form.
    """
    return check_letter_answer(parse_llm_answer(llm_result, LetterReadingAnswer))


def check_letter_answer(answer: LetterReadingAnswer) -> LetterReadingResult:
    """Keep only the values of an answer that the letter proves.

    Args:
        answer: The answer in its right form.

    Returns:
        The checked result. It names how many values were dropped.
    """
    # Compare with the text that is stored, so a later step finds the same.
    extracted_text = _cut_text(
        answer.extracted_text.strip(), MAX_EXTRACTED_TEXT_CHARACTERS, "extracted_text"
    )
    letter_date = _read_date(answer.header.letter_date)
    deadlines, dropped_deadline_count = _check_deadlines(
        answer.header.deadlines, letter_date, extracted_text
    )
    reference_numbers, dropped_reference_number_count = _check_reference_numbers(
        answer.header.reference_numbers, extracted_text
    )
    return LetterReadingResult(
        extracted_text=extracted_text,
        sender_authority_name=_tidy_line(
            answer.header.sender.authority_name,
            MAX_SENDER_AUTHORITY_NAME_CHARACTERS,
            "sender.authority_name",
        ),
        header=LetterHeader(
            sender=_check_sender(answer.header.sender),
            receiver=_check_receiver(answer.header.receiver),
            letter_date=letter_date,
            deadlines=tuple(deadlines),
            reference_numbers=tuple(reference_numbers),
        ),
        detected_topic=_tidy_line(
            answer.detected_topic, MAX_DETECTED_TOPIC_CHARACTERS, "detected_topic"
        ),
        search_queries=tuple(answer.search_queries[:MAX_LETTER_SEARCH_QUERIES]),
        readability=_read_readability(answer.readability),
        dropped_deadline_count=dropped_deadline_count,
        dropped_reference_number_count=dropped_reference_number_count,
    )


def build_stored_header(reading_result: LetterReadingResult) -> dict[str, JsonValue]:
    """Build the header that header version 1 stores (DATA_MODEL §3.5).

    The name of the authority is not in it: the authority changes only with its
    own action (PRD E-09, API_DESIGN §4.5).

    Args:
        reading_result: The checked result of the letter reading.

    Returns:
        The header as JSON values, ready for the encryption.
    """
    return reading_result.header.model_dump(mode="json")


def _check_deadlines(
    answers: Sequence[DeadlineAnswer], letter_date: date | None, extracted_text: str
) -> tuple[list[LetterHeaderDeadline], int]:
    # A wrong deadline is worse than a missing one, because the user trusts it.
    deadlines: list[LetterHeaderDeadline] = []
    known_deadlines: set[tuple[date, str]] = set()
    prepared_text = prepare_letter_text(extracted_text)
    dropped_count = max(0, len(answers) - MAX_CHECKED_HEADER_ENTRIES)
    for answer in answers[:MAX_CHECKED_HEADER_ENTRIES]:
        deadline_date = _read_date(answer.date)
        quote = _collapse_spaces(answer.quote)
        # The search is the slow check, so it comes last. A too long quote
        # never reaches it.
        if (
            deadline_date is None
            or (letter_date is not None and deadline_date < letter_date)
            or len(quote) > MAX_DEADLINE_QUOTE_CHARACTERS
            or not is_date_in_quote(deadline_date, answer.quote or "", letter_date)
            or not is_quote_in_letter_text(answer.quote or "", prepared_text)
        ):
            dropped_count += 1
            continue
        # The same deadline often stands on two pages.
        key = (deadline_date, normalise_quote(answer.quote or ""))
        if key not in known_deadlines:
            known_deadlines.add(key)
            deadlines.append(LetterHeaderDeadline(date=deadline_date, quote=quote))
    return deadlines, dropped_count


def _check_reference_numbers(
    answers: Sequence[ReferenceNumberAnswer], extracted_text: str
) -> tuple[list[LetterHeaderReferenceNumber], int]:
    # A wrong number would open a wrong case for the user (MEMORY D-252).
    reference_numbers: list[LetterHeaderReferenceNumber] = []
    known_numbers: set[tuple[ReferenceNumberKind, str]] = set()
    dropped_count = max(0, len(answers) - MAX_CHECKED_HEADER_ENTRIES)
    for answer in answers[:MAX_CHECKED_HEADER_ENTRIES]:
        kind = _read_kind(answer.kind)
        value = _collapse_spaces(answer.value)
        key = (kind, remove_spaces(value))
        if key in known_numbers:
            continue
        if (
            len(value) > MAX_REFERENCE_NUMBER_VALUE_CHARACTERS
            or len(reference_numbers) == MAX_REFERENCE_NUMBERS
            or not is_number_in_letter_text(value, extracted_text)
        ):
            dropped_count += 1
            continue
        known_numbers.add(key)
        label = _tidy_line(
            answer.label,
            MAX_REFERENCE_NUMBER_LABEL_CHARACTERS,
            "reference_numbers.label",
        )
        reference_numbers.append(
            LetterHeaderReferenceNumber(
                kind=kind,
                label=label or DEFAULT_REFERENCE_NUMBER_LABELS[kind],
                value=value,
            )
        )
    return reference_numbers, dropped_count


def _check_sender(answer: SenderAnswer) -> LetterHeaderSender:
    return LetterHeaderSender(
        department=_tidy_line(
            answer.department, MAX_DEPARTMENT_CHARACTERS, "sender.department"
        ),
        officer_name=_tidy_line(
            answer.officer_name, MAX_OFFICER_NAME_CHARACTERS, "sender.officer_name"
        ),
        phone=_check_phone(answer.phone),
        email=_check_email(answer.email),
        address=_check_address(answer.address, "sender.address"),
    )


def _check_receiver(answer: ReceiverAnswer) -> LetterHeaderReceiver:
    return LetterHeaderReceiver(
        name=_tidy_line(answer.name, MAX_RECEIVER_NAME_CHARACTERS, "receiver.name"),
        address=_check_address(answer.address, "receiver.address"),
    )


def _check_phone(phone: str | None) -> str | None:
    # A cut phone number is a wrong number, so a too long one is dropped.
    phone_text = _collapse_spaces(phone)
    if len(phone_text) > MAX_PHONE_CHARACTERS:
        _log_shorter_field("sender.phone", len(phone_text), 0)
        return None
    return phone_text or None


def _check_email(email: str | None) -> str | None:
    # The user could not save a wrong address again, and a cut one is wrong.
    email_text = _collapse_spaces(email)
    if not email_text:
        return None
    try:
        validate_email(email_text, check_deliverability=False, allow_smtputf8=False)
    except EmailNotValidError:
        is_valid = False
    else:
        is_valid = len(email_text) <= MAX_HEADER_EMAIL_CHARACTERS
    if is_valid:
        return email_text
    _log_shorter_field("sender.email", len(email_text), 0)
    return None


def _read_date(date_text: str | None) -> date | None:
    text = (date_text or "").strip()
    if _ISO_DATE.fullmatch(text) is None:
        return None
    try:
        parsed_date = date.fromisoformat(text)
    except ValueError:
        return None
    is_possible = EARLIEST_LETTER_DATE <= parsed_date <= LATEST_LETTER_DATE
    return parsed_date if is_possible else None


def _read_kind(kind_text: str | None) -> ReferenceNumberKind:
    # A model can write an allowed value with other capital letters.
    try:
        return ReferenceNumberKind((kind_text or "").strip().lower())
    except ValueError:
        return ReferenceNumberKind.OTHER


def _read_readability(readability_text: str | None) -> LetterReadability:
    # `POOR` is the careful choice: the app then shows that it is not sure.
    try:
        return LetterReadability((readability_text or "").strip().lower())
    except ValueError:
        return LetterReadability.POOR


def _collapse_spaces(text: str | None) -> str:
    return " ".join((text or "").split())


def _tidy_line(text: str | None, max_characters: int, field_name: str) -> str | None:
    return _cut_text(_collapse_spaces(text), max_characters, field_name) or None


def _check_address(address: str | None, field_name: str) -> str | None:
    # The city stands at the end. A cut address would send a reply to a wrong
    # place, so a too long one is dropped.
    lines = [_collapse_spaces(line) for line in (address or "").split("\n")]
    filled_lines = [line for line in lines if line]
    full_address = "\n".join(filled_lines)
    if (
        len(filled_lines) > MAX_HEADER_ADDRESS_LINES
        or len(full_address) > MAX_HEADER_ADDRESS_CHARACTERS
    ):
        _log_shorter_field(field_name, len(full_address), 0)
        return None
    return full_address or None


def _cut_text(text: str, max_characters: int, field_name: str) -> str:
    # Cut at the end of a word. A text without any space is cut hard.
    if len(text) <= max_characters:
        return text
    short_text = text[:max_characters]
    if not text[max_characters].isspace():
        word_ends = [match.start() for match in re.finditer(r"\s", short_text)]
        if word_ends:
            short_text = short_text[: word_ends[-1]]
    short_text = short_text.rstrip()
    _log_shorter_field(field_name, len(text), len(short_text))
    return short_text


def _log_shorter_field(field_name: str, original_length: int, kept_length: int) -> None:
    # Only the name and the lengths, never the text (RAG §8.1). A dropped value
    # has the kept length 0.
    logger.warning(
        "A field of a letter was too long or not valid.",
        extra={
            "field_name": field_name,
            "original_length": original_length,
            "kept_length": kept_length,
        },
    )
