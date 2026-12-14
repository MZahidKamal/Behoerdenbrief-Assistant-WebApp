"""Errors of the `users` feature (ARCHITECTURE §4.2, RULES §7).

The service raises them, and the global handler turns them into Problem
Details (API_DESIGN §3.2). No message holds an email, a name, a date of
birth or an identity hash (RULES §7, SECURITY §15).
"""

from app.core.exceptions import AppException, CommonErrorCode
from app.features.users.constants import UsersErrorCode


class PossibleExistingAccountError(AppException):
    """The registration matches an account that may belong to this person.

    The identity matches an account that is not deleted or purged, or the
    email is used by another account (API_DESIGN §4.2). The answer is the
    same in every case and never shows an email, so nobody can learn which
    accounts exist (PRD A-07).
    """

    code = UsersErrorCode.POSSIBLE_EXISTING_ACCOUNT
    status = 409
    title = "Possible existing account"


class ReactivationAvailableError(AppException):
    """The identity matches a deleted account, which can be reactivated.

    The frontend offers reactivation (`POST /api/v1/reactivations`,
    API_DESIGN §4.2). A reactivated account gets no new trial (PRD A-10).
    """

    code = UsersErrorCode.REACTIVATION_AVAILABLE
    status = 409
    title = "Reactivation available"


class PasswordRejectedError(AppException):
    """The password is not accepted (API_DESIGN §4.2).

    Supabase Auth refuses it, or it is in a leaked-password list (T-085,
    SECURITY §4.1). The answer never repeats the password.
    """

    code = UsersErrorCode.PASSWORD_REJECTED
    status = 422
    title = "Password rejected"


class InvalidVerificationCodeError(AppException):
    """The signup code is not accepted (API_DESIGN §4.2).

    The code is wrong, expired or already used, or no account with this
    email waits for a code. The answer is the same in every case, so nobody
    can learn which case it was or which accounts exist.
    """

    code = UsersErrorCode.INVALID_VERIFICATION_CODE
    status = 400
    title = "Invalid verification code"


class RegistrationServiceUnavailableError(AppException):
    """Supabase Auth cannot be reached, is too slow or fails.

    The registration cannot create the login, or the code check cannot run.
    Nothing is stored, and the user can try again later (API_DESIGN §3.3).
    The adapter has already written one WARNING line with the reason
    (MEMORY D-183).
    """

    code = CommonErrorCode.SERVICE_UNAVAILABLE
    status = 503
    title = "Service unavailable"


class PasswordChangeServiceUnavailableError(AppException):
    """Supabase Auth cannot be reached, is too slow or fails.

    The new password cannot be set, or the other sessions cannot be ended. The
    user can send the new password again later (API_DESIGN §3.3).
    """

    code = CommonErrorCode.SERVICE_UNAVAILABLE
    status = 503
    title = "Service unavailable"


class ReferenceNumberExistsError(AppException):
    """The user has a reference number for this authority already.

    API_DESIGN §4.3 allows one number per authority.
    """

    code = UsersErrorCode.REFERENCE_NUMBER_EXISTS
    status = 409
    title = "Reference number exists"


class ReferenceNumberNotFoundError(AppException):
    """The reference number does not exist, or another user owns it.

    API_DESIGN §2.3 gives both cases the same answer, so ids of other users
    cannot be discovered.
    """

    code = CommonErrorCode.NOT_FOUND
    status = 404
    title = "Reference number not found"
