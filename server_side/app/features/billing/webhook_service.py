"""Take an event of Stripe and give its work to the worker (ARCHITECTURE §7.6).

The route must answer fast, and it changes nothing itself. So an event only counts as
done when the worker has saved its change. A lost task is no problem: the hourly
repair does the same work without an event.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Final

from starlette.requests import ClientDisconnect

from app.core.background_task_sender import (
    BackgroundTaskNotSentError,
    BackgroundTaskSender,
)
from app.features.billing.constants import PROCESS_STRIPE_EVENT_TASK_NAME
from app.features.billing.exceptions import (
    InvalidStripeSignatureError,
    PaymentsUnavailableError,
)
from app.integrations.payment.base import (
    PaymentEventReader,
    PaymentEventRefusedError,
)

logger = logging.getLogger(__name__)

# An event has a few kilobytes. An invoice with many lines can have more.
MAXIMUM_WEBHOOK_BODY_BYTES: Final = 256 * 1024

# Stripe sends the body at once. A slow client must not hold the connection.
WEBHOOK_BODY_WAIT_SECONDS: Final = 10.0


async def take_event(
    body_parts: AsyncIterator[bytes],
    signature_header: str | None,
    content_length_header: str | None,
    *,
    event_reader: PaymentEventReader,
    task_sender: BackgroundTaskSender,
) -> None:
    """Check one request of Stripe and send its work to the worker.

    Args:
        body_parts: The raw body, part by part.
        signature_header: The header `Stripe-Signature`.
        content_length_header: The header `Content-Length`. It can lie, so the bytes
            are counted too.
        event_reader: Checks the signature.
        task_sender: Puts the work into the queue.

    Raises:
        InvalidStripeSignatureError: The request is not a fresh event for us.
        PaymentsUnavailableError: The queue cannot be reached. Stripe then sends the
            event again.
    """
    # Then nothing of the body is read.
    if signature_header is None or _is_declared_too_large(content_length_header):
        raise InvalidStripeSignatureError
    body = await _read_body(body_parts)
    try:
        event = event_reader.read_event(body, signature_header)
    except PaymentEventRefusedError as error:
        # Our own text only. Anybody can send such a request, so it is no error.
        logger.info("An event was refused", extra={"refusal_reason": str(error)})
        raise InvalidStripeSignatureError from None

    if event.customer_id is None:
        # We do not need this kind of event.
        return
    try:
        await task_sender.send_task_with_provider_ids(
            PROCESS_STRIPE_EVENT_TASK_NAME,
            (event.event_id, event.event_type, event.customer_id),
        )
    except BackgroundTaskNotSentError:
        logger.warning(
            "An event could not be given to the worker",
            extra={"provider_ids": [event.event_id]},
        )
        raise PaymentsUnavailableError from None


def _is_declared_too_large(content_length_header: str | None) -> bool:
    if content_length_header is None or not content_length_header.isdecimal():
        return False
    # A number with very many digits would take long to read.
    return int(content_length_header[:20]) > MAXIMUM_WEBHOOK_BODY_BYTES


async def _read_body(body_parts: AsyncIterator[bytes]) -> bytes:
    body = bytearray()
    try:
        async with asyncio.timeout(WEBHOOK_BODY_WAIT_SECONDS):
            async for part in body_parts:
                body += part
                if len(body) > MAXIMUM_WEBHOOK_BODY_BYTES:
                    raise InvalidStripeSignatureError
    except TimeoutError, ClientDisconnect:
        raise InvalidStripeSignatureError from None
    return bytes(body)
