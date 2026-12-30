"""Errors of the `notifications` feature (API_DESIGN §4.3)."""

from app.core.exceptions import AppException, CommonErrorCode


class PushSubscriptionNotFoundError(AppException):
    """The user has no push subscription with this id.

    The subscription of another user gives the same answer.
    """

    code = CommonErrorCode.NOT_FOUND
    status = 404
    title = "Push subscription not found"


class WebPushUnavailableError(AppException):
    """This server has no VAPID keys, so nobody can turn push on (MEMORY D-377)."""

    code = CommonErrorCode.SERVICE_UNAVAILABLE
    status = 503
    title = "Service unavailable"


class PushAddressTakenError(Exception):
    """The address belongs to another account, and the keys are not the same.

    The router answers as for a wrong address, so nobody learns that the address
    is known. The error holds no value.
    """
