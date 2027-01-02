"""Make our subscriptions and invoices equal to Stripe (ARCHITECTURE §7.6).

There is one function for everything: the event of a webhook, the hourly repair and
the repair for one user. It never believes an event. It reads all subscriptions and
invoices of one customer as they are now, and then saves them in one short
transaction. So the order of the events does not matter, and no event is needed at
all: the next run repairs what a lost event has left out.

An older answer never overwrites a newer one. Each account remembers when its rows
were saved (`payment_state_saved_at`). The function reads this time before it asks
Stripe, and compares it again once it holds the lock of the account. When it has
changed, another worker has saved in the meantime. Nobody knows which answer is newer
then, so Stripe is asked again. Every save changes the time, also when nothing else
changes.

No transaction is open during a call. A log line holds only ids of Stripe.
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum, auto
from functools import partial
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import open_own_transaction
from app.core.date_and_time import Clock
from app.core.exceptions import TemporaryError
from app.core.identity_data_retention import IdentityDataRetention
from app.features.billing import invoice_service
from app.features.billing import payment_state_repository as repository
from app.features.billing.constants import (
    Currency,
    InvoiceStatus,
    PaymentMethodType,
    SubscriptionStatus,
)
from app.features.billing.models import Invoice, Subscription
from app.features.billing.payment_state_repository import (
    RUNNING_PAID_STATUSES,
    PaidPrice,
)
from app.features.users import payment_account_service
from app.features.users.payment_account_repository import PaymentAccount
from app.integrations.payment.base import (
    PaymentAccountRefusedError,
    PaymentAdapter,
    PaymentEvent,
    PaymentProviderError,
    PaymentProviderUnavailableError,
    ProviderInvoice,
    ProviderSubscription,
)

logger = logging.getLogger(__name__)

# More than one is needed only when several workers save for one user at once.
MAXIMUM_READ_ATTEMPTS: Final = 5

# The repair looks again at an account after this time.
CHECK_INTERVAL: Final = timedelta(minutes=50)
# An account without a running subscription changes only when the user pays. Then the
# event or the repair for one user is normally faster.
CHECK_INTERVAL_WITHOUT_SUBSCRIPTION: Final = timedelta(hours=6)
# At most this many accounts in one run, so that it ends long before the next one.
ACCOUNTS_PER_REPAIR_RUN: Final = 200
# So many temporary problems in a row mean that Stripe is down.
MAXIMUM_PROBLEMS_IN_A_ROW: Final = 3

_LOCK_TIMEOUT: Final = timedelta(seconds=10)

# The states of Stripe that we save. After `unpaid` and `paused` a new payment opens
# the same subscription again, so for us both are a failed payment.
_STATUS_BY_PROVIDER_STATUS: Final = {
    "active": SubscriptionStatus.ACTIVE,
    "past_due": SubscriptionStatus.PAST_DUE,
    "unpaid": SubscriptionStatus.PAST_DUE,
    "paused": SubscriptionStatus.PAST_DUE,
    "canceled": SubscriptionStatus.CANCELED,
}

# The first payment is not done, or it was never done. We save nothing.
_STATUSES_WITHOUT_ROW: Final = frozenset({"incomplete", "incomplete_expired"})

type FindAccount = Callable[[AsyncSession], Awaitable[PaymentAccount | None]]


class PaymentStateBusyError(TemporaryError):
    """Other workers saved for the same user again and again."""


class _ProblemKind(Enum):
    SUBSCRIPTION_DOES_NOT_FIT = auto()
    SUBSCRIPTION_ENDED_BEFORE_SAVING = auto()
    TWO_RUNNING_SUBSCRIPTIONS = auto()
    INVOICE_DOES_NOT_FIT = auto()
    INVOICE_BELOW_ZERO = auto()


@dataclass(frozen=True)
class _Problem:
    """Something a person must see. It is logged only after the commit."""

    kind: _ProblemKind
    provider_ids: list[str]


@dataclass(frozen=True, kw_only=True)
class _FittingPlan:
    """What a subscription pays for, after all checks."""

    price: PaidPrice
    period_start: datetime
    period_end: datetime


@dataclass(frozen=True, kw_only=True)
class RepairResult:
    """What one run of the repair has done.

    Attributes:
        checked_count: How many accounts are equal to Stripe now.
        failed_count: How many accounts could not be checked.
    """

    checked_count: int
    failed_count: int


async def process_event(
    session_factory: async_sessionmaker[AsyncSession],
    payment_adapter: PaymentAdapter,
    event: PaymentEvent,
    *,
    identity_data_retention: IdentityDataRetention,
    clock: Clock,
) -> None:
    """Do the work of one event. A second run changes nothing.

    Args:
        session_factory: Gives the short sessions.
        payment_adapter: Talks to Stripe.
        event: The checked event. Only its ids are used.
        identity_data_retention: How long the identity data of a deleted account
            stays.
        clock: Gives the current time.

    Raises:
        PaymentProviderError: Stripe cannot answer or refuses the call.
        PaymentStateBusyError: Other workers were always faster.
    """
    if event.customer_id is None:
        return
    await _make_equal(
        session_factory,
        payment_adapter,
        partial(
            payment_account_service.find_by_customer_id,
            stripe_customer_id=event.customer_id,
        ),
        event=event,
        identity_data_retention=identity_data_retention,
        clock=clock,
    )


async def repair_user(
    session_factory: async_sessionmaker[AsyncSession],
    payment_adapter: PaymentAdapter,
    user_id: UUID,
    *,
    identity_data_retention: IdentityDataRetention,
    clock: Clock,
) -> None:
    """Make the rows of one user equal to Stripe, without an event.

    Args:
        session_factory: Gives the short sessions.
        payment_adapter: Talks to Stripe.
        user_id: The account. Without a customer number nothing happens.
        identity_data_retention: How long the identity data of a deleted account
            stays.
        clock: Gives the current time.

    Raises:
        PaymentProviderError: Stripe cannot answer or refuses the call.
        PaymentStateBusyError: Other workers were always faster.
    """
    await _make_equal(
        session_factory,
        payment_adapter,
        partial(payment_account_service.find_by_user_id, user_id=user_id),
        event=None,
        identity_data_retention=identity_data_retention,
        clock=clock,
    )


async def repair_due_users(
    session_factory: async_sessionmaker[AsyncSession],
    payment_adapter: PaymentAdapter,
    *,
    identity_data_retention: IdentityDataRetention,
    clock: Clock,
) -> RepairResult:
    """Make the rows of all users equal to Stripe who were not checked lately.

    The user who waits the longest comes first. Without a due user there is no call.

    Args:
        session_factory: Gives the short sessions.
        payment_adapter: Talks to Stripe.
        identity_data_retention: How long the identity data of a deleted account
            stays.
        clock: Gives the current time.

    Returns:
        How many accounts were checked, and how many failed.
    """
    now = clock.now()
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        accounts = await payment_account_service.list_accounts_to_check(
            database_session,
            users_with_running_subscription=(
                repository.select_users_with_running_subscription()
            ),
            saved_before=now - CHECK_INTERVAL,
            saved_before_without_subscription=(
                now - CHECK_INTERVAL_WITHOUT_SUBSCRIPTION
            ),
            limit=ACCOUNTS_PER_REPAIR_RUN,
        )

    checked_count = 0
    failed_count = 0
    problems_in_a_row = 0
    for account in accounts:
        try:
            await repair_user(
                session_factory,
                payment_adapter,
                account.user_id,
                identity_data_retention=identity_data_retention,
                clock=clock,
            )
        except PaymentAccountRefusedError as error:
            # Every other call would fail in the same way.
            failed_count += 1
            logger.error(  # noqa: TRY400  (the traceback says nothing more)
                "Stripe refuses our key, so the repair of payments stops",
                extra=describe_provider_error(error),
            )
            break
        except (PaymentProviderUnavailableError, PaymentStateBusyError) as error:
            failed_count += 1
            problems_in_a_row += 1
            logger.warning(
                "The payments of one user could not be checked now",
                extra={"error_type": type(error).__name__},
            )
            if problems_in_a_row == MAXIMUM_PROBLEMS_IN_A_ROW:
                break
        except PaymentProviderError as error:
            # For example a customer that somebody has deleted in the dashboard.
            failed_count += 1
            problems_in_a_row = 0
            logger.error(  # noqa: TRY400  (the traceback says nothing more)
                "The payments of one customer cannot be read",
                extra={
                    **describe_provider_error(error),
                    "provider_ids": [account.stripe_customer_id],
                },
            )
            # Otherwise this account would stay the first in every run.
            await _move_to_the_end(session_factory, account.user_id)
        else:
            checked_count += 1
            problems_in_a_row = 0
    return RepairResult(checked_count=checked_count, failed_count=failed_count)


def describe_provider_error(error: PaymentProviderError) -> dict[str, str | None]:
    """Describe a problem with Stripe for a log line.

    Args:
        error: The problem.

    Returns:
        Our own text and the short codes of Stripe.
    """
    return {
        "failure": str(error),
        "error_type": type(error).__name__,
        "error_code": error.error_code,
        "provider_request_id": error.provider_request_id,
    }


async def _make_equal(
    session_factory: async_sessionmaker[AsyncSession],
    payment_adapter: PaymentAdapter,
    find_account: FindAccount,
    *,
    event: PaymentEvent | None,
    identity_data_retention: IdentityDataRetention,
    clock: Clock,
) -> None:
    for _ in range(MAXIMUM_READ_ATTEMPTS):
        async with open_own_transaction(
            session_factory, lock_timeout=_LOCK_TIMEOUT
        ) as database_session:
            if event is not None and await repository.is_event_processed(
                database_session, event.event_id
            ):
                return
            account = await find_account(database_session)
        if account is None:
            if event is not None:
                await _save_event_of_unknown_customer(session_factory, event, clock)
            return

        subscriptions = await payment_adapter.list_subscriptions(
            account.stripe_customer_id
        )
        invoices = await payment_adapter.list_invoices(account.stripe_customer_id)

        async with open_own_transaction(
            session_factory, lock_timeout=_LOCK_TIMEOUT
        ) as database_session:
            locked_account = await payment_account_service.lock_account(
                database_session, account.user_id
            )
            if (
                locked_account is None
                or locked_account.payment_state_saved_at
                != account.payment_state_saved_at
            ):
                continue
            if event is not None and not await repository.add_processed_event(
                database_session,
                event_id=event.event_id,
                event_type=event.event_type,
                processed_at=clock.now(),
            ):
                return
            problems = await _save_state(
                database_session,
                account.user_id,
                subscriptions,
                invoices,
                now=clock.now(),
                last_saved_at=account.payment_state_saved_at,
                is_from_event=event is not None,
            )
            await payment_account_service.finish_saving(
                database_session,
                account.user_id,
                locked_account,
                newest_invoice_issued_at=await invoice_service.find_newest_issue_time(
                    database_session, account.user_id
                ),
                identity_data_retention=identity_data_retention,
            )
        # Only after the commit, so a line never tells about a change that was lost.
        for problem in problems:
            _log_problem(problem)
        return
    raise PaymentStateBusyError("other workers saved the payments of the same user")


def _log_problem(problem: _Problem) -> None:
    # Each text stands here in full, because an error report leaves the server.
    fields = {"provider_ids": problem.provider_ids}
    match problem.kind:
        case _ProblemKind.SUBSCRIPTION_DOES_NOT_FIT:
            logger.error("A subscription at Stripe does not fit our data", extra=fields)
        case _ProblemKind.SUBSCRIPTION_ENDED_BEFORE_SAVING:
            logger.error("A paid subscription ended before we saved it", extra=fields)
        case _ProblemKind.TWO_RUNNING_SUBSCRIPTIONS:
            logger.error("A user has two running paid subscriptions", extra=fields)
        case _ProblemKind.INVOICE_DOES_NOT_FIT:
            logger.error("An invoice at Stripe does not fit our data", extra=fields)
        case _:  # INVOICE_BELOW_ZERO
            logger.warning("An invoice with a total below 0 is not saved", extra=fields)


async def _save_event_of_unknown_customer(
    session_factory: async_sessionmaker[AsyncSession], event: PaymentEvent, clock: Clock
) -> None:
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        is_new = await repository.add_processed_event(
            database_session,
            event_id=event.event_id,
            event_type=event.event_type,
            processed_at=clock.now(),
        )
    if is_new:
        logger.error(
            "An event of Stripe belongs to no account",
            extra={"provider_ids": [event.event_id, event.customer_id]},
        )


async def _move_to_the_end(
    session_factory: async_sessionmaker[AsyncSession], user_id: UUID
) -> None:
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        await payment_account_service.mark_as_checked(database_session, user_id)


async def _save_state(
    database_session: AsyncSession,
    user_id: UUID,
    provider_subscriptions: list[ProviderSubscription],
    provider_invoices: list[ProviderInvoice],
    *,
    now: datetime,
    last_saved_at: datetime | None,
    is_from_event: bool,
) -> list[_Problem]:
    problems: list[_Problem] = []
    rows = {
        row.stripe_subscription_id: row
        for row in await repository.list_paid_subscription_rows(
            database_session, user_id
        )
    }
    running_before = _find_running(rows)
    prices = await repository.find_paid_prices(
        database_session,
        {
            subscription.plan_price_id
            for subscription in provider_subscriptions
            if subscription.plan_price_id is not None
        },
    )
    newest_payments = _find_newest_payments(provider_invoices)

    for subscription in provider_subscriptions:
        row = rows.get(subscription.subscription_id)
        if row is None and subscription.status in _STATUSES_WITHOUT_ROW:
            continue
        status = _STATUS_BY_PROVIDER_STATUS.get(subscription.status)
        plan = _find_fitting_plan(subscription, user_id, prices)
        if status is None or plan is None:
            # The repair says it again only while the subscription can take money.
            if is_from_event or status != SubscriptionStatus.CANCELED:
                problems.append(
                    _Problem(
                        _ProblemKind.SUBSCRIPTION_DOES_NOT_FIT,
                        [subscription.subscription_id],
                    )
                )
            continue
        newest_payment = newest_payments.get(subscription.subscription_id)
        if row is None:
            if status != SubscriptionStatus.ACTIVE:
                if newest_payment is not None and _is_period_running(subscription, now):
                    problems.append(
                        _Problem(
                            _ProblemKind.SUBSCRIPTION_ENDED_BEFORE_SAVING,
                            [subscription.subscription_id],
                        )
                    )
                continue
            # A user who pays needs no trial any more (DATA_MODEL §5).
            await repository.expire_running_trial(database_session, user_id)
            row = Subscription(
                user_id=user_id,
                is_trial=False,
                stripe_subscription_id=subscription.subscription_id,
            )
            rows[subscription.subscription_id] = row
        _fill_row(
            row, subscription, plan, status, newest_payment=newest_payment, now=now
        )
        # Only now the row is complete. For an old row this does nothing.
        database_session.add(row)

    await database_session.flush()
    running_after = _find_running(rows)
    if len(running_after) > 1 and running_after - running_before:
        # Both stay. A person ends one and gives the money back (D-283).
        problems.append(
            _Problem(_ProblemKind.TWO_RUNNING_SUBSCRIPTIONS, sorted(running_after))
        )
    problems.extend(
        await _save_invoices(
            database_session,
            user_id,
            provider_invoices,
            rows,
            last_saved_at=last_saved_at,
        )
    )
    return problems


def _find_running(rows: dict[str | None, Subscription]) -> set[str]:
    return {
        subscription_id
        for subscription_id, row in rows.items()
        if subscription_id is not None
        and row.subscription_status in RUNNING_PAID_STATUSES
    }


def _find_newest_payments(invoices: list[ProviderInvoice]) -> dict[str, datetime]:
    newest_payments: dict[str, datetime] = {}
    for invoice in invoices:
        paid_at = invoice.paid_at or invoice.issued_at
        if (
            invoice.subscription_id is None
            or invoice.status != InvoiceStatus.PAID
            or paid_at is None
        ):
            continue
        newest_payments[invoice.subscription_id] = max(
            paid_at, newest_payments.get(invoice.subscription_id, paid_at)
        )
    return newest_payments


def _find_fitting_plan(
    subscription: ProviderSubscription, user_id: UUID, prices: dict[UUID, PaidPrice]
) -> _FittingPlan | None:
    """Give price and period, when everything about the subscription fits this user."""
    if subscription.user_id != user_id or subscription.plan_price_id is None:
        return None
    if (
        subscription.period_start is None
        or subscription.period_end is None
        or subscription.period_end <= subscription.period_start
    ):
        return None
    price = prices.get(subscription.plan_price_id)
    if price is None or price.stripe_price_id != subscription.provider_price_id:
        return None
    return _FittingPlan(
        price=price,
        period_start=subscription.period_start,
        period_end=subscription.period_end,
    )


def _is_period_running(subscription: ProviderSubscription, now: datetime) -> bool:
    return subscription.period_end is not None and subscription.period_end > now


def _fill_row(
    row: Subscription,
    subscription: ProviderSubscription,
    plan: _FittingPlan,
    status: SubscriptionStatus,
    *,
    newest_payment: datetime | None,
    now: datetime,
) -> None:
    row.past_due_since = (
        _find_past_due_since(row, newest_payment=newest_payment, now=now)
        if status == SubscriptionStatus.PAST_DUE
        else None
    )
    row.plan_id = plan.price.plan_id
    row.plan_price_id = plan.price.id
    row.subscription_status = status
    row.current_period_start = plan.period_start
    row.current_period_end = plan.period_end
    row.canceled_at = subscription.canceled_at
    if status == SubscriptionStatus.CANCELED and row.canceled_at is None:
        row.canceled_at = now
    # An ended subscription can lose its payment method at Stripe. The last known
    # type stays.
    if subscription.payment_method_type is not None:
        row.payment_method_type = _map_payment_method(subscription.payment_method_type)


def _find_past_due_since(
    row: Subscription, *, newest_payment: datetime | None, now: datetime
) -> datetime | None:
    if newest_payment is None:
        # No payment of this subscription ever succeeded, for example a first direct
        # debit that the bank refused later. So there is no access at all.
        return None
    if row.past_due_since is not None and newest_payment <= row.past_due_since:
        # A second failed try does not start the days again.
        return row.past_due_since
    return now


def _map_payment_method(provider_type: str) -> PaymentMethodType:
    try:
        return PaymentMethodType(provider_type)
    except ValueError:
        return PaymentMethodType.OTHER


async def _save_invoices(
    database_session: AsyncSession,
    user_id: UUID,
    provider_invoices: list[ProviderInvoice],
    subscription_rows: dict[str | None, Subscription],
    *,
    last_saved_at: datetime | None,
) -> list[_Problem]:
    problems: list[_Problem] = []
    rows = {
        row.stripe_invoice_id: row
        for row in await repository.list_invoice_rows(database_session, user_id)
    }
    for invoice in provider_invoices:
        subscription_row = (
            None
            if invoice.subscription_id is None
            else subscription_rows.get(invoice.subscription_id)
        )
        if subscription_row is None:
            # An invoice that somebody wrote by hand, or one of a subscription that
            # does not fit. The line about the subscription is enough.
            continue
        if invoice.total_cents < 0:
            # Only when it is new since the last save, so not again in every hour.
            if invoice.issued_at is not None and (
                last_saved_at is None or invoice.issued_at > last_saved_at
            ):
                problems.append(
                    _Problem(_ProblemKind.INVOICE_BELOW_ZERO, [invoice.invoice_id])
                )
            continue
        if not _is_valid_invoice(invoice):
            problems.append(
                _Problem(_ProblemKind.INVOICE_DOES_NOT_FIT, [invoice.invoice_id])
            )
            continue
        row = rows.get(invoice.invoice_id)
        if row is None:
            row = Invoice(
                user_id=user_id,
                subscription_id=subscription_row.id,
                stripe_invoice_id=invoice.invoice_id,
            )
            database_session.add(row)
        row.invoice_number = invoice.number
        row.amount_cents = invoice.total_cents
        row.currency = invoice.currency
        row.invoice_status = invoice.status
        row.hosted_invoice_url = invoice.page_url
        row.invoice_pdf_url = invoice.pdf_url
        row.issued_at = invoice.issued_at
        row.paid_at = (
            (invoice.paid_at or invoice.issued_at)
            if invoice.status == InvoiceStatus.PAID
            else None
        )
    await database_session.flush()
    return problems


def _is_valid_invoice(invoice: ProviderInvoice) -> bool:
    """Tell whether the table would accept this invoice."""
    return (
        invoice.status in set(InvoiceStatus)
        and invoice.currency in set(Currency)
        and (
            invoice.status == InvoiceStatus.DRAFT
            or (invoice.number is not None and invoice.issued_at is not None)
        )
    )
