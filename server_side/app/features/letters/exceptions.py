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


class InvalidLetterStateError(AppException):
    """The action does not fit the state of the letter (API_DESIGN §3.3).

    Args:
        processing_status: The state that the letter has now. The answer names
            it, so the frontend can load the letter again.
    """

    code = CommonErrorCode.INVALID_STATE
    status = 409
    title = "Invalid state"

    def __init__(self, processing_status: str) -> None:
        super().__init__(f"The letter is in the state {processing_status}.")


class PageCannotBeShownError(AppException):
    """The page has a file type that most browsers cannot show (HEIC)."""

    code = CommonErrorCode.INVALID_STATE
    status = 409
    title = "Invalid state"

    def __init__(self) -> None:
        super().__init__("Browsers cannot show the file type of this page.")


class LetterStorageUnavailableError(AppException):
    """The files could not be stored, so there is no letter.

    The upload does not count for the monthly limit. The user can try again.
    """

    code = CommonErrorCode.SERVICE_UNAVAILABLE
    status = 503
    title = "Service unavailable"
