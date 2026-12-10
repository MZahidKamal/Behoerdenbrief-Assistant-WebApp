"""Business rules of the `users` feature (ARCHITECTURE §4.2, §5).

The registration decision: before an account is created, the service checks
if the person already has one (PRD A-07, A-10; ARCHITECTURE §7.8). It only
reads and decides; T-396 creates the account.

The service gets its repository as a parameter (RULES §4.1). The real caller
passes the module `app.features.users.repository`, which matches the
`UsersRepository` protocol; tests pass a fake.
"""

import logging
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from pydantic import SecretBytes
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import build_identity_hash
from app.features.users.constants import AccountStatus, RegistrationRefusalReason
from app.features.users.exceptions import (
    PossibleExistingAccountError,
    ReactivationAvailableError,
)
from app.features.users.identity_normalisation import (
    normalise_date_of_birth,
    normalise_name,
)
from app.features.users.models import User
from app.features.users.repository import UserIdentity

logger = logging.getLogger(__name__)


class UsersRepository(Protocol):
    """The queries that the registration decision needs (RULES §4.1).

    The module `app.features.users.repository` matches this protocol, so the
    real caller passes the module itself (PEP 544: a module can implement a
    protocol). Tests pass `FakeUsersRepository`.
    """

    async def get_user_by_identity_hash(
        self, database_session: AsyncSession, identity_hash: str
    ) -> User | None:
        """Load the account that holds an identity hash, or `None`."""
        ...

    async def get_user_by_email(
        self, database_session: AsyncSession, email: str
    ) -> User | None:
        """Load the account that uses a lowercase email, or `None`."""
        ...


@dataclass(frozen=True, kw_only=True)
class RegistrationDecision:
    """The result of an allowed registration; T-396 creates the account from it.

    Attributes:
        email: The email in lowercase, as it will be stored (MEMORY D-174).
        identity_hash: The hash of the normalised identity (SECURITY §5.4).
            It is built once here, and T-396 stores it.
        previous_user_id: `None` for a new person. After a purge, the id of
            the purged account: the new account takes over its hash and gets
            no trial (DATA_MODEL §5, PRD A-10).
    """

    email: str
    identity_hash: str
    previous_user_id: UUID | None


async def decide_registration(
    database_session: AsyncSession,
    email: str,
    identity: UserIdentity,
    *,
    users_repository: UsersRepository,
    identity_hash_key: SecretBytes,
) -> RegistrationDecision:
    """Decide if a registration may create an account (ARCHITECTURE §7.8).

    The identity is checked first, then the email. So a deleted account with
    the same email still gets the reactivation offer (MEMORY D-186).

    Args:
        database_session: The session of the current request.
        email: The email as the user typed it.
        identity: First name, last name and date of birth as typed.
        users_repository: The queries: the module `repository` or a fake.
        identity_hash_key: The key from the settings (`IDENTITY_HASH_KEY`).

    Returns:
        The decision for an allowed registration.

    Raises:
        ReactivationAvailableError: The identity matches a deleted account.
        PossibleExistingAccountError: The identity matches an account that
            is not deleted or purged, or another account uses the email.
        ValueError: A name is empty after normalisation (MEMORY D-123).
    """
    # The stored email is always lowercase (MEMORY D-174), so the lookup and
    # the stored value use the same form.
    lowercase_email = email.lower()

    # The same person, typed in different ways, gives the same hash
    # (MEMORY D-123, D-124).
    identity_hash = build_identity_hash(
        normalise_name(identity.first_name),
        normalise_name(identity.last_name),
        normalise_date_of_birth(identity.date_of_birth),
        identity_hash_key.get_secret_value(),
    )

    previous_user_id: UUID | None = None
    matching_user = await users_repository.get_user_by_identity_hash(
        database_session, identity_hash
    )
    if matching_user is not None:
        if matching_user.account_status == AccountStatus.DELETED:
            _log_refused_registration(
                RegistrationRefusalReason.IDENTITY_MATCHES_DELETED_ACCOUNT
            )
            raise ReactivationAvailableError

        # Every status except `purged` blocks, also a status added later, so
        # an unknown status fails closed (MEMORY D-186).
        if matching_user.account_status != AccountStatus.PURGED:
            _log_refused_registration(
                RegistrationRefusalReason.IDENTITY_MATCHES_ACCOUNT
            )
            raise PossibleExistingAccountError

        # The old account's identity data was purged: the person may
        # register again, without a trial (PRD A-10, DATA_MODEL §5).
        previous_user_id = matching_user.id

    # A deleted account keeps its email, so this finds it too (DATA_MODEL §5).
    user_with_same_email = await users_repository.get_user_by_email(
        database_session, lowercase_email
    )
    if user_with_same_email is not None:
        _log_refused_registration(RegistrationRefusalReason.EMAIL_IS_USED)
        raise PossibleExistingAccountError

    return RegistrationDecision(
        email=lowercase_email,
        identity_hash=identity_hash,
        previous_user_id=previous_user_id,
    )


def _log_refused_registration(refusal_reason: RegistrationRefusalReason) -> None:
    # Only the reason: never an email, a name, a hash or an id (RULES §8,
    # SECURITY §15).
    logger.info("A registration was refused.", extra={"refusal_reason": refusal_reason})
