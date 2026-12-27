"""Fixed values of the `users` feature (DATA_MODEL §3.1, §10).

The values match the CHECK constraints of the table `users`. A test compares
them with the database (`tests/integration/features/users/test_users_table.py`).

`LAST_ACTIVITY_UPDATE_INTERVAL` is a rule of the API, not a database value
(API_DESIGN §2.5). `UsersErrorCode` holds the error codes of this feature
(API_DESIGN §3.5), `RegistrationRefusalReason` the reasons in the log line
of a refused registration, `RegistrationVerificationRefusalReason` the
reasons in the log line of a refused code check,
`VerificationCodeResendSkipReason` the reasons in the log line of a resend
that sent no code, and `PasswordResetSkipReason` the reasons in the log line
of a password reset request that sent no email (RULES §8).
"""

from datetime import timedelta
from enum import StrEnum
from typing import Final


class AccountStatus(StrEnum):
    """The stage of an account (DATA_MODEL §3.1, §11)."""

    REGISTERED = "registered"
    VERIFIED = "verified"
    ACTIVE = "active"
    DELETED = "deleted"
    PURGED = "purged"


class UserRole(StrEnum):
    """What an account may do.

    Only the developer command gives the role `admin` (PRD AD-12).
    """

    USER = "user"
    ADMIN = "admin"


# A request writes `last_login_at` only when the stored value is older than
# this. So there is at most one write per user per day (API_DESIGN §2.5,
# MEMORY D-179). The inactivity deletion uses this column (PRD H-07).
LAST_ACTIVITY_UPDATE_INTERVAL: Final = timedelta(days=1)

# A person must be at least this old to register (PRD A-01, API_DESIGN §1.12).
MINIMUM_AGE_IN_YEARS: Final = 18

# These accounts get `403 account_deleted` (API_DESIGN §2.2).
DELETED_ACCOUNT_STATUSES: Final = (AccountStatus.DELETED, AccountStatus.PURGED)

# How many days before a deadline a reminder can come (API_DESIGN §1.12). The
# CHECK `reminder_days_before_deadline_valid` has the same limits.
MIN_REMINDER_DAYS_BEFORE_DEADLINE: Final = 1
MAX_REMINDER_DAYS_BEFORE_DEADLINE: Final = 60


class UsersErrorCode(StrEnum):
    """The error codes of the `users` feature (API_DESIGN §3.5, §4.2).

    The frontend shows a translated text for each code.
    """

    # The identity matches an account that is not deleted or purged, or the
    # email is used by another account. The answer never says which one, and
    # never shows an email (PRD A-07).
    POSSIBLE_EXISTING_ACCOUNT = "possible_existing_account"
    # The identity matches a deleted account; the frontend offers
    # reactivation (PRD A-10).
    REACTIVATION_AVAILABLE = "reactivation_available"
    # The authentication service refuses the password, or the password is in a
    # leaked-password list (API_DESIGN §4.2, SECURITY §4.1).
    PASSWORD_REJECTED = "password_rejected"  # noqa: S105  (an error code)
    # The signup code is wrong, expired or already used, or no account waits
    # for a code with this email. One code for every case (API_DESIGN §4.2).
    INVALID_VERIFICATION_CODE = "invalid_verification_code"


class RegistrationRefusalReason(StrEnum):
    """Why a registration was refused. Only for the log line (RULES §8).

    The answer to the user never shows this reason (PRD A-07).
    """

    IDENTITY_MATCHES_ACCOUNT = "identity_matches_account"
    IDENTITY_MATCHES_DELETED_ACCOUNT = "identity_matches_deleted_account"
    EMAIL_IS_USED = "email_is_used"
    # Supabase Auth refuses the sign-up because it already has a user with
    # this email (EmailAlreadyRegisteredError, MEMORY D-183).
    EMAIL_IS_REGISTERED_IN_AUTHENTICATION = "email_is_registered_in_authentication"
    # The password is in a leaked-password list (MEMORY D-170, D-188).
    PASSWORD_IS_LEAKED = "password_is_leaked"  # noqa: S105  (a log reason)


class RegistrationVerificationRefusalReason(StrEnum):
    """Why a code check was refused. Only for the log line (RULES §8).

    The answer to the user is the same for every reason (API_DESIGN §4.2).
    """

    # No account has this email.
    NO_ACCOUNT = "no_account"
    # The account exists, but its status is not `registered`, so the status
    # update changed no row.
    ACCOUNT_NOT_AWAITING_VERIFICATION = "account_not_awaiting_verification"
    # Supabase Auth refused the code: wrong, expired or used (MEMORY D-183).
    VERIFICATION_CODE_INVALID = "verification_code_invalid"


class VerificationCodeResendSkipReason(StrEnum):
    """Why no new signup code was sent. Only for the log line (RULES §8).

    The answer to the user is the same `202` for every reason (API_DESIGN
    §4.2, MEMORY D-192).
    """

    # No account has this email.
    NO_ACCOUNT = "no_account"
    # The account exists, but its status is not `registered`, so it waits for
    # no code.
    ACCOUNT_NOT_AWAITING_VERIFICATION = "account_not_awaiting_verification"


class PasswordResetSkipReason(StrEnum):
    """Why no password reset email was sent. Only for the log line (RULES §8).

    The answer to the user is the same `202` for every reason (API_DESIGN
    §4.2, MEMORY D-193).
    """

    # No account has this email.
    NO_ACCOUNT = "no_account"
    # The account exists, but its status is not `verified` or `active`, so it
    # cannot log in with a password; every other status, also one added
    # later, gets no email (MEMORY D-193).
    ACCOUNT_CANNOT_LOG_IN = "account_cannot_log_in"


class PasswordChangeRefusalReason(StrEnum):
    """Why a new password was refused. Only for the log line (RULES §8)."""

    # No `password` or recovery entry of the token is under 5 minutes old
    # (API_DESIGN §2.4).
    RECENT_LOGIN_MISSING = "recent_login_missing"
    # The password is in a leaked-password list (MEMORY D-170).
    PASSWORD_IS_LEAKED = "password_is_leaked"  # noqa: S105  (a log reason)
    # Supabase Auth has no user with the token's user id.
    AUTHENTICATION_USER_NOT_FOUND = "authentication_user_not_found"


class ProfileChangeRefusalReason(StrEnum):
    """Why a change of the own identity was refused. Only for the log line."""

    # The new identity hash belongs to another account (DATA_MODEL §5).
    IDENTITY_MATCHES_ACCOUNT = "identity_matches_account"
