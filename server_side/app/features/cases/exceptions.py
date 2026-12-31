"""Errors of the `cases` feature (API_DESIGN §4.4)."""

from app.core.exceptions import AppException, CommonErrorCode


class CaseNotFoundError(AppException):
    """The user has no case with this id.

    The answer is the same for an unknown case and the case of another user, so
    nobody learns which ids exist (API_DESIGN §2.3).
    """

    code = CommonErrorCode.NOT_FOUND
    status = 404
    title = "Case not found"
