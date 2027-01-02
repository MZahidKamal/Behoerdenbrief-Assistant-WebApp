"""The interface for payments (ARCHITECTURE §8).

The interface knows only our own ids, whole cents and the ids of the provider. It
takes the email address of a user for one call and never a name, a date of birth
or a postal address.

Every call that creates something has an idempotency key made from our own ids and
the current minute. The provider keeps the answer of a key for about a day, also an
answer `500`. With the minute in it, such an answer blocks an action only until the
next minute.

So the key alone does not prevent a second object. Before a new one is created, the
caller looks for the old one: a product has our own id, a price has our lookup key,
and a customer has our user id. For checkout sessions the caller looks again after
the creation.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Protocol, runtime_checkable
from uuid import UUID

from app.core.exceptions import TemporaryError


class PaymentProviderError(Exception):
    """Base class for all problems with the payment provider.

    The text is always our own. It never holds the key, an address, a link or a
    text of the provider.

    Args:
        message: Our own text.
        error_code: The short code of the provider, already checked.
        provider_request_id: The id of the request at the provider, already
            checked. It helps to find the request in the dashboard.
    """

    def __init__(
        self,
        message: str,
        *,
        error_code: str | None = None,
        provider_request_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.provider_request_id = provider_request_id


class PaymentProviderUnavailableError(PaymentProviderError, TemporaryError):
    """The provider cannot be reached, is busy or gave an answer that is broken.

    Nobody knows whether the call had an effect. The same call with the same ids
    is safe.
    """


class PaymentRequestRefusedError(PaymentProviderError):
    """The provider refuses the values of this call. The same call fails again."""


class PaymentAccountRefusedError(PaymentProviderError):
    """The key is wrong, or our account may not do this. Every call fails."""


class PaymentObjectNotFoundError(PaymentProviderError):
    """The provider does not know an object that the call names."""


class PaymentRequestConflictError(PaymentProviderError):
    """The idempotency key was used before, with other values.

    So another call with the same ids came first. The caller looks at what exists
    now.
    """


class CheckoutSessionStatus(StrEnum):
    """The state of a checkout session.

    A session that is not open can never become open again.
    """

    OPEN = "open"
    COMPLETE = "complete"
    EXPIRED = "expired"


@dataclass(frozen=True, kw_only=True)
class ProviderPrice:
    """One price that the provider knows.

    Attributes:
        price_id: The id of the price at the provider.
        product_id: The id of its product at the provider.
        amount_cents: The amount in whole cents, or `None` when the price has no
            fixed amount.
        currency: The currency in capital letters, for example `EUR`.
        is_monthly: Whether the price is paid once in every month.
        is_active: Whether the price can still be sold.
    """

    price_id: str
    product_id: str
    amount_cents: int | None
    currency: str
    is_monthly: bool
    is_active: bool


@dataclass(frozen=True, kw_only=True)
class NewCheckoutSession:
    """What a new checkout session needs.

    Attributes:
        user_id: The user who wants to pay.
        customer_id: The id of this user at the provider.
        plan_price_id: Our price.
        provider_price_id: The id of the same price at the provider.
        previous_session_id: The newest older session of this customer, or `None`.
            It is a part of the idempotency key: within one minute, each session
            has at most one session that comes after it.
        return_url: Where the user comes back to, after a payment or without one.
    """

    user_id: UUID
    customer_id: str
    plan_price_id: UUID
    provider_price_id: str
    previous_session_id: str | None
    return_url: str


@dataclass(frozen=True, kw_only=True)
class CheckoutSession:
    """One checkout session of a customer.

    Attributes:
        session_id: The id of the session at the provider.
        status: The state of the session.
        plan_price_id: Our price, or `None` when the session is not from our app.
        created_at: When the session was created, in whole seconds.
        expires_at: When the session ends by itself.
        payment_url: The checked link to the payment page. Only an open session
            has one. Whoever has the link can see the address of the user.
        payment_method_types: The kinds of payment that the provider offers.
        user_id: The user in the metadata, or `None` when there is no valid id.
    """

    session_id: str
    status: CheckoutSessionStatus
    user_id: UUID | None
    plan_price_id: UUID | None
    created_at: datetime
    expires_at: datetime
    payment_url: str | None = field(repr=False)
    payment_method_types: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class RunningSubscription:
    """One subscription that can still take money or give access.

    Attributes:
        subscription_id: The id of the subscription at the provider.
        status: The state in the words of the provider.
        user_id: The user in the metadata, or `None` when there is no valid id.
    """

    subscription_id: str
    status: str
    user_id: UUID | None = None


@dataclass(frozen=True, kw_only=True)
class ProviderSubscription:
    """One subscription as the provider has it now.

    Attributes:
        subscription_id: The id of the subscription at the provider.
        status: The state in the words of the provider.
        user_id: The user in the metadata, or `None` when there is no valid id.
        plan_price_id: Our price in the metadata, or `None`, as above.
        provider_price_id: The price of the only item, or `None` when the
            subscription does not have exactly one item.
        period_start: The start of the paid period, or `None`, as above.
        period_end: The end of the paid period, or `None`, as above.
        canceled_at: When the subscription was canceled, also when it still runs
            to the end of the period. `None` when it goes on.
        payment_method_type: The card brand or the kind of payment, in the words of
            the provider. Never a number. `None` when none is saved.
    """

    subscription_id: str
    status: str
    user_id: UUID | None
    plan_price_id: UUID | None
    provider_price_id: str | None
    period_start: datetime | None
    period_end: datetime | None
    canceled_at: datetime | None
    payment_method_type: str | None


@dataclass(frozen=True, kw_only=True)
class ProviderInvoice:
    """One invoice as the provider has it now.

    Attributes:
        invoice_id: The id of the invoice at the provider.
        subscription_id: The subscription at the provider, or `None` for an invoice
            that somebody wrote by hand.
        status: The state in the words of the provider.
        number: The number on the invoice, or `None` for a draft.
        total_cents: The amount with all taxes and discounts. It can be below 0.
        currency: The currency in capital letters, for example `EUR`.
        page_url: The checked link to the page of the invoice. Whoever has the link
            can see the address of the user.
        pdf_url: The checked link to the file.
        issued_at: When the draft became an invoice.
        paid_at: When it was paid. Only a paid invoice has it.
    """

    invoice_id: str
    subscription_id: str | None
    status: str
    number: str | None
    total_cents: int
    currency: str
    page_url: str | None = field(repr=False)
    pdf_url: str | None = field(repr=False)
    issued_at: datetime | None
    paid_at: datetime | None


@dataclass(frozen=True, kw_only=True)
class PaymentEvent:
    """What one signed event of the provider is about. It holds only ids.

    Attributes:
        event_id: The id of the event.
        event_type: The kind of the event, for example `invoice.paid`.
        customer_id: The customer, or `None` when this kind of event changes nothing
            for us.
    """

    event_id: str
    event_type: str
    customer_id: str | None


class PaymentEventRefusedError(Exception):
    """A request is not a fresh event that the provider signed for us."""


@runtime_checkable
class PaymentEventReader(Protocol):
    """Checks and reads the events that the provider sends to us."""

    def read_event(self, body: bytes, signature_header: str | None) -> PaymentEvent:
        """Check the signature of a request and read what it is about.

        Args:
            body: The body, byte for byte as it came.
            signature_header: The header with the signature.

        Returns:
            The event.

        Raises:
            PaymentEventRefusedError: The signature is missing, wrong or old, the
                event is from the live mode, or the body is not an event.
        """
        ...


@runtime_checkable
class PaymentAdapter(Protocol):
    """Talks to the payment provider.

    Every method can raise `PaymentProviderUnavailableError`,
    `PaymentRequestRefusedError`, `PaymentAccountRefusedError` and
    `PaymentObjectNotFoundError`. A method that creates something can also raise
    `PaymentRequestConflictError`.
    """

    async def create_product(self, plan_id: UUID, name: str) -> str:
        """Create the product of a plan, or do nothing when it exists.

        Args:
            plan_id: Our plan. The id of the product is made from it.
            name: The name that the user sees on the payment page.

        Returns:
            The id of the product.
        """
        ...

    async def find_price(self, plan_price_id: UUID) -> ProviderPrice | None:
        """Find a price that an earlier call has created.

        Args:
            plan_price_id: Our price.

        Returns:
            The price, or `None` when the provider does not know it.
        """
        ...

    async def create_monthly_price(
        self, plan_price_id: UUID, *, product_id: str, amount_cents: int, currency: str
    ) -> ProviderPrice:
        """Create a price that is paid once in every month.

        Args:
            plan_price_id: Our price.
            product_id: The product at the provider.
            amount_cents: The amount in whole cents.
            currency: The currency, for example `EUR`.

        Returns:
            The new price.
        """
        ...

    async def count_plan_copies(
        self, plan_id: UUID, plan_price_id: UUID
    ) -> tuple[int, int]:
        """Count what the provider has for one plan. Only a check uses it.

        Args:
            plan_id: Our plan.
            plan_price_id: Our price.

        Returns:
            The number of products and the number of prices with our ids. More
            than one means that something was created twice.
        """
        ...

    async def find_customer(self, user_id: UUID, email_address: str) -> str | None:
        """Find the customer that an earlier call has created.

        A new customer is visible at once.

        Args:
            user_id: Our user. Only a customer with this id counts.
            email_address: The address that the customer was created with.

        Returns:
            The id of the oldest customer of this user, or `None`.
        """
        ...

    async def create_customer(self, user_id: UUID, email_address: str) -> str:
        """Create the customer of a user.

        Args:
            user_id: Our user. It is saved with the customer.
            email_address: The address for the invoices.

        Returns:
            The id of the customer.
        """
        ...

    async def list_checkout_sessions(self, customer_id: str) -> list[CheckoutSession]:
        """List the newest checkout sessions of one customer, in any state.

        Args:
            customer_id: The customer at the provider.

        Returns:
            At most 100 sessions, the newest first.
        """
        ...

    async def create_checkout_session(
        self, new_session: NewCheckoutSession
    ) -> CheckoutSession:
        """Create the payment page for one monthly subscription, without a trial.

        Args:
            new_session: The user, the price and the way back.

        Returns:
            The open session with its link.
        """
        ...

    async def get_checkout_session(self, session_id: str) -> CheckoutSession:
        """Read one checkout session.

        Args:
            session_id: The session at the provider.

        Returns:
            The session as it is now.
        """
        ...

    async def end_checkout_session(self, session_id: str) -> None:
        """End an open checkout session, so nobody can pay it any more.

        Args:
            session_id: The session at the provider.

        Raises:
            PaymentRequestRefusedError: The session is not open any more.
        """
        ...

    async def list_running_subscriptions(
        self, customer_id: str
    ) -> list[RunningSubscription]:
        """List the subscriptions of one customer that have not ended.

        A state that we do not know counts as running, and so does a first
        payment that is still open.

        Args:
            customer_id: The customer at the provider.

        Returns:
            The subscriptions, in no fixed order.
        """
        ...

    async def list_subscriptions(self, customer_id: str) -> list[ProviderSubscription]:
        """List all subscriptions of one customer, also the ended ones.

        Args:
            customer_id: The customer at the provider.

        Returns:
            The newest 100 subscriptions, the newest first.
        """
        ...

    async def list_invoices(self, customer_id: str) -> list[ProviderInvoice]:
        """List the newest invoices of one customer, in any state.

        Args:
            customer_id: The customer at the provider.

        Returns:
            The newest 100 invoices, the newest first.
        """
        ...

    async def list_customers_of_user(
        self, user_id: UUID, email_address: str | None
    ) -> list[str]:
        """Find every customer of one user, also one with an older address.

        A customer that is younger than a minute is only found by its address.

        Args:
            user_id: Our user. Only a customer with this id counts.
            email_address: The address of the user today, or `None`.

        Returns:
            The ids of the customers, in a fixed order.
        """
        ...

    async def get_user_id_of_customer(self, customer_id: str) -> UUID | None:
        """Read which user a customer belongs to.

        Args:
            customer_id: The customer at the provider.

        Returns:
            The user in the metadata, or `None` when there is no valid id.

        Raises:
            PaymentObjectNotFoundError: The customer does not exist any more.
        """
        ...

    async def cancel_subscription(self, subscription_id: str) -> None:
        """End a subscription at once, without a last invoice and without a credit.

        Args:
            subscription_id: The subscription at the provider.

        Raises:
            PaymentObjectNotFoundError: The subscription has ended already.
        """
        ...

    async def has_payment_on_its_way(self, customer_id: str) -> bool:
        """Tell whether a bank still works on a payment, for example a direct debit.

        Args:
            customer_id: The customer at the provider.

        Returns:
            `True` while nobody knows whether the payment works.
        """
        ...

    async def list_payment_method_ids(self, customer_id: str) -> list[str]:
        """List the saved cards, bank accounts and other payment methods.

        Args:
            customer_id: The customer at the provider.

        Returns:
            At most 100 ids. They tell nothing about the payment method.
        """
        ...

    async def remove_payment_method(self, payment_method_id: str) -> None:
        """Take a payment method away from its customer. Nobody can undo this.

        Args:
            payment_method_id: The payment method at the provider.

        Raises:
            PaymentRequestRefusedError: It belongs to no customer any more.
        """
        ...

    async def create_portal_session(
        self, customer_id: str, *, return_url: str, click_id: UUID
    ) -> str:
        """Create a link to the page where a customer manages the subscription.

        Args:
            customer_id: The customer at the provider.
            return_url: Where the user comes back to.
            click_id: A new id for each click. The link lives only for a short
                time, so an old one must never come back.

        Returns:
            The checked link.
        """
        ...
