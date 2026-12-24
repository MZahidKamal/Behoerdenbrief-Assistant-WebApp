"""Errors of the `knowledge` feature (API_DESIGN §3.5).

A service raises them, and the global handler turns them into Problem
Details (API_DESIGN §3.2).
"""

from app.core.exceptions import AppException, CommonErrorCode
from app.core.uploaded_file_checks import UploadedFileErrorCode
from app.features.knowledge.constants import KnowledgeErrorCode


class KnowledgeSourceNotFoundError(AppException):
    """No knowledge source has this id (API_DESIGN §3.3, §5.3)."""

    code = CommonErrorCode.NOT_FOUND
    status = 404
    title = "Knowledge source not found"


class KnowledgeSourceUrlExistsError(AppException):
    """The authority has a source with this address already (API_DESIGN §5.3).

    A double source gives double chunks in the search. The unique index of the
    table finds it (MEMORY D-218).
    """

    code = KnowledgeErrorCode.KNOWLEDGE_SOURCE_URL_EXISTS
    status = 409
    title = "Knowledge source URL exists"


class KnowledgeSourceIsProcessingError(AppException):
    """The worker reads the source now, so nobody may change it (API_DESIGN §5.3).

    Otherwise the worker could save chunks of the old content.
    """

    code = CommonErrorCode.INVALID_STATE
    status = 409
    title = "Invalid state"

    def __init__(self) -> None:
        """Build the error; its detail names the state (API_DESIGN §3.3)."""
        super().__init__("The knowledge source is in the state processing.")


class FieldNotAllowedForSourceTypeError(AppException):
    """The request has a content that this type of source never has.

    For example a text for a web page (API_DESIGN §5.3).
    """

    code = KnowledgeErrorCode.FIELD_NOT_ALLOWED_FOR_SOURCE_TYPE
    status = 422
    title = "Field not allowed for source type"


class KnowledgeSourceFileTypeError(AppException):
    """The uploaded file of a source is no PDF (API_DESIGN §5.3).

    The code is the one of the letter upload, but a letter can also be a
    picture, so the title there names more types.
    """

    code = UploadedFileErrorCode.UNSUPPORTED_FILE_TYPE
    status = 415
    title = "File is not a PDF"


class KnowledgeSourcePdfTooLongError(AppException):
    """The PDF of a source has more than 500 pages (API_DESIGN §5.3).

    It has its own code, because the text for `too_many_pages` speaks about a
    letter with 10 pages.
    """

    code = KnowledgeErrorCode.KNOWLEDGE_SOURCE_PDF_TOO_LONG
    status = 422
    title = "Knowledge source PDF too long"


class KnowledgeSourceStorageUnavailableError(AppException):
    """The file storage cannot be reached, is too slow or fails.

    Nothing was saved, so the admin can try again. The adapter has already
    written one WARNING line.
    """

    code = CommonErrorCode.SERVICE_UNAVAILABLE
    status = 503
    title = "Service unavailable"


class BrokenApplicationSettingError(Exception):
    """The database holds a value that this setting never allows.

    No request can cause it, so it is no `AppException`: the answer is
    `500 internal_error`, and the log and Sentry show it. The text names only
    the setting, not its value.
    """

    def __init__(self, setting_key: str) -> None:
        """Build the error.

        Args:
            setting_key: The name of the setting.
        """
        super().__init__(f"The saved value of the setting {setting_key} is broken.")
