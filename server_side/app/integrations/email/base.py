"""The interface for sending emails (ARCHITECTURE §8).

Services never call Mailjet directly. They use `EmailSender`. The real adapter
(`mailjet.py`) and the fake for tests (`fake.py`) both have its method.

What happens with an email is a result, never an error, so one broken address
cannot stop the emails to the others. Only a mistake of our own code is an
error.
"""

import re
from dataclasses import dataclass, field
from datetime import timedelta
from enum import StrEnum
from typing import Final, Protocol, runtime_checkable

MAXIMUM_SUBJECT_LENGTH: Final = 255
MAXIMUM_TEXT_LENGTH: Final = 50_000

# Mailjet allows 15 MB for the whole request, and a file grows by a third in
# Base64. So we count the grown size and leave room for the text.
MAXIMUM_ATTACHMENT_BASE64_LENGTH: Final = 14_000_000

_PDF_START: Final = b"%PDF-"
_PDF_FILE_NAME_PATTERN: Final = re.compile(r"[A-Za-z0-9_-]{1,100}\.pdf")
_REPEAT_KEY_PATTERN: Final = re.compile(r"[a-z0-9-]{1,100}")


class EmailOutcome(StrEnum):
    """What happened with one email."""

    # The provider has taken the email. It says nothing about the inbox.
    ACCEPTED = "accepted"
    # The same email can work later. After a time limit nobody knows whether
    # the email went out, so the next try can be a second email.
    TEMPORARY_PROBLEM = "temporary_problem"
    # Only this email is refused, and it would be refused again.
    EMAIL_REFUSED = "email_refused"
    # Our account, our key, our sender address or our request is refused. Every
    # other email would be refused too.
    ACCOUNT_REFUSED = "account_refused"


@dataclass(frozen=True)
class PdfAttachment:
    """The one file of an email.

    Attributes:
        file_name: The name that the reader sees. Our code chooses it: only
            ASCII letters, digits, `_` and `-`, then `.pdf`.
        content: The PDF. Never shown when printed.
    """

    file_name: str = field(repr=False)
    content: bytes = field(repr=False)


@dataclass(frozen=True, kw_only=True)
class EmailMessage:
    """One email to one person. No value is shown when printed.

    Attributes:
        recipient_address: Exactly one address, without a name.
        subject: One line of text.
        text: The content as plain text. There is no HTML.
        attachment: A PDF, or `None`.
        repeat_key: A fixed name for this piece of work, or `None`. When the
            same email is sent again with the same key, the provider can leave
            out the second one (RULES §4.4). It holds no personal data.
    """

    recipient_address: str = field(repr=False)
    subject: str = field(repr=False)
    text: str = field(repr=False)
    attachment: PdfAttachment | None = field(default=None, repr=False)
    repeat_key: str | None = field(default=None, repr=False)


@dataclass(frozen=True, kw_only=True)
class EmailResult:
    """The result of one email.

    Attributes:
        outcome: What happened.
        retry_after: Only for a temporary problem: how long the provider asks
            us to wait. `None` when it says nothing sensible.
        error_code: The short code of the provider, for a log line. Never the
            text of the error, because it can repeat a value.
        is_account_limit_reached: Only for a temporary problem: our account
            has sent too much. Every other email would get the same answer now.
    """

    outcome: EmailOutcome
    retry_after: timedelta | None = None
    error_code: str | None = None
    is_account_limit_reached: bool = False


class EmailNotAllowedError(ValueError):
    """Our own code built a wrong email. The message never shows a value."""


class EmailAttachmentTooLargeError(EmailNotAllowedError):
    """The PDF is larger than `MAXIMUM_ATTACHMENT_BASE64_LENGTH` in Base64."""


@runtime_checkable
class EmailSender(Protocol):
    """What the backend needs for sending emails."""

    async def send_email(self, message: EmailMessage) -> EmailResult:
        """Send one email to one person.

        After a time limit nobody knows whether the email went out. The result
        is then a temporary problem, and the next try can be a second email. A
        `repeat_key` makes this less likely.

        Args:
            message: The email.

        Returns:
            The result.

        Raises:
            EmailNotAllowedError: The subject, the text, the attachment or the
                repeat key breaks a rule. This is a mistake of our code.
        """
        ...


def check_email_message(message: EmailMessage) -> None:
    """Check everything that our own code chooses. It does not check the address.

    Args:
        message: The email.

    Raises:
        EmailAttachmentTooLargeError: The attachment is too large.
        EmailNotAllowedError: Another rule is broken.
    """
    subject = message.subject
    # A line break could start a new header of the email. `isprintable` refuses
    # it together with every other control character.
    if (
        not subject.strip()
        or len(subject) > MAXIMUM_SUBJECT_LENGTH
        or not _is_printable_line(subject)
    ):
        raise EmailNotAllowedError("The subject of an email is not allowed.")
    if not message.text.strip() or len(message.text) > MAXIMUM_TEXT_LENGTH:
        raise EmailNotAllowedError("The text of an email is empty or too long.")
    if (
        message.repeat_key is not None
        and _REPEAT_KEY_PATTERN.fullmatch(message.repeat_key) is None
    ):
        raise EmailNotAllowedError("The repeat key of an email is not allowed.")
    if message.attachment is not None:
        _check_attachment(message.attachment)


def get_base64_length(byte_count: int) -> int:
    """Tell how long a file is after Base64.

    Args:
        byte_count: The size of the file.

    Returns:
        The number of characters. Each 3 bytes become 4 characters.
    """
    return (byte_count + 2) // 3 * 4


def _check_attachment(attachment: PdfAttachment) -> None:
    if _PDF_FILE_NAME_PATTERN.fullmatch(attachment.file_name) is None:
        raise EmailNotAllowedError("The file name of an attachment is not allowed.")
    if not attachment.content.startswith(_PDF_START):
        raise EmailNotAllowedError("The attachment of an email is not a PDF.")
    if get_base64_length(len(attachment.content)) > MAXIMUM_ATTACHMENT_BASE64_LENGTH:
        raise EmailAttachmentTooLargeError("The attachment of an email is too large.")


def _is_printable_line(text: str) -> bool:
    # Bengali needs the two joiners U+200C and U+200D, but they do not count as
    # printable.
    return text.replace("\u200c", "").replace("\u200d", "").isprintable()
