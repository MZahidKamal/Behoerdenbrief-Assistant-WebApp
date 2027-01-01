"""A fake email service in memory, for tests (ARCHITECTURE §8).

It sends nothing. It records what would have been sent, and a test can choose
the result for one address.
"""

from app.integrations.email.addresses import is_single_email_address
from app.integrations.email.base import (
    EmailMessage,
    EmailOutcome,
    EmailResult,
    check_email_message,
)


class FakeEmailSender:
    """An in-memory stand-in for `EmailSender`.

    Attributes:
        sent_messages: Every email that reached the service, in order, also the
            ones that it did not accept.
        results_by_recipient_address: The result for an address. Every other
            address gives `ACCEPTED`.
    """

    def __init__(self) -> None:
        self.sent_messages: list[EmailMessage] = []
        self.results_by_recipient_address: dict[str, EmailResult] = {}

    async def send_email(self, message: EmailMessage) -> EmailResult:
        """Record the email and return the chosen result.

        Args:
            message: The email.

        Returns:
            The result for this address, or `ACCEPTED`. A text that is not one
            address is refused and not recorded, as in the real adapter.

        Raises:
            EmailNotAllowedError: The email breaks a rule, as in the real
                adapter.
        """
        check_email_message(message)
        if not is_single_email_address(message.recipient_address):
            return EmailResult(outcome=EmailOutcome.EMAIL_REFUSED)
        self.sent_messages.append(message)
        return self.results_by_recipient_address.get(
            message.recipient_address, EmailResult(outcome=EmailOutcome.ACCEPTED)
        )
