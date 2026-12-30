"""Invented push subscriptions for tests: rows of the database and request bodies."""

from uuid import UUID

from app.features.notifications.models import PushSubscription
from app.integrations.web_push.base import PushSubscriptionTarget
from tests.support.web_push_browser import BrowserSubscription

ENDPOINT_URL_START = "https://updates.push.services.mozilla.com/wpush/v2/"


def build_browser_target(name: str) -> PushSubscriptionTarget:
    """Give the values of a new invented browser.

    Args:
        name: Letters and digits. The same name gives the same address, but
            always new keys.

    Returns:
        The address and the two keys.
    """
    return BrowserSubscription().build_target(f"{ENDPOINT_URL_START}{name}")


def build_push_subscription(
    user_id: UUID, target: PushSubscriptionTarget, **values: object
) -> PushSubscription:
    """Build a row that is not saved yet.

    Args:
        user_id: The owner.
        target: The address and the keys, from `build_browser_target`.
        values: Other columns, or other values for the same columns.

    Returns:
        The row.
    """
    columns: dict[str, object] = {
        "user_id": user_id,
        "endpoint_url": target.endpoint_url,
        "public_key": target.public_key,
        "authentication_secret": target.authentication_secret,
        "device_description": "Firefox on Android",
    }
    return PushSubscription(**(columns | values))


def build_subscription_body(
    target: PushSubscriptionTarget, **values: object
) -> dict[str, object]:
    """Build the body of `POST /api/v1/me/push-subscriptions`.

    Args:
        target: The address and the keys, from `build_browser_target`.
        values: Other fields, or other values for the same fields.

    Returns:
        The body.
    """
    body: dict[str, object] = {
        "endpoint_url": target.endpoint_url,
        "public_key": target.public_key,
        "authentication_secret": target.authentication_secret,
        "device_description": "Firefox on Android",
    }
    return body | values
