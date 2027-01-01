"""The address of the subscription page of our web app."""

from typing import Final

from pydantic import HttpUrl

SUBSCRIPTION_PAGE_PATH: Final = "/subscription"


def build_subscription_page_url(frontend_base_url: HttpUrl) -> str:
    """Build the address of the page where a user sees the plan.

    The emails link to it, and Stripe sends the user back to it. It carries no
    result of a payment: only the webhook changes a subscription.

    Args:
        frontend_base_url: The address of the web app, from the settings.

    Returns:
        The address, without a query.
    """
    return f"{str(frontend_base_url).rstrip('/')}{SUBSCRIPTION_PAGE_PATH}"
