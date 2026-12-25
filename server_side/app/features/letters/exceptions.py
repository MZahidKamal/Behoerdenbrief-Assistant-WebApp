"""Errors of the `letters` feature (API_DESIGN §3.3, §4.5)."""

from app.core.exceptions import AppException, CommonErrorCode


class LetterNotFoundError(AppException):
    """The user has no letter with this id.

    The answer is the same for an unknown letter, a deleted one and the letter
    of another user, so nobody learns which ids exist (API_DESIGN §2.3).
    """

    code = CommonErrorCode.NOT_FOUND
    status = 404
    title = "Letter not found"


class LetterStorageUnavailableError(AppException):
    """The files could not be stored, so there is no letter.

    The upload does not count for the monthly limit. The user can try again.
    """

    code = CommonErrorCode.SERVICE_UNAVAILABLE
    status = 503
    title = "Service unavailable"
