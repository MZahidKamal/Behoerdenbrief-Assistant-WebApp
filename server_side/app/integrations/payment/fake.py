"""A payment provider in memory, for tests. It makes no network call.

It keeps the rules of Stripe that our code relies on: the same key gives the same
object, the same key with other values is a conflict, and only an open checkout
session can end.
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
    PaymentProviderError,
    PaymentRequestConflictError,
    PaymentRequestRefusedError,
    ProviderPrice,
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
        running_subscriptions: The subscriptions of each customer. A test fills it.
        portal_requests: The customer, the way back and the click of each link.
        problems: The next errors of a call, by its name. Each is raised once.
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
        self.portal_requests: list[tuple[str, str, UUID]] = []
        self.problems: dict[str, list[PaymentProviderError]] = {}
        self.during_call: Callable[[str], Awaitable[None]] | None = None
        self.now = datetime.now(UTC)
        self._values_and_answers_by_key: dict[str, tuple[object, object]] = {}

    async def create_product(self, plan_id: UUID, name: str) -> str:
        """Create the product of a plan, or do nothing when it exists."""
        await self._start_call("create_product")
        product_id = f"plan_{plan_id}"
        self.products.setdefault(product_id, name)
        return product_id

    async def find_price(self, plan_price_id: UUID) -> ProviderPrice | None:
        """Find a price that an earlier call has created."""
        await self._start_call("find_price")
        return self.prices.get(plan_price_id)

    async def create_monthly_price(
        self, plan_price_id: UUID, *, product_id: str, amount_cents: int, currency: str
    ) -> ProviderPrice:
        """Create a price, or give the existing one for the same price again."""
        await self._start_call("create_monthly_price")
        price = ProviderPrice(
            price_id=f"price_{plan_price_id.hex}",
            product_id=product_id,
            amount_cents=amount_cents,
            currency=currency,
            is_monthly=True,
            is_active=True,
        )
        return self.prices.setdefault(plan_price_id, price)

    async def find_customer(self, user_id: UUID) -> str | None:
        """Find the customer that an earlier call has created."""
        await self._start_call("find_customer")
        return self.customer_ids.get(user_id)

    async def create_customer(self, user_id: UUID, email_address: str) -> str:
        """Create a customer, or give the same one for the same key."""
        await self._start_call("create_customer")
        key = f"customer-{user_id}"
        answer = self._find_earlier_answer(key, email_address)
        if answer is None:
            answer = f"cus_{len(self.customer_email_addresses) + 1}{user_id.hex}"
            self._values_and_answers_by_key[key] = (email_address, answer)
            self.customer_ids[user_id] = answer
            self.customer_email_addresses[answer] = email_address
        return cast("str", answer)

    async def list_checkout_sessions(self, customer_id: str) -> list[CheckoutSession]:
        """List the sessions of one customer, the newest first."""
        await self._start_call("list_checkout_sessions")
        return list(self.sessions.get(customer_id, []))

    async def create_checkout_session(
        self, new_session: NewCheckoutSession
    ) -> CheckoutSession:
        """Create a session, or give the same one for the same key."""
        await self._start_call("create_checkout_session")
        key = f"checkout-{new_session.user_id}-{new_session.previous_session_id}"
        answer = self._find_earlier_answer(key, new_session)
        if answer is not None:
            return cast("CheckoutSession", answer)
        session_id = f"cs_test_{len(self.new_sessions) + 1}"
        session = CheckoutSession(
            session_id=session_id,
            status=CheckoutSessionStatus.OPEN,
            plan_price_id=new_session.plan_price_id,
            expires_at=self.now + FAKE_SESSION_LIFETIME,
            payment_url=f"https://checkout.stripe.com/c/pay/{session_id}",
            payment_method_types=("card",),
        )
        self.new_sessions.append(new_session)
        self.sessions.setdefault(new_session.customer_id, []).insert(0, session)
        self._values_and_answers_by_key[key] = (new_session, session)
        return session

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

    async def list_running_subscriptions(
        self, customer_id: str
    ) -> list[RunningSubscription]:
        """List the subscriptions that a test has given this customer."""
        await self._start_call("list_running_subscriptions")
        return list(self.running_subscriptions.get(customer_id, []))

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

    def _find_earlier_answer(self, key: str, values: object) -> object | None:
        if key not in self._values_and_answers_by_key:
            return None
        earlier_values, answer = self._values_and_answers_by_key[key]
        if earlier_values != values:
            raise PaymentRequestConflictError("The key was used with other values.")
        return answer

    def _find_session(self, session_id: str) -> CheckoutSession:
        return next(
            session
            for sessions in self.sessions.values()
            for session in sessions
            if session.session_id == session_id
        )
