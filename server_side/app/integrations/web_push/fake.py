"""A fake push service in memory, for tests (ARCHITECTURE §8).

It sends nothing. It keeps every message, so a test can read them, and a test
can choose the result for one address.
"""

from dataclasses import dataclass
from datetime import timedelta

from app.integrations.web_push.base import (
    PushMessage,
    PushOutcome,
    PushResult,
    PushSubscriptionTarget,
    PushUrgency,
)
from app.integrations.web_push.message_encryption import build_padded_message


@dataclass(frozen=True)
class SentPushMessage:
    """One call of `send_message`."""

    target: PushSubscriptionTarget
    message: PushMessage
    time_to_live: timedelta
    urgency: PushUrgency


class FakeWebPushSender:
    """An in-memory stand-in for `WebPushSender`.

    Attributes:
        sent_messages: Every call, in order, also the ones that did not work.
        results_by_endpoint_url: The result for an address. Every other address
            gives `ACCEPTED`.
    """

    def __init__(self) -> None:
        self.sent_messages: list[SentPushMessage] = []
        self.results_by_endpoint_url: dict[str, PushResult] = {}

    async def send_message(
        self,
        target: PushSubscriptionTarget,
        message: PushMessage,
        *,
        time_to_live: timedelta,
        urgency: PushUrgency,
    ) -> PushResult:
        """Keep the message and return the chosen result.

        Args:
            target: The browser that would get the message.
            message: What the browser would show.
            time_to_live: How long the message would wait.
            urgency: How soon the device would get it.

        Returns:
            The result for this address, or `ACCEPTED`.

        Raises:
            PushMessageTooLongError: The message is too long, as in the real
                adapter.
        """
        build_padded_message(message)
        self.sent_messages.append(
            SentPushMessage(target, message, time_to_live, urgency)
        )
        return self.results_by_endpoint_url.get(
            target.endpoint_url, PushResult(PushOutcome.ACCEPTED)
        )
