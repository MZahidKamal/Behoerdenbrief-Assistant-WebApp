"""Signed events of Stripe, built by hand (MEMORY D-178).

The signature is made here with the public rule of Stripe and not with its package. So
a mistake in our use of the package shows up.
"""

import hashlib
import hmac
import json
import time

# Built from two parts, so no scanner takes it for a real secret.
WEBHOOK_SECRET = "whsec_" + "inventedWebhookSecret0123"
CUSTOMER_ID = "cus_invented1"

# Values that must never reach a log line, a queue or a report.
PRIVATE_TEXTS = (
    "private-person@example.test",
    "Erika Privat",
    "https://invoice.stripe.com/i/private-link",
)


def build_event_body(
    event_id: str = "evt_invented1",
    event_type: str = "customer.subscription.updated",
    **changes: object,
) -> bytes:
    """Build the body of an event, as Stripe sends it.

    Args:
        event_id: The id of the event.
        event_type: The kind of the event.
        **changes: Other values of the event. `customer` changes the customer of the
            object inside.

    Returns:
        The raw body.
    """
    customer = changes.pop("customer", CUSTOMER_ID)
    event = {
        "id": event_id,
        "object": "event",
        "api_version": "2026-12-16.endive",
        "created": 1_800_000_000,
        "data": {
            "object": {
                "id": "sub_invented1",
                "object": "subscription",
                "customer": customer,
                "status": "active",
                "customer_email": PRIVATE_TEXTS[0],
                "customer_name": PRIVATE_TEXTS[1],
                "hosted_invoice_url": PRIVATE_TEXTS[2],
            }
        },
        "livemode": False,
        "pending_webhooks": 1,
        "request": {"id": None, "idempotency_key": None},
        "type": event_type,
        **changes,
    }
    return json.dumps(event, indent=2).encode()


def sign_event(
    body: bytes, secret: str = WEBHOOK_SECRET, *, age_seconds: int = 0
) -> str:
    """Build the header `Stripe-Signature` for a body.

    Args:
        body: The raw body.
        secret: The secret of the endpoint.
        age_seconds: How long ago the signature was made.

    Returns:
        The value of the header.
    """
    signed_at = int(time.time()) - age_seconds
    signature = hmac.new(
        secret.encode(), f"{signed_at}.".encode() + body, hashlib.sha256
    ).hexdigest()
    return f"t={signed_at},v1={signature}"
