"""Open the two pages of Stripe: the payment and the portal (ARCHITECTURE §7.6).

Nothing here changes a subscription. Only the webhook does that.

A user must never pay twice. So at most one link to an open checkout session is
given to a user. Two clicks at once normally create only one session, because they
have the same idempotency key. When they fall into two minutes, they have two keys
and create two. Therefore each request lists the sessions again after its creation,
and all of them follow one rule: the oldest open session stays, every other one is
ended. The request that creates last sees all of them. Before a link is given, each
request also looks for a running subscription: a payment in the page of another
request ends the search.
No transaction and no lock is open during a call.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import timedelta
from typing import Final
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import open_own_transaction
from app.core.date_and_time import Clock
from app.core.security import AccountDeletedError
from app.features.billing import repository
from app.features.billing.constants import SubscriptionStatus
from app.features.billing.exceptions import (
    NoBillingAccountError,
    PaymentsUnavailableError,
    PlanNotAvailableError,
    SubscriptionAlreadyActiveError,
)
from app.features.billing.repository import OfferedPrice
from app.features.users import service as users_service
from app.integrations.payment.base import (
    CheckoutSession,
    CheckoutSessionStatus,
    NewCheckoutSession,
    PaymentAdapter,
    PaymentProviderError,
    PaymentProviderUnavailableError,
    PaymentRequestConflictError,
    PaymentRequestRefusedError,
)

logger = logging.getLogger(__name__)

# All calls of one request together. The user waits for the answer.
PAYMENT_PAGE_TIME_LIMIT_SECONDS: Final = 30.0

# An open session with less time than this is replaced. Otherwise it could end
# while the user types the card number.
MINIMUM_TIME_LEFT_TO_PAY: Final = timedelta(minutes=30)

# More than one is needed only when several requests of one user run at once.
MAXIMUM_SESSION_ATTEMPTS: Final = 3

_RUNNING_PAID_STATUSES: Final = frozenset(
    {SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE}
)

_LOCK_TIMEOUT: Final = timedelta(seconds=10)


@dataclass(frozen=True, kw_only=True)
class PayingUser:
    """The account that wants to pay. All values come from our database.

    Attributes:
        user_id: The account.
        email_address: The address for the invoices.
        stripe_customer_id: The saved customer number, or `None`.
    """

    user_id: UUID
    email_address: str | None
    stripe_customer_id: str | None


async def open_checkout_page(
    session_factory: async_sessionmaker[AsyncSession],
    payment_adapter: PaymentAdapter,
    paying_user: PayingUser,
    plan_id: UUID,
    *,
    return_url: str,
    clock: Clock,
) -> str:
    """Give the link to the payment page for one plan.

    Args:
        session_factory: Gives the short sessions. The caller holds no open
            transaction.
        payment_adapter: Talks to Stripe.
        paying_user: The user of the request.
        plan_id: The plan that the user has chosen.
        return_url: Where Stripe sends the user back to.
        clock: Decides whether an open session has enough time left.

    Returns:
        The checked link. It belongs to this user only.

    Raises:
        SubscriptionAlreadyActiveError: The user has a paid subscription.
        PlanNotAvailableError: Nobody can subscribe to this plan now.
        PaymentsUnavailableError: Stripe cannot answer now.
        AccountDeletedError: The account was deleted in the meantime.
    """
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        subscriptions = await repository.list_subscriptions_of_users(
            database_session, [paying_user.user_id]
        )
        offered_price = await repository.find_offered_price(database_session, plan_id)
    # A running trial is no reason: it never becomes a paid plan by itself.
    if any(
        subscription.subscription_status in _RUNNING_PAID_STATUSES
        for subscription in subscriptions
    ):
        raise SubscriptionAlreadyActiveError
    if offered_price is None:
        raise PlanNotAvailableError

    async with _answer_provider_problems():
        customer_id = await _get_or_create_customer(
            session_factory, payment_adapter, paying_user
        )
        for _ in range(MAXIMUM_SESSION_ATTEMPTS):
            session = await _find_or_create_open_session(
                payment_adapter,
                paying_user.user_id,
                customer_id,
                offered_price,
                return_url=return_url,
                clock=clock,
            )
            if session is not None and session.payment_url is not None:
                await _refuse_a_deleted_account(
                    session_factory,
                    payment_adapter,
                    paying_user.user_id,
                    session.session_id,
                )
                return session.payment_url
    logger.warning("No checkout session was opened, because others came first")
    raise PaymentsUnavailableError


async def open_portal_page(
    payment_adapter: PaymentAdapter, paying_user: PayingUser, *, return_url: str
) -> str:
    """Give the link to the page where the user manages the subscription.

    Args:
        payment_adapter: Talks to Stripe.
        paying_user: The user of the request.
        return_url: Where Stripe sends the user back to.

    Returns:
        The checked link. It lives only for a short time.

    Raises:
        NoBillingAccountError: The user never started a payment.
        PaymentsUnavailableError: Stripe cannot answer now.
    """
    if paying_user.stripe_customer_id is None:
        raise NoBillingAccountError
    async with _answer_provider_problems():
        return await payment_adapter.create_portal_session(
            paying_user.stripe_customer_id, return_url=return_url, click_id=uuid4()
        )


async def _get_or_create_customer(
    session_factory: async_sessionmaker[AsyncSession],
    payment_adapter: PaymentAdapter,
    paying_user: PayingUser,
) -> str:
    if paying_user.stripe_customer_id is not None:
        return paying_user.stripe_customer_id
    if paying_user.email_address is None:
        raise RuntimeError("an active account has no email address")
    # An earlier request can have created the customer and then stopped.
    customer_id = await payment_adapter.find_customer(
        paying_user.user_id, paying_user.email_address
    )
    if customer_id is None:
        customer_id = await payment_adapter.create_customer(
            paying_user.user_id, paying_user.email_address
        )
    # Two requests at once can create two customers. Only the number that is saved
    # first is ever used, so the other customer never gets a payment page.
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        return await users_service.save_stripe_customer_id(
            database_session, paying_user.user_id, customer_id
        )


async def _refuse_a_deleted_account(
    session_factory: async_sessionmaker[AsyncSession],
    payment_adapter: PaymentAdapter,
    user_id: UUID,
    session_id: str,
) -> None:
    """End the page when the account was deleted while it was created."""
    try:
        # It waits for a deletion that commits right now, and then sees it.
        async with open_own_transaction(
            session_factory, lock_timeout=_LOCK_TIMEOUT
        ) as database_session:
            await users_service.keep_account_open(database_session, user_id)
    except AccountDeletedError:
        # When this call fails, the job that ends the payments of deleted accounts
        # finds the page (`payment_end_service`). Nobody has its link.
        with suppress(SubscriptionAlreadyActiveError):
            await _end_session(payment_adapter, session_id)
        raise


async def _find_or_create_open_session(
    payment_adapter: PaymentAdapter,
    user_id: UUID,
    customer_id: str,
    offered_price: OfferedPrice,
    *,
    return_url: str,
    clock: Clock,
) -> CheckoutSession | None:
    sessions = await payment_adapter.list_checkout_sessions(customer_id)
    open_sessions = _sort_open_sessions(sessions)
    earliest_end = clock.now() + MINIMUM_TIME_LEFT_TO_PAY
    usable_session = next(
        (
            session
            for session in open_sessions
            if session.plan_price_id == offered_price.id
            and session.expires_at >= earliest_end
        ),
        None,
    )
    for session in open_sessions:
        if session is not usable_session:
            await _end_session(payment_adapter, session.session_id)

    # Only now: a payment in one of the ended sessions is visible here.
    await _refuse_a_second_payment(payment_adapter, customer_id, usable_session)
    if usable_session is not None:
        return usable_session

    try:
        await payment_adapter.create_checkout_session(
            NewCheckoutSession(
                user_id=user_id,
                customer_id=customer_id,
                plan_price_id=offered_price.id,
                provider_price_id=offered_price.stripe_price_id,
                previous_session_id=sessions[0].session_id if sessions else None,
                return_url=return_url,
            )
        )
    except PaymentRequestConflictError:
        # Another request of this user has created the next session, for another
        # plan. The next attempt sees it.
        return None
    # The answer itself is not used. Stripe repeats its first answer for the same
    # key, and another request can have ended this session in the meantime.
    remaining_session = await _keep_only_the_oldest_open_session(
        payment_adapter, customer_id
    )
    # Again, because the user can have paid in the page of another request since the
    # first look. That page is not open any more, so the list of open sessions does
    # not show it.
    await _refuse_a_second_payment(payment_adapter, customer_id, remaining_session)
    if remaining_session is None or remaining_session.plan_price_id != offered_price.id:
        # Another request was faster, for another plan. The next attempt ends its
        # session first.
        return None
    return remaining_session


async def _refuse_a_second_payment(
    payment_adapter: PaymentAdapter,
    customer_id: str,
    open_session: CheckoutSession | None,
) -> None:
    # Stripe creates the subscription only when its session is complete. So a
    # running subscription never belongs to the open session, also not one whose
    # first payment is not finished.
    if not await payment_adapter.list_running_subscriptions(customer_id):
        return
    if open_session is not None:
        await _end_session(payment_adapter, open_session.session_id)
    raise SubscriptionAlreadyActiveError


async def _keep_only_the_oldest_open_session(
    payment_adapter: PaymentAdapter, customer_id: str
) -> CheckoutSession | None:
    # The rule looks only at the sessions and never at the request, so two requests
    # at once keep the same one and do not end the sessions of each other.
    open_sessions = _sort_open_sessions(
        await payment_adapter.list_checkout_sessions(customer_id)
    )
    for session in open_sessions[1:]:
        await _end_session(payment_adapter, session.session_id)
    return open_sessions[0] if open_sessions else None


def _sort_open_sessions(sessions: list[CheckoutSession]) -> list[CheckoutSession]:
    """Give the open sessions, the oldest first. The id decides in one second."""
    return sorted(
        (
            session
            for session in sessions
            if session.status == CheckoutSessionStatus.OPEN
        ),
        key=lambda session: (session.created_at, session.session_id),
    )


async def _end_session(payment_adapter: PaymentAdapter, session_id: str) -> None:
    try:
        await payment_adapter.end_checkout_session(session_id)
    except PaymentRequestRefusedError:
        # Only an open session can end. So the user has paid just now, or the
        # session has ended by itself or by another request.
        session = await payment_adapter.get_checkout_session(session_id)
        if session.status == CheckoutSessionStatus.COMPLETE:
            raise SubscriptionAlreadyActiveError from None
        if session.status == CheckoutSessionStatus.OPEN:
            raise


@asynccontextmanager
async def _answer_provider_problems() -> AsyncIterator[None]:
    """Turn every problem with Stripe into one answer, and log only short codes."""
    try:
        async with asyncio.timeout(PAYMENT_PAGE_TIME_LIMIT_SECONDS):
            yield
    except TimeoutError:
        logger.warning("Stripe did not answer in time")
        raise PaymentsUnavailableError from None
    except (PaymentProviderUnavailableError, PaymentRequestConflictError) as error:
        logger.warning("Stripe cannot answer now", extra=_describe(error))
        raise PaymentsUnavailableError from None
    except PaymentProviderError as error:
        # A wrong key, a wrong setting or a lost customer: a person must look.
        logger.error(  # noqa: TRY400  (the traceback says nothing more)
            "Stripe refuses a payment page", extra=_describe(error)
        )
        raise PaymentsUnavailableError from None


def _describe(error: PaymentProviderError) -> dict[str, str | None]:
    return {
        "failure": str(error),
        "error_type": type(error).__name__,
        "error_code": error.error_code,
        "provider_request_id": error.provider_request_id,
    }
