"""Database queries about the accounts that have, or had, something to pay."""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.users.constants import AccountStatus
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


@dataclass(frozen=True, kw_only=True)
class DeletedPaymentAccount:
    """A deleted account that one run has taken to end its payments.

    Attributes:
        user_id: The account.
        stripe_customer_id: The saved customer, or `None`.
        email_address: The address of its customers at Stripe.
        deleted_at: The moment of the deletion, or `None` when nobody saved it.
        claimed_until: The value in the row that proves the claim of this run.
    """

    user_id: UUID
    stripe_customer_id: str | None
    email_address: str | None = field(repr=False)
    deleted_at: datetime | None
    claimed_until: datetime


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


async def list_accounts_with_open_payments(
    database_session: AsyncSession, *, now: datetime, limit: int
) -> list[UUID]:
    """List the deleted accounts whose payments are due for a look at Stripe.

    Args:
        database_session: The session to read with.
        now: An account whose next look is later than this is not due.
        limit: How many accounts one run takes.

    Returns:
        The account ids. A new deletion is first, then the one that waits the
        longest. Each try moves an account to the end, so none blocks the others.
    """
    user_ids = await database_session.scalars(
        select(User.id)
        .where(_has_open_payments(), _is_due(now))
        .order_by(
            User.payment_end_next_attempt_at.asc().nulls_first(),
            User.deleted_at,
            User.id,
        )
        .limit(limit)
    )
    return list(user_ids)


async def claim_open_payments(
    database_session: AsyncSession, user_id: UUID, *, now: datetime, until: datetime
) -> DeletedPaymentAccount | None:
    """Take a deleted account for one run, unless another run was faster.

    Args:
        database_session: The session of a short transaction.
        user_id: The account.
        now: The start of the look.
        until: When another run may take the account.

    Returns:
        What the run needs, or `None` when the account is not due any more.
    """
    rows = await database_session.execute(
        update(User)
        .where(User.id == user_id, _has_open_payments(), _is_due(now))
        .values(payment_end_next_attempt_at=until)
        .returning(
            User.id.label("user_id"),
            User.stripe_customer_id,
            User.email.label("email_address"),
            User.deleted_at,
            User.payment_end_next_attempt_at.label("claimed_until"),
        )
        .execution_options(synchronize_session=False)
    )
    row = rows.mappings().one_or_none()
    return None if row is None else DeletedPaymentAccount(**row)


async def is_claim_valid(
    database_session: AsyncSession, account: DeletedPaymentAccount
) -> bool:
    """Tell whether an account is still deleted and still belongs to this run.

    Args:
        database_session: The session to read with.
        account: The answer of `claim_open_payments`.

    Returns:
        `False` after a reactivation, and when another run has taken the account.
    """
    user_id = await database_session.scalar(select(User.id).where(*_match(account)))
    return user_id is not None


async def set_next_look(
    database_session: AsyncSession,
    account: DeletedPaymentAccount,
    next_attempt_at: datetime,
) -> None:
    """Save when the next look at Stripe is due.

    Args:
        database_session: The session of a short transaction.
        account: The answer of `claim_open_payments`. Without a valid claim
            nothing changes.
        next_attempt_at: The next look.
    """
    await database_session.execute(
        update(User)
        .where(*_match(account))
        .values(payment_end_next_attempt_at=next_attempt_at)
        .execution_options(synchronize_session=False)
    )


async def set_payments_ended(
    database_session: AsyncSession,
    account: DeletedPaymentAccount,
    payments_ended_at: datetime,
) -> bool:
    """Save that nothing at Stripe can take money from this account any more.

    Args:
        database_session: The session of a short transaction.
        account: The answer of `claim_open_payments`.
        payments_ended_at: The moment.

    Returns:
        `False` when the claim is not valid any more. Then nothing changes.
    """
    user_id = await database_session.scalar(
        update(User)
        .where(*_match(account))
        .values(payments_ended_at=payments_ended_at, payment_end_next_attempt_at=None)
        .returning(User.id)
        .execution_options(synchronize_session=False)
    )
    return user_id is not None


async def set_payments_ended_without_customer(
    database_session: AsyncSession, payments_ended_at: datetime
) -> int:
    """Close all deleted accounts that never had a customer number.

    Only for an app without a key of Stripe, where nobody can start a payment.

    Args:
        database_session: The session of a short transaction.
        payments_ended_at: The moment.

    Returns:
        How many accounts were closed.
    """
    user_ids = await database_session.scalars(
        update(User)
        .where(_has_open_payments(), User.stripe_customer_id.is_(None))
        .values(payments_ended_at=payments_ended_at, payment_end_next_attempt_at=None)
        .returning(User.id)
        .execution_options(synchronize_session=False)
    )
    return len(user_ids.all())


def _has_open_payments() -> ColumnElement[bool]:
    # The condition of the index `ix_users_payments_not_ended`.
    return and_(
        User.account_status == AccountStatus.DELETED, User.payments_ended_at.is_(None)
    )


def _is_due(now: datetime) -> ColumnElement[bool]:
    return or_(
        User.payment_end_next_attempt_at.is_(None),
        User.payment_end_next_attempt_at <= now,
    )


def _match(account: DeletedPaymentAccount) -> tuple[ColumnElement[bool], ...]:
    # A reactivation empties the time. Another run, and also a second deletion,
    # writes another one. So an old run never works on a changed account.
    return (
        User.id == account.user_id,
        _has_open_payments(),
        User.payment_end_next_attempt_at == account.claimed_until,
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
