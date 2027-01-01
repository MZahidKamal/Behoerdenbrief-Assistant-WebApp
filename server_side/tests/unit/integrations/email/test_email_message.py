"""Unit tests: the rules for one email, its address check and the fake sender."""

import base64
import dataclasses
from datetime import timedelta

import allure
import pytest

from app.integrations.email.addresses import is_single_email_address
from app.integrations.email.base import (
    MAXIMUM_ATTACHMENT_BASE64_LENGTH,
    MAXIMUM_SUBJECT_LENGTH,
    MAXIMUM_TEXT_LENGTH,
    EmailAttachmentTooLargeError,
    EmailMessage,
    EmailNotAllowedError,
    EmailOutcome,
    EmailResult,
    EmailSender,
    PdfAttachment,
    check_email_message,
    get_base64_length,
)
from app.integrations.email.fake import FakeEmailSender

pytestmark = [allure.feature("server"), allure.story("ARCHITECTURE §8")]

RECIPIENT = "invented-reader@example.com"
MESSAGE = EmailMessage(
    recipient_address=RECIPIENT,
    subject="Invented subject",
    text="Invented text.",
    attachment=PdfAttachment("invented-file.pdf", b"%PDF-1.7 invented"),
    repeat_key="invented-work-1",
)

# The largest PDF that still fits: every 3 bytes become 4 characters.
LARGEST_PDF_SIZE = MAXIMUM_ATTACHMENT_BASE64_LENGTH // 4 * 3


def _build_pdf(size: int) -> PdfAttachment:
    return PdfAttachment("invented-file.pdf", b"%PDF-".ljust(size, b"x"))


@pytest.mark.parametrize(
    "address",
    [RECIPIENT, "a@b.de", "first.last+tag@sub.example.com", "name@bücher.example"],
)
def test_one_plain_address_is_allowed(address: str) -> None:
    assert is_single_email_address(address)


@pytest.mark.parametrize(
    "address",
    [
        "",
        "no-at-sign.example.com",
        "@example.com",
        "name@",
        "name@localhost",
        "first@example.com,second@example.com",
        "first@example.com;second@example.com",
        "first@example.com second@example.com",
        "first@second@example.com",
        "Name <name@example.com>",
        "name@example.com\nBcc: other@example.com",
        "name@example.com\x00",
        " name@example.com",
        f"{'a' * 243}@example.com",
    ],
)
def test_everything_else_is_no_single_address(address: str) -> None:
    assert not is_single_email_address(address)


def test_address_of_exactly_the_longest_length_is_allowed() -> None:
    assert is_single_email_address(f"{'a' * 242}@example.com")


def test_a_complete_email_passes_the_check() -> None:
    check_email_message(MESSAGE)


def test_bengali_with_joiners_is_allowed_in_the_subject() -> None:
    subject = "আপনার ট্রায়াল\u200d শেষ\u200c হচ্ছে"

    check_email_message(dataclasses.replace(MESSAGE, subject=subject))


@pytest.mark.parametrize(
    "change",
    [
        {"subject": ""},
        {"subject": "  "},
        {"subject": "a" * (MAXIMUM_SUBJECT_LENGTH + 1)},
        {"subject": "First line\r\nBcc: other@example.com"},
        {"text": " \n"},
        {"text": "a" * (MAXIMUM_TEXT_LENGTH + 1)},
        {"repeat_key": ""},
        {"repeat_key": "With Space"},
        {"repeat_key": "a" * 101},
        {"attachment": PdfAttachment("invented-file.exe", b"%PDF-1.7")},
        {"attachment": PdfAttachment("../invented.pdf", b"%PDF-1.7")},
        {"attachment": PdfAttachment("Erika Müller.pdf", b"%PDF-1.7")},
        {"attachment": PdfAttachment("invented-file.pdf", b"PK\x03\x04")},
        {"attachment": PdfAttachment("invented-file.pdf", b"")},
    ],
)
def test_our_own_mistakes_raise_an_error(change: dict[str, object]) -> None:
    message = dataclasses.replace(MESSAGE, **change)  # type: ignore[arg-type]  # mixed

    with pytest.raises(EmailNotAllowedError) as caught:
        check_email_message(message)

    assert "other@example.com" not in str(caught.value)


def test_longest_subject_and_text_are_allowed() -> None:
    check_email_message(
        dataclasses.replace(
            MESSAGE,
            subject="a" * MAXIMUM_SUBJECT_LENGTH,
            text="a" * MAXIMUM_TEXT_LENGTH,
        )
    )


@pytest.mark.parametrize("byte_count", [0, 1, 2, 3, 4, 5, 6, 1000])
def test_base64_length_is_the_real_one(byte_count: int) -> None:
    assert get_base64_length(byte_count) == len(base64.b64encode(b"x" * byte_count))


def test_attachment_just_inside_the_limit_is_allowed() -> None:
    attachment = _build_pdf(LARGEST_PDF_SIZE)

    check_email_message(dataclasses.replace(MESSAGE, attachment=attachment))

    # The whole limit is used, and it is below the 15 MB of Mailjet.
    used_length = len(base64.b64encode(attachment.content))
    assert used_length == MAXIMUM_ATTACHMENT_BASE64_LENGTH < 15_000_000


def test_attachment_just_outside_the_limit_is_refused() -> None:
    attachment = _build_pdf(LARGEST_PDF_SIZE + 1)

    with pytest.raises(EmailAttachmentTooLargeError):
        check_email_message(dataclasses.replace(MESSAGE, attachment=attachment))


def test_nothing_of_an_email_is_shown_when_printed() -> None:
    assert repr(MESSAGE) == "EmailMessage()"
    assert repr(MESSAGE.attachment) == "PdfAttachment()"


async def test_fake_records_the_email_and_accepts_it() -> None:
    sender = FakeEmailSender()

    result = await sender.send_email(MESSAGE)

    assert isinstance(sender, EmailSender)
    assert result == EmailResult(outcome=EmailOutcome.ACCEPTED)
    assert sender.sent_messages == [MESSAGE]


async def test_fake_gives_the_chosen_result_for_one_address() -> None:
    sender = FakeEmailSender()
    chosen_result = EmailResult(
        outcome=EmailOutcome.TEMPORARY_PROBLEM, retry_after=timedelta(minutes=5)
    )
    sender.results_by_recipient_address[RECIPIENT] = chosen_result

    first = await sender.send_email(MESSAGE)
    second = await sender.send_email(
        dataclasses.replace(MESSAGE, recipient_address="other@example.com")
    )

    assert first == chosen_result
    assert second.outcome == EmailOutcome.ACCEPTED


async def test_fake_has_the_same_rules_as_the_real_sender() -> None:
    sender = FakeEmailSender()

    with pytest.raises(EmailNotAllowedError):
        await sender.send_email(dataclasses.replace(MESSAGE, subject=""))
    result = await sender.send_email(
        dataclasses.replace(MESSAGE, recipient_address="no-address")
    )

    assert result.outcome == EmailOutcome.EMAIL_REFUSED
    assert sender.sent_messages == []
