"""The expected errors of the `downloads` feature (API_DESIGN §4.7)."""

from app.core.exceptions import AppException, CommonErrorCode
from app.features.downloads.constants import DownloadsErrorCode


class DownloadTokenInvalidError(AppException):
    """No file can be given out for this token.

    The token is unknown, expired, used or no token at all, or its file does
    not exist any more. The answer is the same in every case, so nobody can
    learn which case it was.
    """

    code = DownloadsErrorCode.DOWNLOAD_TOKEN_INVALID
    status = 404
    title = "Download token invalid"


class DownloadStorageUnavailableError(AppException):
    """The file storage cannot be reached, is too slow or fails.

    The token is used up. The frontend asks for a new one each time
    (API_DESIGN §4.7). The adapter has already written one WARNING line.
    """

    code = CommonErrorCode.SERVICE_UNAVAILABLE
    status = 503
    title = "Service unavailable"
