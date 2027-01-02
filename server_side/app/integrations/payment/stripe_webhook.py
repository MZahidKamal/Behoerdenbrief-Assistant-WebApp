"""Check and read the signed events of Stripe (SECURITY §14).

Only ids leave this module. The content of an event holds an address and links, so
it is thrown away. The worker reads the real state at Stripe.

The errors of the package hold the whole body and the last characters of our secret.
So they never leave this module, and they are not logged.
"""

import json
import re
from typing import TYPE_CHECKING, Final

import stripe

from app.integrations.payment.base import PaymentEvent, PaymentEventRefusedError

if TYPE_CHECKING:
    from pydantic import SecretStr

    from app.core.config import Settings

# The normal tolerance of Stripe. Each repeat of an event gets a new time and a new
# signature.
SIGNATURE_TOLERANCE_SECONDS: Final = 300

# Only these kinds change a row of ours. All of them name their customer.
PROCESSED_EVENT_TYPES: Final = frozenset(
    {
        "customer.subscription.created",
        "customer.subscription.updated",
        "customer.subscription.deleted",
        "customer.subscription.paused",
        "customer.subscription.resumed",
        "invoice.finalized",
        "invoice.updated",
        "invoice.paid",
        "invoice.payment_failed",
        "invoice.voided",
        "invoice.marked_uncollectible",
    }
)

_EVENT_ID_PATTERN: Final = re.compile(r"evt_[A-Za-z0-9_]{1,100}")
_EVENT_TYPE_PATTERN: Final = re.compile(r"[a-z0-9_.]{1,100}")
_CUSTOMER_ID_PATTERN: Final = re.compile(r"cus_[A-Za-z0-9_]{1,100}")


class StripeEventReader:
    """Reads the events that Stripe signs with our secret (`PaymentEventReader`).

    Args:
        webhook_secret: The secret of our webhook endpoint.
    """

    def __init__(self, webhook_secret: SecretStr) -> None:
        self._webhook_secret = webhook_secret

    def read_event(self, body: bytes, signature_header: str | None) -> PaymentEvent:
        """Check the signature of a request and read what it is about.

        Args:
            body: The body, byte for byte as it came.
            signature_header: The header `Stripe-Signature`.

        Returns:
            The event.

        Raises:
            PaymentEventRefusedError: The signature is missing, wrong or old, the
                event is from the live mode, or the body is not an event.
        """
        if not self._is_signed(body, signature_header):
            raise PaymentEventRefusedError("The signature is missing, wrong or old.")
        event = _parse_event(body)
        if event is None:
            raise PaymentEventRefusedError("The body is not an event of a sandbox.")
        return event

    def _is_signed(self, body: bytes, signature_header: str | None) -> bool:
        # The package cannot compare a signature with other characters.
        if signature_header is None or not signature_header.isascii():
            return False
        try:
            stripe.WebhookSignature.verify_header(
                body,
                signature_header,
                self._webhook_secret.get_secret_value(),
                SIGNATURE_TOLERANCE_SECONDS,
            )
        except stripe.SignatureVerificationError, ValueError:
            # `ValueError`: the body is not a text.
            return False
        return True


def create_payment_event_reader(settings: Settings) -> StripeEventReader | None:
    """Build the reader from the settings.

    Args:
        settings: The app settings.

    Returns:
        The reader, or `None` when no webhook secret or no key is set. Without the
        key, the worker could not read the state at Stripe.
    """
    if settings.stripe_webhook_secret is None or settings.stripe_secret_key is None:
        return None
    return StripeEventReader(settings.stripe_webhook_secret)


def _parse_event(body: bytes) -> PaymentEvent | None:
    try:
        event = json.loads(body)
    except ValueError:
        return None
    if not isinstance(event, dict) or event.get("object") != "event":
        return None
    # An event without this value is refused too.
    if event.get("livemode") is not False:
        return None
    event_id = _check_text(event.get("id"), _EVENT_ID_PATTERN)
    event_type = _check_text(event.get("type"), _EVENT_TYPE_PATTERN)
    if event_id is None or event_type is None:
        return None
    return PaymentEvent(
        event_id=event_id,
        event_type=event_type,
        customer_id=(
            _read_customer_id(event) if event_type in PROCESSED_EVENT_TYPES else None
        ),
    )


def _read_customer_id(event: dict[str, object]) -> str | None:
    data = event.get("data")
    changed_object = data.get("object") if isinstance(data, dict) else None
    if not isinstance(changed_object, dict):
        return None
    return _check_text(changed_object.get("customer"), _CUSTOMER_ID_PATTERN)


def _check_text(value: object, pattern: re.Pattern[str]) -> str | None:
    if isinstance(value, str) and pattern.fullmatch(value) is not None:
        return value
    return None
