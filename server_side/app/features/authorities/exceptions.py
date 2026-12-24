"""Errors of the `authorities` feature (API_DESIGN §3.5).

A service raises them, and the global handler turns them into Problem
Details (API_DESIGN §3.2).
"""

from app.core.exceptions import AppException, CommonErrorCode
from app.features.authorities.constants import AuthoritiesErrorCode


class AuthorityNotFoundError(AppException):
    """The authority is unknown or not active (API_DESIGN §4.3, §5.3).

    Both cases give the same answer, because API_DESIGN §4.3 lists one code
    for them. On admin routes, only an unknown authority gives this error.
    """

    code = AuthoritiesErrorCode.AUTHORITY_NOT_FOUND
    status = 422
    title = "Authority not found"


class AuthorityNameExistsError(AppException):
    """Another authority has this `display_name`, case ignored (API_DESIGN §5.2).

    The unique index on `lower(display_name)` finds it (MEMORY D-175).
    """

    code = AuthoritiesErrorCode.AUTHORITY_NAME_EXISTS
    status = 409
    title = "Authority name exists"


class AuthorityToChangeNotFoundError(AppException):
    """No authority has the id that an admin wants to change (API_DESIGN §5.2).

    A missing resource gives `404 not_found` (API_DESIGN §3.3).
    """

    code = CommonErrorCode.NOT_FOUND
    status = 404
    title = "Authority not found"
