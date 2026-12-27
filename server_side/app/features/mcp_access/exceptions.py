"""Errors of the `mcp_access` feature (API_DESIGN §3.3, §5.9)."""

from app.core.exceptions import AppException, CommonErrorCode


class McpAccessTokenRefusedError(Exception):
    """A client sent a text that is no valid access token.

    Unknown, revoked and expired tokens and texts in a wrong form give this same
    error. It never tells the reason, so a stranger learns nothing (SECURITY
    §10a.2). The MCP endpoint decides on the answer to the client.
    """

    def __init__(self) -> None:
        """Set a text without a value and without a reason."""
        super().__init__("The MCP access token is not valid.")


class McpAccessTokenNotFoundError(AppException):
    """No access token has this id (API_DESIGN §3.3)."""

    code = CommonErrorCode.NOT_FOUND
    status = 404
    title = "MCP access token not found"


class McpAccessTokenAlreadyRevokedError(AppException):
    """The access token was revoked before (API_DESIGN §5.9)."""

    code = CommonErrorCode.INVALID_STATE
    status = 409
    title = "Invalid state"

    def __init__(self) -> None:
        """Build the error; its detail names the state (API_DESIGN §3.3)."""
        super().__init__("The MCP access token is already revoked.")
