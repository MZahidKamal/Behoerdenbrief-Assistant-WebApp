"""Deleted accounts that still have something at Stripe, for tests (T-338)."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import update

from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.integrations.payment.base import (
    CheckoutSession,
    CheckoutSessionStatus,
    RunningSubscription,
)
from tests.support.payment_state import PaymentState, SavedCustomer

CUSTOMER_ID = "cus_invented1"


async def add_deleted_customer(
    state: PaymentState,
    customer_id: str = CUSTOMER_ID,
    *,
    deleted_before: timedelta = timedelta(0),
) -> SavedCustomer:
    """Save a deleted account whose customer exists at Stripe.

    Args:
        state: The parts of the test.
        customer_id: The customer at Stripe.
        deleted_before: How long ago the account was deleted.

    Returns:
        The account with its customer, its plan and its price.
    """
    customer = await state.add_customer(customer_id)
    state.stripe.customer_user_ids[customer_id] = customer.user_id
    await change_account(
        state,
        customer.user_id,
        account_status=AccountStatus.DELETED,
        deleted_at=state.clock.now() - deleted_before,
    )
    return customer


async def change_account(
    state: PaymentState, user_id: UUID, **column_values: object
) -> None:
    """Change the row of one account, as another request would do."""
    async with state.session_factory.begin() as session:
        await session.execute(
            update(User).where(User.id == user_id).values(**column_values)
        )


async def reactivate_account(state: PaymentState, user_id: UUID) -> None:
    """Open a deleted account again, as T-090 will do it."""
    await change_account(
        state,
        user_id,
        account_status=AccountStatus.VERIFIED,
        deleted_at=None,
        identity_data_retained_until=None,
        payments_ended_at=None,
        payment_end_next_attempt_at=None,
    )


def add_running_subscription(
    state: PaymentState,
    customer: SavedCustomer,
    status: str = "active",
    subscription_id: str = "sub_1",
) -> None:
    """Let Stripe have a running subscription in both of its lists."""
    state.set_subscription(customer, status, subscription_id)
    add_subscription_of(
        state, customer.customer_id, subscription_id, customer.user_id, status
    )


def add_subscription_of(
    state: PaymentState,
    customer_id: str,
    subscription_id: str,
    user_id: UUID | None,
    status: str = "active",
) -> None:
    """Let any customer have a running subscription with this user in its metadata."""
    state.stripe.running_subscriptions.setdefault(customer_id, []).append(
        RunningSubscription(
            subscription_id=subscription_id, status=status, user_id=user_id
        )
    )


def add_open_page(
    state: PaymentState, customer_id: str, session_id: str, user_id: UUID | None
) -> None:
    """Let a customer have an open payment page."""
    now = state.clock.now()
    state.stripe.sessions.setdefault(customer_id, []).insert(
        0,
        CheckoutSession(
            session_id=session_id,
            status=CheckoutSessionStatus.OPEN,
            user_id=user_id,
            plan_price_id=None,
            created_at=now,
            expires_at=now + timedelta(hours=24),
            payment_url=f"https://checkout.stripe.com/c/pay/{session_id}",
            payment_method_types=("card",),
        ),
    )


async def read_end_columns(
    state: PaymentState, user_id: UUID
) -> tuple[datetime | None, datetime | None]:
    """Read when the payments have ended, and when the next look is due."""
    user = await state.read_user(user_id)
    return user.payments_ended_at, user.payment_end_next_attempt_at
