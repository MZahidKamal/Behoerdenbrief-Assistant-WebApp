"""The interface to the push services of the browsers (ARCHITECTURE §7.5).

Services never call a push service directly. They use `WebPushSender`. The real
adapter (`vapid_web_push.py`) and the fake for tests (`fake.py`) both have its
method (ARCHITECTURE §8, RULES §4.1).

A problem of one subscription is a result, never an error, so one broken
subscription cannot stop the messages to the others.
"""

from dataclasses import dataclass, field
from datetime import timedelta
from enum import StrEnum
from typing import Protocol, runtime_checkable


class PushUrgency(StrEnum):
    """How soon a phone with a low battery gets the message (RFC 8030)."""

    VERY_LOW = "very-low"
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


class PushOutcome(StrEnum):
    """What happened with one message."""

    # The push service has taken the message. It says nothing about the phone.
    ACCEPTED = "accepted"
    # The browser has ended the subscription. The caller deletes it, and only
    # after this outcome.
    SUBSCRIPTION_GONE = "subscription_gone"
    # The same message can work later.
    TEMPORARY_PROBLEM = "temporary_problem"
    # The same message would be refused again. The subscription stays, because
    # the reason can be a mistake of our server.
    REFUSED = "refused"


@dataclass(frozen=True)
class PushSubscriptionTarget:
    """Where one message goes: one browser on one device.

    Attributes:
        endpoint_url: The address of the push service for this browser. It is as
            good as a password, so it is never shown when printed.
        public_key: The key of the browser as base64url. The message is
            encrypted for it. Never shown when printed.
        authentication_secret: The second secret of the browser as base64url.
            Never shown when printed.
    """

    endpoint_url: str = field(repr=False)
    public_key: str = field(repr=False)
    authentication_secret: str = field(repr=False)


@dataclass(frozen=True)
class PushMessage:
    """What the service worker of the web app shows.

    Attributes:
        title: The title. Never shown when printed, like the other two.
        body: The text. It should name no authority and no content of a letter:
            it is visible on a locked phone.
        url: The path in the web app that a click opens, for example
            `/letters`.
    """

    title: str = field(repr=False)
    body: str = field(repr=False)
    url: str = field(repr=False)


@dataclass(frozen=True)
class PushResult:
    """The result of one message.

    Attributes:
        outcome: What happened.
        retry_after: Only for a temporary problem: how long the push service
            asks us to wait. `None` when it says nothing sensible.
    """

    outcome: PushOutcome
    retry_after: timedelta | None = None


class PushMessageTooLongError(ValueError):
    """The message does not fit into the fixed length. It never shows the text."""


@runtime_checkable
class WebPushSender(Protocol):
    """What the backend needs from the push services."""

    async def send_message(
        self,
        target: PushSubscriptionTarget,
        message: PushMessage,
        *,
        time_to_live: timedelta,
        urgency: PushUrgency,
    ) -> PushResult:
        """Encrypt one message and give it to the push service of the browser.

        Args:
            target: The browser that gets the message.
            message: What the browser shows.
            time_to_live: How long the push service keeps the message while the
                device is off. From 0 to 28 days.
            urgency: How soon the device should get it.

        Returns:
            The result. The caller deletes the subscription only after
            `SUBSCRIPTION_GONE`.

        Raises:
            PushMessageTooLongError: The message is too long.
            ValueError: The time to live is not allowed.
        """
        ...
