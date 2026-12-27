"""Fill the placeholders of the German letter with the data of the sender.

The model never sees the name or the address of the user. It writes placeholders,
and our code replaces them directly before the rendering (SECURITY §9.1).

The placeholders are checked before the filling and never after it: a brace in a
name is a sign of the name, not a mistake of the model.

Known limits: a closing and the address of the sender in one single paragraph
stay, and so does a date in another form, such as "Berlin, den 3. Dezember".

All functions are pure: no database, no model and no log line. No error holds a
text of the letter or a value of the user (SECURITY §15).
"""

import re
import unicodedata
from collections.abc import Sequence
from datetime import date
from typing import Final

from app.features.letters.answer_checks import collapse_spaces, has_visible_text
from app.features.replies.constants import GermanLetterPlaceholder
from app.features.replies.exceptions import (
    LetterPlaceholderWrongError,
    LetterSenderDataMissingError,
)
from app.features.replies.german_letter import has_wrong_placeholder
from app.features.replies.schemas import (
    FilledGermanLetter,
    GermanLetterResult,
    LetterSenderTexts,
)
from app.features.replies.template_phrases import is_closing, remove_template_phrases
from app.features.users.service import LetterSender
from app.integrations.llm.answers import LlmAnswerInvalidError, LlmAnswerProblem

_PLACEHOLDER: Final = re.compile("|".join(map(re.escape, GermanLetterPlaceholder)))

# The salutation of the template ends with a comma, so the sentence goes on with a
# small letter. Only words that are never a noun and never the polite form stand
# here: "Sie", "Ihr", "Ihre" and "Ihnen" always keep their capital letter.
_FIRST_WORD_TO_MAKE_SMALL: Final = re.compile(
    "(?:Ich|Wir|Hiermit|Mit|In|Im|Am|Auf|Zu|Zum|Zur|Für|Nach|Wegen|Da|Wie|Darin"
    # "In-vitro" is a longer word too.
    r"|Leider|Vielen|Gerne|Bezugnehmend)(?![\w\-‐‑])"
)


def fill_german_letter(
    letter: GermanLetterResult, *, sender: LetterSender, calendar_day: date
) -> FilledGermanLetter:
    """Replace the placeholders of a checked letter.

    Paragraphs that the template prints itself are removed. Then the first word
    gets a small letter when it can, because the salutation ends with a comma.

    Args:
        letter: The checked letter with its placeholders.
        sender: The plain sender data from `users.service.get_letter_sender`.
        calendar_day: The current day in Berlin, from `get_berlin_calendar_day`.

    Returns:
        The texts that the template prints. They are not escaped for HTML.

    Raises:
        LetterPlaceholderWrongError: A text has a brace that is no allowed
            placeholder.
        LetterSenderDataMissingError: A value of the sender is missing.
        LlmAnswerInvalidError: The body holds only what the template prints
            itself, so its text is missing.
    """
    texts = (letter.subject, *letter.body_paragraphs, *letter.attachments)
    if any(has_wrong_placeholder(text) for text in texts):
        raise LetterPlaceholderWrongError
    sender_texts = build_letter_sender_texts(sender, calendar_day)

    body_paragraphs = _remove_printed_paragraphs(
        [_fill_placeholders(text, sender_texts) for text in letter.body_paragraphs],
        sender_texts,
    )
    if not body_paragraphs:
        raise LlmAnswerInvalidError(LlmAnswerProblem.MISSING_TEXT)
    return FilledGermanLetter(
        sender=sender_texts,
        subject=_fill_placeholders(letter.subject, sender_texts),
        body_paragraphs=(
            _make_first_word_small(body_paragraphs[0], sender_texts),
            *body_paragraphs[1:],
        ),
        attachments=tuple(
            _fill_placeholders(text, sender_texts) for text in letter.attachments
        ),
    )


def _make_first_word_small(paragraph: str, sender_texts: LetterSenderTexts) -> str:
    # A name or a street can begin like such a word: "Am Markt 5".
    if paragraph.startswith(
        (sender_texts.full_name, sender_texts.address, sender_texts.city_and_date)
    ):
        return paragraph
    if _FIRST_WORD_TO_MAKE_SMALL.match(paragraph) is None:
        return paragraph
    return paragraph[0].lower() + paragraph[1:]


def build_letter_sender_texts(
    sender: LetterSender, calendar_day: date
) -> LetterSenderTexts:
    """Build every text about the sender that a letter can show.

    Args:
        sender: The plain sender data.
        calendar_day: The current day in Berlin.

    Returns:
        The texts, each on one line.

    Raises:
        LetterSenderDataMissingError: A value is missing or has no visible sign.
    """
    first_name = _require_sender_value(sender.first_name)
    last_name = _require_sender_value(sender.last_name)
    street_line = _require_sender_value(sender.address_line)
    postal_code = _require_sender_value(sender.postal_code)
    city = _require_sender_value(sender.city)
    city_line = f"{postal_code} {city}"
    return LetterSenderTexts(
        full_name=f"{first_name} {last_name}",
        street_line=street_line,
        city_line=city_line,
        address=f"{street_line}, {city_line}",
        city_and_date=f"{city}, {calendar_day:%d.%m.%Y}",
    )


def _require_sender_value(value: str | None) -> str:
    if value is None or not has_visible_text(value):
        raise LetterSenderDataMissingError
    # A line break in the address would break the one line of the letter.
    return collapse_spaces(value)


def _fill_placeholders(text: str, sender_texts: LetterSenderTexts) -> str:
    values: dict[str, str] = {
        GermanLetterPlaceholder.SENDER_FULL_NAME: sender_texts.full_name,
        GermanLetterPlaceholder.SENDER_ADDRESS: sender_texts.address,
        GermanLetterPlaceholder.CITY_AND_DATE: sender_texts.city_and_date,
    }
    # One pass with a function: a backslash or a whole placeholder in a name
    # stays as it is.
    return _PLACEHOLDER.sub(lambda match: values[match.group()], text)


def _remove_printed_paragraphs(
    paragraphs: Sequence[str], sender_texts: LetterSenderTexts
) -> tuple[str, ...]:
    # A salutation can stand below a sender block, and a closing above it. So
    # both rules run until nothing changes.
    kept = tuple(paragraphs)
    while True:
        shorter = remove_template_phrases(_remove_sender_paragraphs(kept, sender_texts))
        if len(shorter) == len(kept):
            return kept
        kept = shorter


def _remove_sender_paragraphs(
    paragraphs: Sequence[str], sender_texts: LetterSenderTexts
) -> tuple[str, ...]:
    full_name, street_line, city_line, city_and_date = (
        _keep_letters_and_digits(text)
        for text in (
            sender_texts.full_name,
            sender_texts.street_line,
            sender_texts.city_line,
            sender_texts.city_and_date,
        )
    )
    # The address is the street line and the city line together.
    texts_without_name = [street_line, city_line, city_and_date]
    printed_texts = [full_name, *texts_without_name]

    start, end = 0, len(paragraphs)
    while start < end and _holds_only(paragraphs[start], printed_texts):
        start += 1
    while start < end and _holds_only(paragraphs[end - 1], printed_texts):
        end -= 1
    # Below "Meine neue Adresse:" the address is the message of the letter. Then
    # all the sender paragraphs at the end stay.
    if any(map(_announces_next_paragraph, paragraphs[max(start, end - 1) : -1])):
        return tuple(paragraphs[start:])

    # An address belongs to a signature only with the name or below a closing.
    # Alone below "Meine neue Adresse lautet" it is the message too.
    is_signature = any(
        not _holds_only(paragraph, texts_without_name) for paragraph in paragraphs[end:]
    ) or (end > start and is_closing([paragraphs[end - 1]]))
    if not is_signature:
        # The place and the date are no address. The template prints them.
        first_signature_line = end
        end = len(paragraphs)
        while end > first_signature_line and _holds_only(
            paragraphs[end - 1], [city_and_date]
        ):
            end -= 1
    return tuple(paragraphs[start:end])


def _announces_next_paragraph(paragraph: str) -> bool:
    # "Mit freundlichen Grüßen:" is only a closing.
    return _ends_with_colon(paragraph) and not is_closing([paragraph])


def _ends_with_colon(paragraph: str) -> bool:
    # Spaces (Z) and invisible signs (C) behind the colon do not count.
    visible_signs = [
        sign for sign in paragraph if unicodedata.category(sign)[0] not in "CZ"
    ]
    return visible_signs[-1:] == [":"]


def _keep_letters_and_digits(text: str) -> str:
    # Marks (M) belong to letters, for example in Bengali names.
    return "".join(
        sign
        for sign in unicodedata.normalize("NFC", text).casefold()
        if unicodedata.category(sign)[0] in "LMN"
    )


def _holds_only(paragraph: str, printed_texts: Sequence[str]) -> bool:
    """Tell whether a paragraph is only a row of the printed texts."""
    signs = _keep_letters_and_digits(paragraph)
    # The positions that a row of printed texts can reach. A pattern with a
    # repeated choice could need very long for a name such as "Aa Aa".
    reached = {0}
    for position in range(len(signs)):
        if position in reached:
            reached.update(
                position + len(text)
                for text in printed_texts
                if text and signs.startswith(text, position)
            )
    return bool(signs) and len(signs) in reached
