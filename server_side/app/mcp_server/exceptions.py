"""Why the endpoint `/mcp` refuses a request (API_DESIGN §6).

These are the errors before the SDK sees the request. Each one becomes Problem
Details. The texts are fixed, so none can repeat what the client has sent.
"""

from enum import StrEnum
from types import MappingProxyType

from app.core.exceptions import AppException, CommonErrorCode


class McpEndpointErrorCode(StrEnum):
    """The error codes that only `/mcp` has."""

    INVALID_MCP_ACCESS_TOKEN = "invalid_mcp_access_token"  # noqa: S105  (a code)
    BROWSER_ORIGIN_NOT_ALLOWED = "browser_origin_not_allowed"


class BrowserOriginNotAllowedError(AppException):
    """The request has an `Origin` header, so a browser sends it."""

    code = McpEndpointErrorCode.BROWSER_ORIGIN_NOT_ALLOWED
    status = 403
    title = "Browser origin not allowed"


class InvalidMcpAccessTokenError(AppException):
    """The request has no valid access token.

    A missing, wrong, revoked and expired token give this same answer, so a
    stranger learns nothing (SECURITY §10a.2).
    """

    code = McpEndpointErrorCode.INVALID_MCP_ACCESS_TOKEN
    status = 401
    title = "Invalid MCP access token"
    headers = MappingProxyType({"WWW-Authenticate": "Bearer"})


class McpRequestTooLargeError(AppException):
    """The body is larger than `MAXIMUM_MCP_BODY_BYTES`."""

    code = CommonErrorCode.REQUEST_TOO_LARGE
    status = 413
    title = "Request too large"


class McpRequestTooSlowError(AppException):
    """The body did not arrive in time."""

    code = CommonErrorCode.REQUEST_TIMEOUT
    status = 400
    title = "Request timeout"


class McpRequestIncompleteError(AppException):
    """The client went away before the end of the body. Nobody reads this."""

    code = CommonErrorCode.MALFORMED_REQUEST
    status = 400
    title = "Malformed request"
