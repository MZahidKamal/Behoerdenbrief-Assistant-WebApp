"""Errors of the `letters` feature (API_DESIGN §3.3, §4.5)."""

from app.core.exceptions import AppException, CommonErrorCode
from app.features.letters.constants import LettersErrorCode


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


class LetterKeyInUseError(AppException):
    """The `Idempotency-Key` belongs to a letter of the other kind.

    One key of a user makes only one letter. An upload never answers with a
    letter from a case, and a letter from a case never with an upload. The error
    does not show the key.
    """

    code = CommonErrorCode.INVALID_STATE
    status = 409
    title = "Invalid state"

    def __init__(self) -> None:
        super().__init__("The Idempotency-Key belongs to another kind of letter.")


class CaseAuthorityNotActiveError(AppException):
    """The app does not support the authority of the case any more.

    The case stays readable, but there are no current sources for a new letter.
    """

    code = CommonErrorCode.INVALID_STATE
    status = 409
    title = "Invalid state"

    def __init__(self) -> None:
        super().__init__("The authority of the case is not active.")


class HeaderMissingError(AppException):
    """The letter has no header version that somebody could read or change.

    A ready letter normally has one. The state is the reason, so the answer has
    the same code as for a letter that is not ready.
    """

    code = CommonErrorCode.INVALID_STATE
    status = 409
    title = "Invalid state"

    def __init__(self) -> None:
        super().__init__("The letter has no header.")


class HeaderAlreadyConfirmedError(AppException):
    """The letter has a confirmed header version already."""

    code = LettersErrorCode.HEADER_ALREADY_CONFIRMED
    status = 409
    title = "Header already confirmed"


class HeaderVersionLimitReachedError(AppException):
    """The letter has the largest allowed number of header versions."""

    code = LettersErrorCode.HEADER_VERSION_LIMIT_REACHED
    status = 409
    title = "Header version limit reached"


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
