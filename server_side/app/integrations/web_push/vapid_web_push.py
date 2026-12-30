"""The real adapter for Web Push: encrypt, sign and send (RFC 8030, 8291, 8292).

The address of every request comes from a user. So each one is checked again
directly before the request (`push_service_address.py`), no redirect is
followed, no proxy of the environment is used, and the whole request has one
short time limit. The body of an answer is never read.

No log line holds the address, a key, the token or a text of the message, only
the outcome with the status or the kind of the error (SECURITY §15).
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING, Final

import httpx

from app.integrations.web_push.base import (
    PushMessage,
    PushOutcome,
    PushResult,
    PushSubscriptionTarget,
    PushUrgency,
)
from app.integrations.web_push.message_encryption import (
    build_padded_message,
    encrypt_for_browser,
)
from app.integrations.web_push.push_service_address import get_push_service_origin
from app.integrations.web_push.vapid import VapidKeys

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.core.date_and_time import Clock

logger = logging.getLogger(__name__)

WEB_PUSH_USER_AGENT: Final = "Behoerdenbrief-Assistant"

# For the whole request, from the DNS question to the headers of the answer.
PUSH_REQUEST_TIMEOUT_SECONDS: Final = 10.0

# No service keeps a message longer than four weeks.
MAXIMUM_TIME_TO_LIVE: Final = timedelta(days=28)

# A longer wait is not sensible: the reminder would be too late anyway.
MAXIMUM_RETRY_AFTER: Final = timedelta(days=1)
_MAXIMUM_RETRY_AFTER_TEXT_LENGTH: Final = 40

# A broken address or key of one user. It is only a result, so it can never stop
# the messages to other users. `ValueError` includes our two own errors and the
# `UnicodeError` of a broken host name. `InvalidURL` is no `httpx.HTTPError`.
_ERRORS_OF_ONE_SUBSCRIPTION: Final = (ValueError, httpx.InvalidURL)


async def _drop_redirect_address(response: httpx.Response) -> None:
    # httpx reads the address of a redirect also when it does not follow it, and
    # a broken one would raise an error.
    response.headers.pop("Location", None)


class VapidWebPushSender:
    """Sends messages to the push services of the browsers.

    Args:
        vapid_keys: The key pair of our server.
        clock: Tells "now" for the tokens and for a `Retry-After` date.
        http_transport: Only for tests: a fake transport. `None` means the real
            network.
        get_origin: Checks an address and returns its origin. Only tests with a
            local server pass another function.
    """

    def __init__(
        self,
        vapid_keys: VapidKeys,
        clock: Clock,
        http_transport: httpx.AsyncBaseTransport | None = None,
        get_origin: Callable[[str], str] = get_push_service_origin,
    ) -> None:
        self._vapid_keys = vapid_keys
        self._clock = clock
        self._http_transport = http_transport
        self._get_origin = get_origin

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
        # Our own mistakes are errors. They would fail for every subscription.
        if not timedelta(0) <= time_to_live <= MAXIMUM_TIME_TO_LIVE:
            raise ValueError("The time to live must be from 0 to 28 days.")
        padded_message = build_padded_message(message)

        # A broken row of one user is only a result.
        try:
            origin = self._get_origin(target.endpoint_url)
            encrypted_body = encrypt_for_browser(padded_message, target)
        except _ERRORS_OF_ONE_SUBSCRIPTION as error:
            return _report(PushOutcome.REFUSED, {"error_type": type(error).__name__})

        now = self._clock.now()
        headers = {
            "Authorization": self._vapid_keys.create_authorization_header(origin, now),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(int(time_to_live.total_seconds())),
            "Urgency": urgency.value,
            "User-Agent": WEB_PUSH_USER_AGENT,
            "Connection": "close",
        }
        try:
            # The constant is read here, at call time, so a test can lower it.
            async with asyncio.timeout(PUSH_REQUEST_TIMEOUT_SECONDS):
                status_code, retry_after_text = await self._post(
                    target.endpoint_url, headers, encrypted_body
                )
        except (httpx.HTTPError, TimeoutError) as error:
            return _report(
                PushOutcome.TEMPORARY_PROBLEM, {"error_type": type(error).__name__}
            )
        except _ERRORS_OF_ONE_SUBSCRIPTION as error:
            # The HTTP client cannot read an address that the check let through.
            return _report(PushOutcome.REFUSED, {"error_type": type(error).__name__})

        outcome = _get_outcome(status_code)
        return _report(
            outcome,
            {"status_code": status_code},
            retry_after=(
                _read_retry_after(retry_after_text, now)
                if outcome == PushOutcome.TEMPORARY_PROBLEM
                else None
            ),
        )

    async def _post(
        self, endpoint_url: str, headers: dict[str, str], body: bytes
    ) -> tuple[int, str]:
        async with (
            httpx.AsyncClient(
                transport=self._http_transport,
                timeout=PUSH_REQUEST_TIMEOUT_SECONDS,
                # A proxy would see the address, and it would be a way around
                # the check of the host.
                trust_env=False,
                follow_redirects=False,
                event_hooks={"response": [_drop_redirect_address]},
            ) as client,
            client.stream(
                "POST", endpoint_url, headers=headers, content=body
            ) as response,
        ):
            # Only the status and one header. The end of the block closes the
            # connection, so an endless body costs nothing.
            return response.status_code, response.headers.get("Retry-After", "")


def create_web_push_sender(
    settings: Settings, clock: Clock
) -> VapidWebPushSender | None:
    """Build the sender from the settings.

    Args:
        settings: The app settings.
        clock: The clock of the app or of the worker.

    Returns:
        The sender, or `None` when push is off because no keys are set.
    """
    vapid_keys = VapidKeys.from_settings(settings)
    return None if vapid_keys is None else VapidWebPushSender(vapid_keys, clock)


def _get_outcome(status_code: int) -> PushOutcome:
    if 200 <= status_code <= 299:
        return PushOutcome.ACCEPTED
    if status_code in (httpx.codes.NOT_FOUND, httpx.codes.GONE):
        return PushOutcome.SUBSCRIPTION_GONE
    if status_code == httpx.codes.TOO_MANY_REQUESTS or 500 <= status_code <= 599:
        return PushOutcome.TEMPORARY_PROBLEM
    return PushOutcome.REFUSED


def _read_retry_after(text: str, now: datetime) -> timedelta | None:
    # The header is a number of seconds or a date (RFC 9110). A wrong value, a
    # past date and a wait of more than one day count as no value.
    if len(text) > _MAXIMUM_RETRY_AFTER_TEXT_LENGTH:
        return None
    if text.isascii() and text.isdigit():
        seconds = int(text)
        if seconds > MAXIMUM_RETRY_AFTER.total_seconds():
            return None
        retry_after = timedelta(seconds=seconds)
    else:
        try:
            retry_at = parsedate_to_datetime(text)
        except ValueError:
            return None
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        retry_after = retry_at - now
    return retry_after if timedelta(0) < retry_after <= MAXIMUM_RETRY_AFTER else None


def _report(
    outcome: PushOutcome,
    cause: dict[str, str | int],
    retry_after: timedelta | None = None,
) -> PushResult:
    # Only these fields: never the address, a key, the token or the message. An
    # ended subscription is normal; the other two need a look.
    if outcome == PushOutcome.SUBSCRIPTION_GONE:
        logger.info(
            "A push subscription has ended.", extra={"outcome": outcome.value, **cause}
        )
    elif outcome != PushOutcome.ACCEPTED:
        logger.warning(
            "A push message was not accepted.",
            extra={"outcome": outcome.value, **cause},
        )
    return PushResult(outcome, retry_after)
