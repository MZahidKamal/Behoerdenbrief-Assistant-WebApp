"""Errors of the `knowledge` feature (API_DESIGN §3.5).

A service raises them, and the global handler turns them into Problem
Details (API_DESIGN §3.2).
"""

from app.core.exceptions import AppException, CommonErrorCode


class KnowledgeSourceNotFoundError(AppException):
    """No knowledge source has this id (API_DESIGN §3.3, §5.3)."""

    code = CommonErrorCode.NOT_FOUND
    status = 404
    title = "Knowledge source not found"
