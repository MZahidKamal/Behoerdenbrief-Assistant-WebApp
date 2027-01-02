"""The part of an account that the payments need (ARCHITECTURE §7.6).

The feature `billing` calls it, because only `users` reads and writes the accounts.
Nothing here opens an account: a payment never brings back a deleted one.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.identity_data_retention import IdentityDataRetention
from app.features.users import payment_account_repository, repository
from app.features.users.constants import AccountStatus
from app.features.users.payment_account_repository import (
    DeletedPaymentAccount,
    LockedPaymentAccount,
    PaymentAccount,
)


async def find_by_user_id(
    database_session: AsyncSession, user_id: UUID
) -> PaymentAccount | None:
    """Find an account by its id.

    Args:
        database_session: The session to read with.
        user_id: The account.

    Returns:
        The account, or `None` when it never started a payment.
    """
    return await payment_account_repository.find_payment_account_by_user_id(
        database_session, user_id
    )


async def find_by_customer_id(
    database_session: AsyncSession, stripe_customer_id: str
) -> PaymentAccount | None:
    """Find an account by its customer number.

    Args:
        database_session: The session to read with.
        stripe_customer_id: The customer at Stripe.

    Returns:
        The account, or `None` when no account has this number.
    """
    return await payment_account_repository.find_payment_account_by_customer_id(
        database_session, stripe_customer_id
    )


async def list_accounts_to_check(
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
        The accounts, the one that waits the longest first.
    """
    return await payment_account_repository.list_payment_accounts_to_check(
        database_session,
        users_with_running_subscription=users_with_running_subscription,
        saved_before=saved_before,
        saved_before_without_subscription=saved_before_without_subscription,
        limit=limit,
    )


async def lock_account(
    database_session: AsyncSession, user_id: UUID
) -> LockedPaymentAccount | None:
    """Lock an account, in every status, before its payments are saved.

    Args:
        database_session: The session that saves the change.
        user_id: The account.

    Returns:
        The values that count now, or `None` without a row.
    """
    return await payment_account_repository.lock_payment_account(
        database_session, user_id
    )


async def mark_as_checked(database_session: AsyncSession, user_id: UUID) -> None:
    """Remember a check that could not save anything.

    So an account that Stripe refuses for good waits as long as the others.

    Args:
        database_session: The session of a short transaction.
        user_id: The account.
    """
    await payment_account_repository.save_payment_state_time(database_session, user_id)


async def finish_saving(
    database_session: AsyncSession,
    user_id: UUID,
    locked_account: LockedPaymentAccount,
    *,
    newest_invoice_issued_at: datetime | None,
    identity_data_retention: IdentityDataRetention,
) -> None:
    """Remember the save, and keep the identity data of a deleted account longer.

    A new invoice of a deleted account has a legal period of its own (MEMORY D-381).
    The last day only moves to a later day. A purged account has no identity data any
    more, so it stays as it is.

    Args:
        database_session: The session that holds the lock of the account.
        user_id: The account.
        locked_account: The answer of `lock_account` in this transaction.
        newest_invoice_issued_at: The date of the newest issued invoice, or `None`.
        identity_data_retention: How long the identity data stays.
    """
    await payment_account_repository.save_payment_state_time(database_session, user_id)
    if (
        locked_account.account_status != AccountStatus.DELETED
        or locked_account.deleted_at is None
    ):
        return
    last_day = identity_data_retention.find_last_day(
        deleted_at=locked_account.deleted_at,
        newest_invoice_issued_at=newest_invoice_issued_at,
    )
    saved_last_day = locked_account.identity_data_retained_until
    if saved_last_day is None or last_day > saved_last_day:
        await repository.set_identity_data_last_day(database_session, user_id, last_day)


async def list_accounts_with_open_payments(
    database_session: AsyncSession, *, now: datetime, limit: int
) -> list[UUID]:
    """List the deleted accounts whose payments are due for a look at Stripe.

    Args:
        database_session: The session to read with.
        now: An account whose next look is later than this is not due.
        limit: How many accounts one run takes.

    Returns:
        The account ids, the one that waits the longest first.
    """
    return await payment_account_repository.list_accounts_with_open_payments(
        database_session, now=now, limit=limit
    )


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
        What the run needs, or `None` when there is nothing to do.
    """
    return await payment_account_repository.claim_open_payments(
        database_session, user_id, now=now, until=until
    )


async def is_claim_valid(
    database_session: AsyncSession, account: DeletedPaymentAccount
) -> bool:
    """Tell whether an account is still deleted and still belongs to this run.

    Args:
        database_session: The session to read with.
        account: The answer of `claim_open_payments`.

    Returns:
        `False` when the run must stop and change nothing more.
    """
    return await payment_account_repository.is_claim_valid(database_session, account)


async def set_next_look(
    database_session: AsyncSession,
    account: DeletedPaymentAccount,
    next_attempt_at: datetime,
) -> None:
    """Save when the next look at Stripe is due.

    Args:
        database_session: The session of a short transaction.
        account: The answer of `claim_open_payments`.
        next_attempt_at: The next look.
    """
    await payment_account_repository.set_next_look(
        database_session, account, next_attempt_at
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
    return await payment_account_repository.set_payments_ended(
        database_session, account, payments_ended_at
    )


async def set_payments_ended_without_customer(
    database_session: AsyncSession, payments_ended_at: datetime
) -> int:
    """Close all deleted accounts that never had a customer number.

    Args:
        database_session: The session of a short transaction.
        payments_ended_at: The moment.

    Returns:
        How many accounts were closed.
    """
    return await payment_account_repository.set_payments_ended_without_customer(
        database_session, payments_ended_at
    )
