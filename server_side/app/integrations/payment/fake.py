"""A payment provider in memory, for tests. It makes no network call.

It keeps the rules of Stripe that our code relies on: the same key gives the same
answer, also a broken one; the same key with other values is a conflict; a second
price with the same lookup key is refused; and only an open checkout session can
end.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID

from app.integrations.payment.base import (
    CheckoutSession,
    CheckoutSessionStatus,
    NewCheckoutSession,
    PaymentObjectNotFoundError,
    PaymentProviderError,
    PaymentProviderUnavailableError,
    PaymentRequestConflictError,
    PaymentRequestRefusedError,
    ProviderInvoice,
    ProviderPrice,
    ProviderSubscription,
    RunningSubscription,
)

FAKE_SESSION_LIFETIME = timedelta(hours=24)


class FakePaymentAdapter:
    """Keeps products, prices, customers and sessions in memory.

    Attributes:
        calls: The name of every call, in order.
        products: The name of each product, by its id.
        prices: The prices by our own id.
        customer_ids: The customers by our user id.
        customer_email_addresses: The address of each customer, by its id.
        sessions: The sessions of each customer, the newest first.
        new_sessions: What each created session was made from, in order.
        running_subscriptions: The subscriptions of each customer, for the payment
            page. A test fills it.
        subscriptions: All subscriptions of each customer, for the saving of the
            state. A test fills it.
        invoices: All invoices of each customer. A test fills it.
        customer_user_ids: The user in the metadata of each customer that exists,
            also of a second one that we never saved.
        payment_method_ids: The saved payment methods of each customer.
        customers_with_payment_on_its_way: The customers whose bank still works on
            a payment.
        changes: Every end and every removal that worked: the name of the call and
            the id, in order.
        portal_requests: The customer, the way back and the click of each link.
        problems: The next errors of a call, by its name. Each is raised once.
        broken_answers: The calls whose next new key gets the answer `500`, by
            their name. The value says whether the thing was created after all.
            The key keeps this answer.
        key_minute: The minute in every key. A test lets it pass.
        during_call: Runs in the middle of every call and gets its name.
        now: The time of new sessions. A test can change it.
    """

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.products: dict[str, str] = {}
        self.prices: dict[UUID, ProviderPrice] = {}
        self.customer_ids: dict[UUID, str] = {}
        self.customer_email_addresses: dict[str, str] = {}
        self.sessions: dict[str, list[CheckoutSession]] = {}
        self.new_sessions: list[NewCheckoutSession] = []
        self.running_subscriptions: dict[str, list[RunningSubscription]] = {}
        self.subscriptions: dict[str, list[ProviderSubscription]] = {}
        self.invoices: dict[str, list[ProviderInvoice]] = {}
        self.customer_user_ids: dict[str, UUID | None] = {}
        self.payment_method_ids: dict[str, list[str]] = {}
        self.customers_with_payment_on_its_way: set[str] = set()
        self.changes: list[tuple[str, str]] = []
        self.portal_requests: list[tuple[str, str, UUID]] = []
        self.problems: dict[str, list[PaymentProviderError]] = {}
        self.broken_answers: dict[str, bool] = {}
        self.key_minute = 0
        self.during_call: Callable[[str], Awaitable[None]] | None = None
        self.now = datetime.now(UTC)
        self._values_and_answers_by_key: dict[str, tuple[object, object]] = {}

    async def create_product(self, plan_id: UUID, name: str) -> str:
        """Create the product of a plan, or do nothing when it exists."""
        await self._start_call("create_product")
        product_id = f"plan_{plan_id}"

        def create() -> str:
            self.products.setdefault(product_id, name)
            return product_id

        return self._answer("create_product", f"product-{plan_id}", name, create)

    async def find_price(self, plan_price_id: UUID) -> ProviderPrice | None:
        """Find a price that an earlier call has created."""
        await self._start_call("find_price")
        return self.prices.get(plan_price_id)

    async def create_monthly_price(
        self, plan_price_id: UUID, *, product_id: str, amount_cents: int, currency: str
    ) -> ProviderPrice:
        """Create a price, or give the same one for the same key."""
        await self._start_call("create_monthly_price")
        price = ProviderPrice(
            price_id=f"price_{plan_price_id.hex}",
            product_id=product_id,
            amount_cents=amount_cents,
            currency=currency,
            is_monthly=True,
            is_active=True,
        )

        def create() -> ProviderPrice:
            if plan_price_id in self.prices:
                raise PaymentRequestRefusedError("The lookup key is in use.")
            self.prices[plan_price_id] = price
            return price

        return self._answer(
            "create_monthly_price", f"price-{plan_price_id}", price, create
        )

    async def count_plan_copies(
        self, plan_id: UUID, plan_price_id: UUID
    ) -> tuple[int, int]:
        """Count the product and the price of a plan."""
        await self._start_call("count_plan_copies")
        return (
            int(f"plan_{plan_id}" in self.products),
            int(plan_price_id in self.prices),
        )

    async def find_customer(self, user_id: UUID, email_address: str) -> str | None:
        """Find the customer that an earlier call has created."""
        await self._start_call("find_customer")
        customer_id = self.customer_ids.get(user_id)
        known_address = self.customer_email_addresses.get(
            customer_id or "", email_address
        )
        return customer_id if known_address == email_address else None

    async def create_customer(self, user_id: UUID, email_address: str) -> str:
        """Create a customer, or give the same one for the same key."""
        await self._start_call("create_customer")

        def create() -> str:
            customer_id = f"cus_{len(self.customer_email_addresses) + 1}{user_id.hex}"
            self.customer_ids.setdefault(user_id, customer_id)
            self.customer_email_addresses[customer_id] = email_address
            self.customer_user_ids[customer_id] = user_id
            return customer_id

        return self._answer(
            "create_customer", f"customer-{user_id}", email_address, create
        )

    async def list_checkout_sessions(self, customer_id: str) -> list[CheckoutSession]:
        """List the sessions of one customer, the newest first."""
        await self._start_call("list_checkout_sessions")
        return list(self.sessions.get(customer_id, []))

    async def create_checkout_session(
        self, new_session: NewCheckoutSession
    ) -> CheckoutSession:
        """Create a session, or give the same one for the same key."""
        await self._start_call("create_checkout_session")

        def create() -> CheckoutSession:
            session_id = f"cs_test_{len(self.new_sessions) + 1}"
            session = CheckoutSession(
                session_id=session_id,
                status=CheckoutSessionStatus.OPEN,
                user_id=new_session.user_id,
                plan_price_id=new_session.plan_price_id,
                created_at=self.now,
                expires_at=self.now + FAKE_SESSION_LIFETIME,
                payment_url=f"https://checkout.stripe.com/c/pay/{session_id}",
                payment_method_types=("card",),
            )
            self.new_sessions.append(new_session)
            self.sessions.setdefault(new_session.customer_id, []).insert(0, session)
            return session

        return self._answer(
            "create_checkout_session",
            f"checkout-{new_session.user_id}-{new_session.previous_session_id}",
            new_session,
            create,
        )

    async def get_checkout_session(self, session_id: str) -> CheckoutSession:
        """Read one session as it is now."""
        await self._start_call("get_checkout_session")
        return self._find_session(session_id)

    async def end_checkout_session(self, session_id: str) -> None:
        """End an open session."""
        await self._start_call("end_checkout_session")
        if self._find_session(session_id).status != CheckoutSessionStatus.OPEN:
            raise PaymentRequestRefusedError("The session is not open.")
        self.set_session_status(session_id, CheckoutSessionStatus.EXPIRED)
        self.changes.append(("end_checkout_session", session_id))

    async def list_running_subscriptions(
        self, customer_id: str
    ) -> list[RunningSubscription]:
        """List the subscriptions that a test has given this customer."""
        await self._start_call("list_running_subscriptions")
        return list(self.running_subscriptions.get(customer_id, []))

    async def list_subscriptions(self, customer_id: str) -> list[ProviderSubscription]:
        """List all subscriptions that a test has given this customer."""
        # The answer is made before the wait, so a slow answer can be an old one.
        answer = list(self.subscriptions.get(customer_id, []))
        await self._start_call("list_subscriptions")
        return answer

    async def list_invoices(self, customer_id: str) -> list[ProviderInvoice]:
        """List the invoices that a test has given this customer."""
        answer = list(self.invoices.get(customer_id, []))
        await self._start_call("list_invoices")
        return answer

    async def list_customers_of_user(
        self, user_id: UUID, email_address: str | None
    ) -> list[str]:
        """Find every customer with this user in its metadata."""
        del email_address
        await self._start_call("list_customers_of_user")
        return sorted(
            customer_id
            for customer_id, owner_id in self.customer_user_ids.items()
            if owner_id == user_id
        )

    async def get_user_id_of_customer(self, customer_id: str) -> UUID | None:
        """Read which user a customer belongs to."""
        await self._start_call("get_user_id_of_customer")
        if customer_id not in self.customer_user_ids:
            raise PaymentObjectNotFoundError("The customer does not exist.")
        return self.customer_user_ids[customer_id]

    async def cancel_subscription(self, subscription_id: str) -> None:
        """End a subscription at once. A second end finds nothing, as at Stripe."""
        await self._start_call("cancel_subscription")
        was_running = False
        for running_subscriptions in self.running_subscriptions.values():
            for running_subscription in list(running_subscriptions):
                if running_subscription.subscription_id == subscription_id:
                    running_subscriptions.remove(running_subscription)
                    was_running = True
        if not was_running:
            raise PaymentObjectNotFoundError("The subscription has ended already.")
        for subscriptions in self.subscriptions.values():
            for position, subscription in enumerate(subscriptions):
                if subscription.subscription_id == subscription_id:
                    subscriptions[position] = replace(
                        subscription, status="canceled", canceled_at=self.now
                    )
        self.changes.append(("cancel_subscription", subscription_id))

    async def has_payment_on_its_way(self, customer_id: str) -> bool:
        """Tell whether a test has put a payment of this customer on its way."""
        await self._start_call("has_payment_on_its_way")
        return customer_id in self.customers_with_payment_on_its_way

    async def list_payment_method_ids(self, customer_id: str) -> list[str]:
        """List the payment methods that a test has given this customer."""
        await self._start_call("list_payment_method_ids")
        return list(self.payment_method_ids.get(customer_id, []))

    async def remove_payment_method(self, payment_method_id: str) -> None:
        """Remove a payment method. A second removal is refused, as at Stripe."""
        await self._start_call("remove_payment_method")
        for payment_method_ids in self.payment_method_ids.values():
            if payment_method_id in payment_method_ids:
                payment_method_ids.remove(payment_method_id)
                self.changes.append(("remove_payment_method", payment_method_id))
                return
        raise PaymentRequestRefusedError("It belongs to no customer.")

    async def create_portal_session(
        self, customer_id: str, *, return_url: str, click_id: UUID
    ) -> str:
        """Create a link that is new for each click."""
        await self._start_call("create_portal_session")
        self.portal_requests.append((customer_id, return_url, click_id))
        return f"https://billing.stripe.com/p/session/{click_id.hex}"

    def set_session_status(
        self, session_id: str, status: CheckoutSessionStatus
    ) -> None:
        """Change the state of a session, as a payment or its end would do.

        Args:
            session_id: The session.
            status: The new state.
        """
        for sessions in self.sessions.values():
            for position, session in enumerate(sessions):
                if session.session_id == session_id:
                    sessions[position] = replace(
                        session, status=status, payment_url=None
                    )

    def list_open_sessions(self) -> list[CheckoutSession]:
        """List all sessions that somebody can still pay.

        Returns:
            The open sessions of all customers.
        """
        return [
            session
            for sessions in self.sessions.values()
            for session in sessions
            if session.status == CheckoutSessionStatus.OPEN
        ]

    async def _start_call(self, name: str) -> None:
        self.calls.append(name)
        # Another request can run now, as during a real network call.
        await asyncio.sleep(0)
        if self.during_call is not None:
            await self.during_call(name)
        problems = self.problems.get(name)
        if problems:
            raise problems.pop(0)

    def _answer[Value](
        self, name: str, our_ids: str, values: object, create: Callable[[], Value]
    ) -> Value:
        key = f"{our_ids}-{self.key_minute}"
        if key not in self._values_and_answers_by_key:
            answer: object
            if name in self.broken_answers:
                if self.broken_answers.pop(name):
                    create()
                answer = PaymentProviderUnavailableError("An answer 500.")
            else:
                answer = create()
            self._values_and_answers_by_key[key] = (values, answer)
        earlier_values, answer = self._values_and_answers_by_key[key]
        if earlier_values != values:
            raise PaymentRequestConflictError("The key was used with other values.")
        if isinstance(answer, PaymentProviderError):
            raise answer
        return cast("Value", answer)

    def _find_session(self, session_id: str) -> CheckoutSession:
        return next(
            session
            for sessions in self.sessions.values()
            for session in sessions
            if session.session_id == session_id
        )
