"""Create the missing products and prices in Stripe (ARCHITECTURE §7.6).

The amount, the currency and the name of the plan come only from our database. No
transaction and no lock is open during a call. Two runs at the same time create
nothing twice: the product has our own id, the price has our lookup key, and both
calls have an idempotency key made from our ids.
"""

import logging
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from typing import Final

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import open_own_transaction
from app.features.billing import stripe_price_repository as repository
from app.features.billing.stripe_price_repository import PendingPrice
from app.integrations.payment.base import (
    PaymentAccountRefusedError,
    PaymentAdapter,
    PaymentObjectNotFoundError,
    PaymentProviderError,
    PaymentProviderUnavailableError,
    PaymentRequestConflictError,
    PaymentRequestRefusedError,
    ProviderPrice,
)

logger = logging.getLogger(__name__)

MAXIMUM_TEMPORARY_PROBLEMS_IN_A_ROW: Final = 3

_LOCK_TIMEOUT: Final = timedelta(seconds=20)


class PriceRunStopReason(StrEnum):
    """Why a run ended before all prices were tried."""

    ACCOUNT_REFUSED = "account_refused"
    TEMPORARY_PROBLEMS = "temporary_problems"


@dataclass(kw_only=True)
class StripePriceRun:
    """What one run has done.

    Attributes:
        synced_count: The prices that Stripe knows now.
        failed_count: The prices that Stripe refuses. No later run tries them.
        temporary_problem_count: The prices that the next run tries again.
        stop_reason: Why the run stopped early, or `None`.
    """

    synced_count: int = 0
    failed_count: int = 0
    temporary_problem_count: int = 0
    stop_reason: PriceRunStopReason | None = None


async def create_missing_prices(
    session_factory: async_sessionmaker[AsyncSession], payment_adapter: PaymentAdapter
) -> StripePriceRun:
    """Create every missing product and price of the paid plans in Stripe.

    Args:
        session_factory: Gives the short sessions of the run.
        payment_adapter: Talks to Stripe. Without a pending price it gets no
            call.

    Returns:
        What the run has done.
    """
    run = StripePriceRun()
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        pending_prices = await repository.list_pending_prices(database_session)

    problems_in_a_row = 0
    for pending_price in pending_prices:
        try:
            product_id, price = await _create_in_stripe(payment_adapter, pending_price)
        except PaymentAccountRefusedError as error:
            # Every other price would fail too, and no price is the reason.
            logger.error(  # noqa: TRY400  (the traceback says nothing more)
                "Stripe refuses our key or our account. No price can be created.",
                extra=_describe(error),
            )
            run.stop_reason = PriceRunStopReason.ACCOUNT_REFUSED
            break
        except (PaymentRequestRefusedError, PaymentObjectNotFoundError) as error:
            problems_in_a_row = 0
            if await _save_failed(session_factory, pending_price):
                run.failed_count += 1
                logger.error(  # noqa: TRY400  (the traceback says nothing more)
                    "Stripe refuses a price. It is not tried again.",
                    extra=_describe(error),
                )
        except PaymentProviderUnavailableError, PaymentRequestConflictError:
            # A conflict is possible when the name of the plan has changed since
            # an earlier try in the same minute.
            run.temporary_problem_count += 1
            problems_in_a_row += 1
            if problems_in_a_row == MAXIMUM_TEMPORARY_PROBLEMS_IN_A_ROW:
                run.stop_reason = PriceRunStopReason.TEMPORARY_PROBLEMS
                break
        else:
            problems_in_a_row = 0
            if await _save_synced(session_factory, pending_price, product_id, price):
                run.synced_count += 1
    return run


async def retry_failed_prices(
    session_factory: async_sessionmaker[AsyncSession],
) -> int:
    """Set every `failed` price back to `pending` (DATA_MODEL §11).

    Only a person starts this, after the reason is repaired. The hourly job never
    does, because it would fail again and write an error every hour.

    Args:
        session_factory: Gives the session.

    Returns:
        The number of prices that the next run tries again.
    """
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        return await repository.set_failed_prices_pending(database_session)


async def _create_in_stripe(
    payment_adapter: PaymentAdapter, pending_price: PendingPrice
) -> tuple[str, ProviderPrice]:
    product_id = pending_price.stripe_product_id
    if product_id is None:
        product_id = await payment_adapter.create_product(
            pending_price.plan_id, pending_price.plan_name
        )
    # An earlier run can have created the price and then stopped before its save.
    price = await payment_adapter.find_price(pending_price.id)
    if price is None:
        try:
            price = await payment_adapter.create_monthly_price(
                pending_price.id,
                product_id=product_id,
                amount_cents=pending_price.price_amount_cents,
                currency=pending_price.currency,
            )
        except PaymentRequestRefusedError:
            # Another run can have created it since our look. Then Stripe refuses
            # a second price with the same lookup key.
            price = await payment_adapter.find_price(pending_price.id)
            if price is None:
                raise
    # Somebody can have changed it in the dashboard. A user must never pay another
    # amount than the one in our database.
    if (
        price.product_id,
        price.amount_cents,
        price.currency,
        price.is_monthly,
        price.is_active,
    ) != (
        product_id,
        pending_price.price_amount_cents,
        pending_price.currency,
        True,
        True,
    ):
        raise PaymentRequestRefusedError(
            "The price at the payment provider has other values than ours."
        )
    return product_id, price


async def _save_synced(
    session_factory: async_sessionmaker[AsyncSession],
    pending_price: PendingPrice,
    product_id: str,
    price: ProviderPrice,
) -> bool:
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        return await repository.save_synced_price(
            database_session,
            pending_price,
            stripe_product_id=product_id,
            stripe_price_id=price.price_id,
        )


async def _save_failed(
    session_factory: async_sessionmaker[AsyncSession], pending_price: PendingPrice
) -> bool:
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        return await repository.set_price_failed(database_session, pending_price.id)


def _describe(error: PaymentProviderError) -> dict[str, str | None]:
    return {
        "failure": str(error),
        "error_type": type(error).__name__,
        "error_code": error.error_code,
        "provider_request_id": error.provider_request_id,
    }
