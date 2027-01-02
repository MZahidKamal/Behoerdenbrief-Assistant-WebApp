"""Delete the own account (PRD H-05, ARCHITECTURE §7.10, API_DESIGN §4.3).

The deletion is one database transaction. From its commit on, the API refuses
every request of the account. The files, the login and the sessions follow
after the commit. When an outside service is down, background jobs repeat the
work.

This module imports the `letters` feature, and `letters` imports
`users.service`. So `users.service` must never import this module.
"""

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import partial
from typing import Final
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.background_task_sender import BackgroundTaskSender
from app.core.database import open_own_transaction, run_after_commit
from app.core.date_and_time import Clock
from app.core.identity_data_retention import IdentityDataRetention
from app.core.security import (
    ForbiddenError,
    RecentLoginRequiredError,
    VerifiedAccessToken,
)
from app.features.billing import invoice_service
from app.features.billing.constants import END_PAYMENTS_TASK_NAME
from app.features.cases import service as cases_service
from app.features.file_deletion import service as file_deletion_service
from app.features.letters import service as letters_service
from app.features.notifications import push_subscription_service
from app.features.users import data_export_service, repository
from app.features.users.constants import (
    LOGINS_DISABLED_PER_RUN,
    AccountDeletionRefusalReason,
    UserRole,
)
from app.features.users.service import has_recent_login, require_open_account
from app.integrations.authentication.base import (
    AuthenticationAdapter,
    AuthenticationServiceUnavailableError,
    AuthenticationUserNotFoundError,
    SessionRevocationScope,
)
from app.integrations.storage.base import StorageAdapter

logger = logging.getLogger(__name__)

# Nobody holds the row of a deleted account for long.
_LOCK_TIMEOUT: Final = timedelta(seconds=5)


async def delete_account(
    database_session: AsyncSession,
    *,
    access_token: VerifiedAccessToken,
    raw_access_token: SecretStr,
    session_factory: async_sessionmaker[AsyncSession],
    authentication_adapter: AuthenticationAdapter,
    storage_adapter: StorageAdapter,
    task_sender: BackgroundTaskSender,
    identity_data_retention: IdentityDataRetention,
    clock: Clock,
) -> None:
    """Delete the account of the token with all its letters and cases.

    The email, the identity, the transactions, the plan and the invoices stay
    (DATA_MODEL §5). `identity_data_retained_until` says how long the email and
    the identity stay (SECURITY §16.4).

    Args:
        database_session: The session of the request.
        access_token: The checked token of the request.
        raw_access_token: The same token as the client sent it.
        session_factory: Gives the session that saves the disabled login.
        authentication_adapter: Ends the sessions and disables the login.
        storage_adapter: Deletes the files of the data exports.
        task_sender: Sends the two tasks that delete the files of the letters and
            end the payments.
        identity_data_retention: How long the identity data stays.
        clock: Gives the moment of the deletion.

    Raises:
        RecentLoginRequiredError: The password was not typed in the last 5
            minutes.
        InvalidTokenError: The account is gone since the check of the token.
        AccountDeletedError: Another request has deleted the account.
        ForbiddenError: The account is an admin.
    """
    # The reset link does not count: it proves only the access to the mailbox.
    if not has_recent_login(access_token, clock.now(), is_reset_link_accepted=False):
        _log_refused_deletion(AccountDeletionRefusalReason.RECENT_LOGIN_MISSING)
        raise RecentLoginRequiredError

    # The first lock of the transaction (MEMORY D-228). Everything that saves
    # new data of the user takes it too, so nothing new comes in from here on.
    user_id = access_token.user_id
    account = require_open_account(
        await repository.lock_account(database_session, user_id, is_shared=False)
    )
    if account.role == UserRole.ADMIN:
        _log_refused_deletion(AccountDeletionRefusalReason.ACCOUNT_IS_ADMIN)
        raise ForbiddenError

    # One moment for both values, so they fit also at midnight.
    deleted_at = clock.now()
    await repository.set_account_deleted(
        database_session,
        user_id,
        deleted_at,
        identity_data_retained_until=await _find_last_day_of_identity_data(
            database_session, user_id, deleted_at, identity_data_retention
        ),
    )
    await letters_service.delete_all_letters_of_user(database_session, user_id)
    # After the letters, in the order of the locks (MEMORY D-382). The row of
    # the user stays, so no cascade takes the cases.
    await cases_service.delete_all_cases_of_user(database_session, user_id)
    # No device of the user may get a message any more.
    await push_subscription_service.delete_all_push_subscriptions_of_user(
        database_session, user_id
    )

    # The callbacks run in this order. The login comes first, because a slow
    # storage must not hold it up.
    run_after_commit(
        database_session,
        partial(
            _close_login,
            user_id,
            raw_access_token,
            session_factory=session_factory,
            authentication_adapter=authentication_adapter,
            clock=clock,
        ),
    )
    file_deletion_service.send_deletion_after_commit(database_session, task_sender)
    # Only the task: this request never waits for Stripe. When the queue is down,
    # the next planned run of the job does the work.
    run_after_commit(
        database_session, lambda: task_sender.send_task(END_PAYMENTS_TASK_NAME)
    )
    await data_export_service.end_all_exports_of_user(
        database_session,
        user_id=user_id,
        storage_adapter=storage_adapter,
        clock=clock,
    )


@dataclass(frozen=True, kw_only=True)
class MissingPeriodsResult:
    """What `set_missing_identity_data_periods` has done.

    Attributes:
        changed_count: How many accounts got their last day.
        unclear_count: How many accounts have no moment of the deletion. They
            stay without a last day, so nothing is ever purged by mistake.
    """

    changed_count: int
    unclear_count: int


async def set_missing_identity_data_periods(
    database_session: AsyncSession, identity_data_retention: IdentityDataRetention
) -> MissingPeriodsResult:
    """Give every deleted account without a last day its day.

    For accounts that were deleted before the rule existed. Each day counts
    from the moment of its own deletion. A second run changes nothing.

    Args:
        database_session: The session. The caller commits it.
        identity_data_retention: How long the identity data stays.

    Returns:
        How many accounts were changed, and how many are unclear.
    """
    accounts = await repository.lock_deleted_users_without_last_day(database_session)
    changed_count = 0
    for user_id, deleted_at in accounts:
        if deleted_at is None:
            continue
        last_day = await _find_last_day_of_identity_data(
            database_session, user_id, deleted_at, identity_data_retention
        )
        await repository.set_identity_data_last_day(database_session, user_id, last_day)
        changed_count += 1
    return MissingPeriodsResult(
        changed_count=changed_count, unclear_count=len(accounts) - changed_count
    )


async def _find_last_day_of_identity_data(
    database_session: AsyncSession,
    user_id: UUID,
    deleted_at: datetime,
    identity_data_retention: IdentityDataRetention,
) -> date:
    return identity_data_retention.find_last_day(
        deleted_at=deleted_at,
        newest_invoice_issued_at=await invoice_service.find_newest_issue_time(
            database_session, user_id
        ),
    )


async def disable_logins_of_deleted_accounts(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    authentication_adapter: AuthenticationAdapter,
    clock: Clock,
) -> int:
    """Disable the login of deleted accounts where it has not worked yet.

    The sessions cannot be ended here, because that needs the token of the
    user. A disabled user gets no new token, so they end within one hour.

    Args:
        session_factory: Gives the short sessions of the job.
        authentication_adapter: Disables the users.
        clock: Gives the moment that is saved.

    Returns:
        How many logins this run has disabled.
    """
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        user_ids = await repository.list_deleted_users_with_login(
            database_session, limit=LOGINS_DISABLED_PER_RUN
        )
    disabled_count = 0
    for user_id in user_ids:
        # One failure must not hold up the accounts after it.
        if await _disable_login(
            user_id,
            session_factory=session_factory,
            authentication_adapter=authentication_adapter,
            clock=clock,
        ):
            disabled_count += 1
    return disabled_count


async def _close_login(
    user_id: UUID,
    raw_access_token: SecretStr,
    *,
    session_factory: async_sessionmaker[AsyncSession],
    authentication_adapter: AuthenticationAdapter,
    clock: Clock,
) -> None:
    # The sessions go first: a disabled user may not be allowed to end them. A
    # login in between is useless, because the API refuses the account.
    try:
        await authentication_adapter.revoke_sessions(
            raw_access_token, SessionRevocationScope.ALL_SESSIONS
        )
    except AuthenticationServiceUnavailableError as error:
        # Only the error type: never the token or an id (RULES §8).
        logger.warning(
            "The sessions of a deleted account could not be ended (%s)",
            type(error).__name__,
        )
    await _disable_login(
        user_id,
        session_factory=session_factory,
        authentication_adapter=authentication_adapter,
        clock=clock,
    )


async def _disable_login(
    user_id: UUID,
    *,
    session_factory: async_sessionmaker[AsyncSession],
    authentication_adapter: AuthenticationAdapter,
    clock: Clock,
) -> bool:
    # The row stays locked during the call. So a reactivation can never enable
    # the user between the check of the row and the call.
    try:
        async with open_own_transaction(
            session_factory, lock_timeout=_LOCK_TIMEOUT
        ) as database_session:
            if not await repository.lock_deleted_user_with_login(
                database_session, user_id
            ):
                return False
            try:
                await authentication_adapter.disable_user(user_id)
            except AuthenticationUserNotFoundError:
                # Supabase has no such user any more, so nobody can log in.
                logger.info("A deleted account has no login any more")
            await repository.set_login_disabled(database_session, user_id, clock.now())
    except AuthenticationServiceUnavailableError as error:
        logger.warning(
            "The login of a deleted account could not be disabled yet (%s)",
            type(error).__name__,
        )
        return False
    return True


def _log_refused_deletion(refusal_reason: AccountDeletionRefusalReason) -> None:
    # Only the reason: never the token or an id (RULES §8).
    logger.info(
        "An account deletion was refused.", extra={"refusal_reason": refusal_reason}
    )
