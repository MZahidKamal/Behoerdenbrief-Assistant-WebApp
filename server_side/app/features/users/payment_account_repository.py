"""Database queries about the accounts that have a customer number of Stripe."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import Select, and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.users.models import User


@dataclass(frozen=True, kw_only=True)
class PaymentAccount:
    """An account with a customer number.

    Attributes:
        user_id: The account.
        stripe_customer_id: The customer at Stripe.
        payment_state_saved_at: When our rows were last made equal to Stripe, or
            `None` when that has never happened.
    """

    user_id: UUID
    stripe_customer_id: str
    payment_state_saved_at: datetime | None


@dataclass(frozen=True, kw_only=True)
class LockedPaymentAccount:
    """What counts about an account once its row is locked."""

    account_status: str
    deleted_at: datetime | None
    identity_data_retained_until: date | None
    payment_state_saved_at: datetime | None


async def find_payment_account_by_user_id(
    database_session: AsyncSession, user_id: UUID
) -> PaymentAccount | None:
    """Find an account by its id.

    Args:
        database_session: The session to read with.
        user_id: The account.

    Returns:
        The account, or `None` when it never started a payment.
    """
    return await _find_payment_account(
        database_session, _select_payment_accounts().where(User.id == user_id)
    )


async def find_payment_account_by_customer_id(
    database_session: AsyncSession, stripe_customer_id: str
) -> PaymentAccount | None:
    """Find an account by its customer number.

    Args:
        database_session: The session to read with.
        stripe_customer_id: The customer at Stripe.

    Returns:
        The account, or `None` when no account has this number.
    """
    return await _find_payment_account(
        database_session,
        _select_payment_accounts().where(User.stripe_customer_id == stripe_customer_id),
    )


async def list_payment_accounts_to_check(
    database_session: AsyncSession,
    *,
    users_with_running_subscription: Select[UUID],
    saved_before: datetime,
    saved_before_without_subscription: datetime,
    limit: int,
) -> list[PaymentAccount]:
    """List the accounts whose rows were compared with Stripe too long ago.

    Args:
        database_session: The session to read with.
        users_with_running_subscription: The query for the accounts that can lose
            or win access every day.
        saved_before: These accounts are due when their last check is older.
        saved_before_without_subscription: The same for all other accounts.
        limit: How many accounts one run takes.

    Returns:
        The accounts. The one that waits the longest is first, so no account is
        ever left out for good.
    """
    rows = await database_session.execute(
        _select_payment_accounts()
        .where(
            or_(
                User.payment_state_saved_at.is_(None),
                User.payment_state_saved_at <= saved_before_without_subscription,
                and_(
                    User.payment_state_saved_at <= saved_before,
                    User.id.in_(users_with_running_subscription),
                ),
            )
        )
        .order_by(User.payment_state_saved_at.asc().nulls_first(), User.id)
        .limit(limit)
    )
    return [PaymentAccount(**row) for row in rows.mappings()]


async def lock_payment_account(
    database_session: AsyncSession, user_id: UUID
) -> LockedPaymentAccount | None:
    """Lock the row of an account whose payments change.

    It is the first lock of the transaction (MEMORY D-228). Every status is fine,
    also a deleted account.

    Args:
        database_session: The session that saves the change.
        user_id: The account.

    Returns:
        The values that count once the lock is there, or `None` without a row.
    """
    rows = await database_session.execute(
        select(
            User.account_status,
            User.deleted_at,
            User.identity_data_retained_until,
            User.payment_state_saved_at,
        )
        .where(User.id == user_id)
        .with_for_update(key_share=True)
    )
    row = rows.mappings().one_or_none()
    return None if row is None else LockedPaymentAccount(**row)


async def save_payment_state_time(
    database_session: AsyncSession, user_id: UUID
) -> None:
    """Remember that the rows of an account are equal to Stripe now.

    Args:
        database_session: The session that holds the lock of the account.
        user_id: The account.
    """
    await database_session.execute(
        update(User)
        .where(User.id == user_id)
        # The real time of the database, and always later than the value before. So
        # two saves never have the same value, also when a clock jumps back. The
        # first save has no value before, and `greatest` leaves out an empty one.
        .values(
            payment_state_saved_at=func.greatest(
                func.clock_timestamp(),
                User.payment_state_saved_at + timedelta(microseconds=1),
            )
        )
        .execution_options(synchronize_session=False)
    )


def _select_payment_accounts() -> Select[UUID, str | None, datetime | None]:
    return select(
        User.id.label("user_id"), User.stripe_customer_id, User.payment_state_saved_at
    ).where(User.stripe_customer_id.is_not(None))


async def _find_payment_account(
    database_session: AsyncSession,
    statement: Select[UUID, str | None, datetime | None],
) -> PaymentAccount | None:
    row = (await database_session.execute(statement)).mappings().one_or_none()
    return None if row is None else PaymentAccount(**row)
