"""End all payments of a deleted account at Stripe (ARCHITECTURE §7.4).

One look at an account does everything that is left: it ends the open payment pages,
saves our rows, cancels every subscription, removes the saved payment methods and
saves our rows again. `users.payments_ended_at` is filled only by a look that starts
after `WAITING_TIME` and finds nothing to do. So every account gets a second look,
and a lost task or a broken run does no harm.

A look belongs to one worker (`users.payment_end_next_attempt_at`). Directly before
each change at Stripe it checks that the account is still deleted and still its own.
This check comes after the list that the change is based on, so nothing that a
reactivated account has created can be ended.

No transaction is open during a call. A log line holds only ids of Stripe.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum, auto
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import open_own_transaction
from app.core.date_and_time import Clock
from app.core.identity_data_retention import IdentityDataRetention
from app.features.billing import payment_state_service
from app.features.billing.payment_state_service import (
    MAXIMUM_PROBLEMS_IN_A_ROW,
    PaymentStateBusyError,
    describe_provider_error,
)
from app.features.users import payment_account_service
from app.features.users.payment_account_repository import DeletedPaymentAccount
from app.integrations.payment.base import (
    CheckoutSessionStatus,
    PaymentAccountRefusedError,
    PaymentAdapter,
    PaymentObjectNotFoundError,
    PaymentProviderError,
    PaymentProviderUnavailableError,
    PaymentRequestRefusedError,
)

logger = logging.getLogger(__name__)

# What can still create something after the deletion: a request for a payment page
# (at most 30 seconds), and a link to the portal (5 minutes until the first click,
# then about one hour after the last one). Nobody can end a portal link. Two hours
# are longer than all of them together. A payment page lives for 24 hours, but the
# first look ends it, and a page that is created later gives its link to nobody.
WAITING_TIME: Final = timedelta(hours=2)

# Longer than one look can take, so two workers never work on the same account.
CLAIM_DURATION: Final = timedelta(minutes=5)
ACCOUNT_TIME_LIMIT_SECONDS: Final = 120.0

# The next look after a temporary problem, and after a late look with work to do.
SHORT_WAIT: Final = timedelta(minutes=10)
# A direct debit needs some days.
WAIT_FOR_PAYMENT: Final = timedelta(hours=6)
# Only a person can solve it, so one line in the log on each day is enough.
WAIT_AFTER_REFUSAL: Final = timedelta(hours=24)

# At most this many accounts in one run, so that it ends before the next one.
ACCOUNTS_PER_RUN: Final = 50

_LOCK_TIMEOUT: Final = timedelta(seconds=10)


@dataclass(frozen=True, kw_only=True)
class PaymentEndRun:
    """What one run has done.

    Attributes:
        ended_count: How many accounts are done for ever.
        waiting_count: How many accounts get another look.
        failed_count: How many accounts had a problem.
    """

    ended_count: int
    waiting_count: int
    failed_count: int


class _Outcome(Enum):
    ENDED = auto()
    WAITING = auto()
    NOT_OURS = auto()


class _ClaimLostError(Exception):
    """The account is not deleted any more, or another worker has taken it."""


@dataclass(kw_only=True)
class _Look:
    """One look at one account, and what it has found so far."""

    session_factory: async_sessionmaker[AsyncSession]
    payment_adapter: PaymentAdapter
    account: DeletedPaymentAccount
    has_changed_something: bool = False
    has_payment_on_its_way: bool = False
    foreign_ids: list[str] = field(default_factory=list)

    async def change(
        self, do_change: Callable[[str], Awaitable[None]], provider_id: str
    ) -> None:
        """Change one thing at Stripe, when the account is still deleted."""
        async with open_own_transaction(
            self.session_factory, lock_timeout=_LOCK_TIMEOUT
        ) as database_session:
            is_valid = await payment_account_service.is_claim_valid(
                database_session, self.account
            )
        if not is_valid:
            raise _ClaimLostError
        # Before the call: after a broken answer nobody knows what has happened.
        self.has_changed_something = True
        await do_change(provider_id)


async def end_payments_of_deleted_accounts(
    session_factory: async_sessionmaker[AsyncSession],
    payment_adapter: PaymentAdapter,
    *,
    identity_data_retention: IdentityDataRetention,
    clock: Clock,
) -> PaymentEndRun:
    """Look at every deleted account that is due.

    Args:
        session_factory: Gives the short sessions.
        payment_adapter: Talks to Stripe.
        identity_data_retention: How long the identity data of a deleted account
            stays.
        clock: Gives the current time.

    Returns:
        How many accounts are done, wait or had a problem.
    """
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        user_ids = await payment_account_service.list_accounts_with_open_payments(
            database_session, now=clock.now(), limit=ACCOUNTS_PER_RUN
        )

    counts = dict.fromkeys(_Outcome, 0)
    failed_count = 0
    problems_in_a_row = 0
    for user_id in user_ids:
        started_at = clock.now()
        account = await _claim(session_factory, user_id, started_at)
        if account is None:
            continue
        try:
            async with asyncio.timeout(ACCOUNT_TIME_LIMIT_SECONDS):
                outcome = await _look_at_account(
                    session_factory,
                    payment_adapter,
                    account,
                    started_at=started_at,
                    identity_data_retention=identity_data_retention,
                    clock=clock,
                )
        except PaymentAccountRefusedError as error:
            # Every other call would fail in the same way.
            failed_count += 1
            logger.error(  # noqa: TRY400  (the traceback says nothing more)
                "Stripe refuses our key, so no payments of deleted accounts end",
                extra=describe_provider_error(error),
            )
            break
        except (
            PaymentProviderUnavailableError,
            PaymentStateBusyError,
            TimeoutError,
        ) as error:
            failed_count += 1
            problems_in_a_row += 1
            logger.warning(
                "The payments of a deleted account could not be ended now",
                extra={"error_type": type(error).__name__},
            )
            await _set_next_look(session_factory, account, clock.now() + SHORT_WAIT)
            if problems_in_a_row == MAXIMUM_PROBLEMS_IN_A_ROW:
                break
        except PaymentProviderError as error:
            failed_count += 1
            problems_in_a_row = 0
            logger.error(  # noqa: TRY400  (the traceback says nothing more)
                "The payments of a deleted account cannot be ended",
                extra={
                    **describe_provider_error(error),
                    "provider_ids": [account.stripe_customer_id],
                },
            )
            await _set_next_look(
                session_factory, account, clock.now() + WAIT_AFTER_REFUSAL
            )
        else:
            counts[outcome] += 1
            problems_in_a_row = 0
    return PaymentEndRun(
        ended_count=counts[_Outcome.ENDED],
        waiting_count=counts[_Outcome.WAITING],
        failed_count=failed_count,
    )


async def end_payments_of_account(
    session_factory: async_sessionmaker[AsyncSession],
    payment_adapter: PaymentAdapter,
    user_id: UUID,
    *,
    identity_data_retention: IdentityDataRetention,
    clock: Clock,
) -> None:
    """Look at one account only. The check in the sandbox uses it.

    Nothing happens when the account is not deleted or when its look is not due.

    Args:
        session_factory: Gives the short sessions.
        payment_adapter: Talks to Stripe.
        user_id: The account.
        identity_data_retention: How long the identity data of a deleted account
            stays.
        clock: Gives the current time.

    Raises:
        PaymentProviderError: Stripe cannot answer or refuses a call.
        PaymentStateBusyError: Other workers saved the same rows again and again.
    """
    started_at = clock.now()
    account = await _claim(session_factory, user_id, started_at)
    if account is not None:
        await _look_at_account(
            session_factory,
            payment_adapter,
            account,
            started_at=started_at,
            identity_data_retention=identity_data_retention,
            clock=clock,
        )


async def close_accounts_without_customer(
    session_factory: async_sessionmaker[AsyncSession], *, clock: Clock
) -> int:
    """Close the deleted accounts without a customer number, while payments are off.

    Without a saved number the user never got a payment page, so there is nothing
    that can take money. An account with a number waits until there is a key again.

    Args:
        session_factory: Gives the short session.
        clock: Gives the current time.

    Returns:
        How many accounts were closed.
    """
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        return await payment_account_service.set_payments_ended_without_customer(
            database_session, clock.now()
        )


async def _claim(
    session_factory: async_sessionmaker[AsyncSession], user_id: UUID, now: datetime
) -> DeletedPaymentAccount | None:
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        return await payment_account_service.claim_open_payments(
            database_session, user_id, now=now, until=now + CLAIM_DURATION
        )


async def _set_next_look(
    session_factory: async_sessionmaker[AsyncSession],
    account: DeletedPaymentAccount,
    next_attempt_at: datetime,
) -> None:
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        await payment_account_service.set_next_look(
            database_session, account, next_attempt_at
        )


async def _look_at_account(
    session_factory: async_sessionmaker[AsyncSession],
    payment_adapter: PaymentAdapter,
    account: DeletedPaymentAccount,
    *,
    started_at: datetime,
    identity_data_retention: IdentityDataRetention,
    clock: Clock,
) -> _Outcome:
    look = _Look(
        session_factory=session_factory,
        payment_adapter=payment_adapter,
        account=account,
    )

    async def save_our_rows() -> None:
        await payment_state_service.repair_user(
            session_factory,
            payment_adapter,
            account.user_id,
            identity_data_retention=identity_data_retention,
            clock=clock,
        )

    try:
        await _end_everything(look, save_our_rows)
    except _ClaimLostError:
        return _Outcome.NOT_OURS

    if look.foreign_ids:
        logger.error(
            "Objects at Stripe do not belong to the deleted account",
            extra={"provider_ids": look.foreign_ids},
        )
    next_attempt_at = _find_next_look(look, started_at)
    if next_attempt_at is not None:
        await _set_next_look(session_factory, account, next_attempt_at)
        return _Outcome.WAITING
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        has_ended = await payment_account_service.set_payments_ended(
            database_session, account, clock.now()
        )
    return _Outcome.ENDED if has_ended else _Outcome.NOT_OURS


def _find_next_look(look: _Look, started_at: datetime) -> datetime | None:
    """Say when the next look is due, or `None` when everything has ended."""
    if look.foreign_ids:
        return started_at + WAIT_AFTER_REFUSAL
    if look.has_payment_on_its_way:
        return started_at + WAIT_FOR_PAYMENT
    # The app saves the time together with the status. Without it, the deletion is
    # an old one.
    deleted_at = look.account.deleted_at
    if deleted_at is not None and started_at < deleted_at + WAITING_TIME:
        return deleted_at + WAITING_TIME
    if look.has_changed_something:
        return started_at + SHORT_WAIT
    return None


async def _end_everything(
    look: _Look, save_our_rows: Callable[[], Awaitable[None]]
) -> None:
    customer_ids = await _find_customers(look)
    has_saved_customer = look.account.stripe_customer_id in customer_ids

    # First the pages, so that no new subscription can begin.
    for customer_id in customer_ids:
        await _end_open_pages(look, customer_id)
    # A paid subscription that we do not know yet gets its row and its invoices only
    # while it is active. They decide how long the identity data must stay.
    if has_saved_customer:
        await save_our_rows()
    customers_with_foreign_subscription = {
        customer_id
        for customer_id in customer_ids
        if not await _cancel_subscriptions(look, customer_id)
    }
    for customer_id in customer_ids:
        # Nobody may take the card away from a subscription that is not ours.
        if customer_id not in customers_with_foreign_subscription:
            await _remove_payment_methods(look, customer_id)
    if has_saved_customer and look.has_changed_something:
        await save_our_rows()


async def _find_customers(look: _Look) -> list[str]:
    """Find all customers of the user, also one whose number was never saved."""
    customer_ids = await look.payment_adapter.list_customers_of_user(
        look.account.user_id, look.account.email_address
    )
    saved_customer_id = look.account.stripe_customer_id
    if saved_customer_id is None or saved_customer_id in customer_ids:
        return customer_ids
    # The search can be late, so the saved customer is always asked on its own.
    try:
        owner_id = await look.payment_adapter.get_user_id_of_customer(saved_customer_id)
    except PaymentObjectNotFoundError:
        # Somebody has deleted it. Stripe has then ended its subscriptions too.
        return customer_ids
    if owner_id != look.account.user_id:
        look.foreign_ids.append(saved_customer_id)
        return customer_ids
    return [saved_customer_id, *customer_ids]


async def _end_open_pages(look: _Look, customer_id: str) -> None:
    adapter = look.payment_adapter
    for session in await adapter.list_checkout_sessions(customer_id):
        if session.status != CheckoutSessionStatus.OPEN:
            continue
        if session.user_id != look.account.user_id:
            look.foreign_ids.append(session.session_id)
            continue
        try:
            await look.change(adapter.end_checkout_session, session.session_id)
        except PaymentRequestRefusedError:
            # Normally it was paid or has ended in the meantime. A new subscription
            # is in the list that comes next.
            current_session = await adapter.get_checkout_session(session.session_id)
            if current_session.status == CheckoutSessionStatus.OPEN:
                raise


async def _cancel_subscriptions(look: _Look, customer_id: str) -> bool:
    """Cancel every running subscription, and tell whether all of them were ours."""
    adapter = look.payment_adapter
    are_all_ours = True
    # Every state that has not ended, so also `incomplete`, `unpaid` and `paused`.
    for subscription in await adapter.list_running_subscriptions(customer_id):
        if subscription.user_id != look.account.user_id:
            look.foreign_ids.append(subscription.subscription_id)
            are_all_ours = False
            continue
        try:
            await look.change(adapter.cancel_subscription, subscription.subscription_id)
        except PaymentObjectNotFoundError:
            # It has ended in the meantime.
            continue
        if (
            customer_id != look.account.stripe_customer_id
            and subscription.status != "incomplete"
        ):
            # Our rows know only the saved customer, so a person must look at the
            # invoices of this one.
            logger.error(
                "A subscription of a customer that we never saved was canceled",
                extra={"provider_ids": [customer_id, subscription.subscription_id]},
            )
    return are_all_ours


async def _remove_payment_methods(look: _Look, customer_id: str) -> None:
    adapter = look.payment_adapter
    # In the sandbox a removal did not disturb a direct debit on its way. But the
    # documentation of Stripe does not promise it, so the removal waits.
    if await adapter.has_payment_on_its_way(customer_id):
        look.has_payment_on_its_way = True
        return
    for payment_method_id in await adapter.list_payment_method_ids(customer_id):
        try:
            await look.change(adapter.remove_payment_method, payment_method_id)
        except PaymentObjectNotFoundError, PaymentRequestRefusedError:
            # It is a success when the payment method is gone.
            if payment_method_id in await adapter.list_payment_method_ids(customer_id):
                raise
