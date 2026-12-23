"""Factories for `mcp_access_tokens` rows with invented data (RULES §10.2)."""

import hashlib
from uuid import UUID, uuid4

from app.features.mcp_access.models import McpAccessToken


def build_mcp_access_token_column_values(
    created_by_admin_user_id: UUID, **column_values: object
) -> dict[str, object]:
    """Build the column values of a new MCP access token with invented data.

    Each call invents a new token text, so two rows never clash on the unique
    hash. The token text itself is thrown away, as in the real app.

    Args:
        created_by_admin_user_id: The id of a saved user.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all required columns that have no database default.
    """
    invented_token = uuid4().hex
    invented_column_values: dict[str, object] = {
        "partner_name": "Invented Advice Centre",
        "token_hash": hashlib.sha256(invented_token.encode()).hexdigest(),
        "token_prefix": invented_token[:8],
        "created_by_admin_user_id": created_by_admin_user_id,
    }
    return invented_column_values | column_values


def build_mcp_access_token(
    created_by_admin_user_id: UUID, **column_values: object
) -> McpAccessToken:
    """Build a new, unsaved `McpAccessToken` with invented data.

    Args:
        created_by_admin_user_id: The id of a saved user.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The access token row. Add it to a session to save it.
    """
    return McpAccessToken(
        **build_mcp_access_token_column_values(
            created_by_admin_user_id, **column_values
        )
    )
