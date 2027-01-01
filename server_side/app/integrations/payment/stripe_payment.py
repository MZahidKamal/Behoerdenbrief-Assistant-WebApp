"""The real adapter for payments: the API v1 of Stripe.

One client object holds the key, so there is no global key. The version of the API
is fixed here, so a new version of the package cannot change an answer silently.

The errors of the package hold texts of Stripe, and such a text can repeat an
address or a part of the key. So they never leave this module. A log line holds
only the kind of the problem, the HTTP status, a checked code and the id of the
request (SECURITY §14, §15).
"""

import logging
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Final
from urllib.parse import urlsplit
from uuid import UUID

import stripe
from stripe import _util as stripe_package_logging

from app.integrations.payment.base import (
    CheckoutSession,
    CheckoutSessionStatus,
    NewCheckoutSession,
    PaymentAccountRefusedError,
    PaymentObjectNotFoundError,
    PaymentProviderError,
    PaymentProviderUnavailableError,
    PaymentRequestConflictError,
    PaymentRequestRefusedError,
    ProviderPrice,
    RunningSubscription,
)
from app.integrations.payment.stripe_http_client import StripeHttpClient

if TYPE_CHECKING:
    import httpx
    from pydantic import SecretStr

    from app.core.config import Settings

logger = logging.getLogger(__name__)

# The version that the types of stripe 17.2.0 describe. Change both together.
STRIPE_API_VERSION: Final = "2026-12-16.endive"

CHECKOUT_LINK_HOST: Final = "checkout.stripe.com"
PORTAL_LINK_HOST: Final = "billing.stripe.com"

# Only for a call with an idempotency key. Two clicks at once give a `409` for the
# second one, and the second try then gets the answer of the first.
MAXIMUM_RETRIES_WITH_KEY: Final = 2

USER_ID_METADATA_NAME: Final = "user_id"
PLAN_ID_METADATA_NAME: Final = "plan_id"
PLAN_PRICE_ID_METADATA_NAME: Final = "plan_price_id"

# Every other state counts as running, also one that does not exist yet.
_ENDED_SUBSCRIPTION_STATUSES: Final = frozenset({"canceled", "incomplete_expired"})

_ERROR_CODE_PATTERN: Final = re.compile(r"[a-z][a-z0-9_]{1,60}")
_REQUEST_ID_PATTERN: Final = re.compile(r"req_[A-Za-z0-9]{1,40}")

# Both are switches of the whole package. The first one stops numbers about our
# earlier calls. The second one stops lines on the console: `STRIPE_LOG=debug` in
# the environment would print every answer.
stripe.enable_telemetry = False
stripe.log = None
stripe_package_logging.STRIPE_LOG = None


class StripePaymentAdapter:
    """Talks to Stripe (see `PaymentAdapter`).

    Args:
        secret_key: The secret key of the account.
        http_transport: Only for tests: a fake transport. `None` means the real
            network.
    """

    def __init__(
        self,
        secret_key: SecretStr,
        *,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = stripe.StripeClient(
            secret_key.get_secret_value(),
            stripe_version=STRIPE_API_VERSION,
            http_client=StripeHttpClient(http_transport),
            max_network_retries=0,
        )

    async def create_product(self, plan_id: UUID, name: str) -> str:
        """Create the product of a plan, or do nothing when it exists.

        Args:
            plan_id: Our plan.
            name: The name that the user sees on the payment page.

        Returns:
            The id of the product.
        """
        product_id = f"plan_{plan_id}"
        try:
            await _call(
                self._client.v1.products.create_async(
                    {
                        "id": product_id,
                        "name": name,
                        "metadata": {PLAN_ID_METADATA_NAME: str(plan_id)},
                    },
                    _with_key(f"product-{plan_id}"),
                ),
                lambda product: product.id,
            )
        except PaymentRequestRefusedError as error:
            # After a day the key is gone. Then the id says that it exists.
            if error.error_code != "resource_already_exists":
                raise
        return product_id

    async def find_price(self, plan_price_id: UUID) -> ProviderPrice | None:
        """Find a price that an earlier call has created.

        Args:
            plan_price_id: Our price.

        Returns:
            The price, or `None` when Stripe does not know it.
        """
        return await _call(
            self._client.v1.prices.list_async(
                {"lookup_keys": [_build_lookup_key(plan_price_id)], "limit": 1}
            ),
            lambda prices: _read_price(prices.data[0]) if prices.data else None,
        )

    async def create_monthly_price(
        self, plan_price_id: UUID, *, product_id: str, amount_cents: int, currency: str
    ) -> ProviderPrice:
        """Create a price that is paid once in every month.

        Args:
            plan_price_id: Our price.
            product_id: The product at Stripe.
            amount_cents: The amount in whole cents.
            currency: The currency, for example `EUR`.

        Returns:
            The new price.
        """
        return await _call(
            self._client.v1.prices.create_async(
                {
                    "product": product_id,
                    "unit_amount": amount_cents,
                    "currency": currency.lower(),
                    "recurring": {"interval": "month", "interval_count": 1},
                    # Stripe refuses a second active price with the same key.
                    "lookup_key": _build_lookup_key(plan_price_id),
                    "metadata": {PLAN_PRICE_ID_METADATA_NAME: str(plan_price_id)},
                },
                _with_key(f"price-{plan_price_id}"),
            ),
            _read_price,
        )

    async def find_customer(self, user_id: UUID) -> str | None:
        """Find the customer that an earlier call has created.

        Args:
            user_id: Our user.

        Returns:
            The id of the customer, or `None`. A new customer can be missing for
            some minutes.
        """
        return await _call(
            self._client.v1.customers.search_async(
                # A UUID has no quotation mark, so it cannot change the query.
                {
                    "query": f"metadata['{USER_ID_METADATA_NAME}']:'{user_id}'",
                    "limit": 1,
                }
            ),
            lambda customers: customers.data[0].id if customers.data else None,
        )

    async def create_customer(self, user_id: UUID, email_address: str) -> str:
        """Create the customer of a user.

        Args:
            user_id: Our user.
            email_address: The address for the invoices.

        Returns:
            The id of the customer.
        """
        return await _call(
            self._client.v1.customers.create_async(
                {
                    "email": email_address,
                    "metadata": {USER_ID_METADATA_NAME: str(user_id)},
                },
                _with_key(f"customer-{user_id}"),
            ),
            lambda customer: customer.id,
        )

    async def list_checkout_sessions(self, customer_id: str) -> list[CheckoutSession]:
        """List the newest checkout sessions of one customer, in any state.

        Args:
            customer_id: The customer at Stripe.

        Returns:
            At most 100 sessions, the newest first.
        """
        return await _call(
            self._client.v1.checkout.sessions.list_async(
                {"customer": customer_id, "limit": 100}
            ),
            lambda sessions: [_read_session(session) for session in sessions.data],
        )

    async def create_checkout_session(
        self, new_session: NewCheckoutSession
    ) -> CheckoutSession:
        """Create the payment page for one monthly subscription, without a trial.

        No list of payment methods is sent, so the settings of the dashboard
        count. Stripe refuses such a list since the version 2026-09-30.

        Args:
            new_session: The user, the price and the way back.

        Returns:
            The open session with its link.
        """
        metadata = {
            USER_ID_METADATA_NAME: str(new_session.user_id),
            PLAN_PRICE_ID_METADATA_NAME: str(new_session.plan_price_id),
        }
        previous_session_id = new_session.previous_session_id or "none"
        # No value of this request may depend on the time: two clicks at once must
        # send exactly the same.
        return await _call(
            self._client.v1.checkout.sessions.create_async(
                {
                    "mode": "subscription",
                    "customer": new_session.customer_id,
                    "line_items": [
                        {"price": new_session.provider_price_id, "quantity": 1}
                    ],
                    "success_url": new_session.return_url,
                    "cancel_url": new_session.return_url,
                    "metadata": metadata,
                    "subscription_data": {"metadata": metadata},
                    # The user pays our amount in our currency, also abroad.
                    "adaptive_pricing": {"enabled": False},
                },
                _with_key(
                    f"checkout-{new_session.user_id}-after-{previous_session_id}"
                ),
            ),
            _read_session,
        )

    async def get_checkout_session(self, session_id: str) -> CheckoutSession:
        """Read one checkout session.

        Args:
            session_id: The session at Stripe.

        Returns:
            The session as it is now.
        """
        return await _call(
            self._client.v1.checkout.sessions.retrieve_async(session_id), _read_session
        )

    async def end_checkout_session(self, session_id: str) -> None:
        """End an open checkout session, so nobody can pay it any more.

        Args:
            session_id: The session at Stripe.
        """
        await _call(
            self._client.v1.checkout.sessions.expire_async(session_id),
            lambda session: session.id,
        )

    async def list_running_subscriptions(
        self, customer_id: str
    ) -> list[RunningSubscription]:
        """List the subscriptions of one customer that have not ended.

        Args:
            customer_id: The customer at Stripe.

        Returns:
            The subscriptions, in no fixed order.
        """
        return await _call(
            self._client.v1.subscriptions.list_async(
                # Without `status` Stripe leaves out only the canceled ones.
                {"customer": customer_id, "limit": 100}
            ),
            lambda subscriptions: [
                RunningSubscription(
                    subscription_id=subscription.id, status=subscription.status
                )
                for subscription in subscriptions.data
                if subscription.status not in _ENDED_SUBSCRIPTION_STATUSES
            ],
        )

    async def create_portal_session(
        self, customer_id: str, *, return_url: str, click_id: UUID
    ) -> str:
        """Create a link to the customer portal.

        Args:
            customer_id: The customer at Stripe.
            return_url: Where the user comes back to.
            click_id: A new id for each click.

        Returns:
            The checked link.
        """
        return await _call(
            self._client.v1.billing_portal.sessions.create_async(
                {"customer": customer_id, "return_url": return_url},
                _with_key(f"portal-{click_id}"),
            ),
            lambda session: _check_link(session.url, PORTAL_LINK_HOST),
        )


def create_payment_adapter(settings: Settings) -> StripePaymentAdapter | None:
    """Build the adapter from the settings. It makes no call.

    Args:
        settings: The app settings.

    Returns:
        The adapter, or `None` when payments are off because no key is set.
    """
    if settings.stripe_secret_key is None:
        return None
    return StripePaymentAdapter(settings.stripe_secret_key)


def warn_when_payments_are_off(settings: Settings) -> None:
    """Write one log line when production runs without payments.

    Args:
        settings: The settings of the app.
    """
    if settings.app_env == "production" and settings.stripe_secret_key is None:
        logger.warning("Payments are off, because STRIPE_SECRET_KEY is not set")


def _with_key(idempotency_key: str) -> stripe.RequestOptions:
    return {
        "idempotency_key": idempotency_key,
        "max_network_retries": MAXIMUM_RETRIES_WITH_KEY,
    }


def _build_lookup_key(plan_price_id: UUID) -> str:
    return f"plan_price_{plan_price_id}"


async def _call[Answer, Value](
    request: Awaitable[Answer], read_answer: Callable[[Answer], Value]
) -> Value:
    # The new error is raised outside of `except`, so the error of the package is
    # not even its hidden context.
    try:
        answer = await request
    except stripe.StripeError as error:
        problem = _translate_error(error)
    else:
        try:
            return read_answer(answer)
        except AttributeError, IndexError, KeyError, TypeError, ValueError:
            problem = PaymentProviderUnavailableError(
                "The payment provider gave an answer with an unknown form."
            )
            logger.warning("An answer of the payment provider has an unknown form.")
    raise problem


def _translate_error(error: stripe.StripeError) -> PaymentProviderError:
    status_code = error.http_status
    error_code = _check_text(error.code, _ERROR_CODE_PATTERN)
    request_id = _check_text(error.request_id, _REQUEST_ID_PATTERN)

    error_class: type[PaymentProviderError]
    # The status comes first: a `409` can also mean that the first call with the
    # same key still runs.
    if (
        isinstance(error, stripe.APIConnectionError)
        or status_code is None
        or status_code in (408, 409, 424, 429)
        or status_code >= 500
        or status_code < 400
    ):
        error_class = PaymentProviderUnavailableError
        message = "The payment provider has a temporary problem."
    elif isinstance(error, stripe.IdempotencyError):
        error_class = PaymentRequestConflictError
        message = "The same key was used with other values."
    elif status_code in (401, 403):
        error_class = PaymentAccountRefusedError
        message = "The payment provider refuses our key or our account."
    elif status_code == 404 or error_code == "resource_missing":
        error_class = PaymentObjectNotFoundError
        message = "The payment provider does not know an object of this call."
    else:
        error_class = PaymentRequestRefusedError
        message = "The payment provider refuses the values of this call."

    # INFO, because the caller knows how bad it is and writes the error.
    logger.info(
        "A call to the payment provider failed.",
        extra={
            "error_type": error_class.__name__,
            "status_code": status_code,
            "error_code": error_code,
            "provider_request_id": request_id,
        },
    )
    return error_class(message, error_code=error_code, provider_request_id=request_id)


def _check_text(value: object, pattern: re.Pattern[str]) -> str | None:
    # Only a text with the right form, so no other value reaches a log line.
    if isinstance(value, str) and pattern.fullmatch(value) is not None:
        return value
    return None


def _check_link(link: object, expected_host: str) -> str:
    # `netloc` and not `hostname`: a user name or a port is refused too.
    if not isinstance(link, str) or not link.isprintable() or " " in link:
        raise ValueError("no link")
    address_parts = urlsplit(link)
    if (address_parts.scheme, address_parts.netloc) != ("https", expected_host):
        raise ValueError("not a link of the provider")
    return link


def _read_price(price: stripe.Price) -> ProviderPrice:
    recurring = price.recurring
    return ProviderPrice(
        price_id=_read_id(price.id),
        product_id=_read_id(price.product),
        amount_cents=price.unit_amount,
        currency=price.currency.upper(),
        is_monthly=(
            recurring is not None
            and recurring.interval == "month"
            and recurring.interval_count == 1
        ),
        is_active=price.active,
    )


def _read_session(session: stripe.checkout.Session) -> CheckoutSession:
    status = CheckoutSessionStatus(session.status or "")
    metadata = session.metadata.to_dict() if session.metadata is not None else {}
    plan_price_id = metadata.get(PLAN_PRICE_ID_METADATA_NAME)
    return CheckoutSession(
        session_id=_read_id(session.id),
        status=status,
        plan_price_id=UUID(plan_price_id) if plan_price_id is not None else None,
        expires_at=datetime.fromtimestamp(session.expires_at, UTC),
        payment_url=(
            _check_link(session.url, CHECKOUT_LINK_HOST)
            if status == CheckoutSessionStatus.OPEN
            else None
        ),
        payment_method_types=tuple(session.payment_method_types),
    )


def _read_id(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("no id")
    return value
