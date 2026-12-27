"""Factories for rows of the `transactions` feature with invented data."""

from datetime import UTC, datetime
from uuid import UUID

from app.features.transactions.constants import (
    TokenUsageOperationType,
    ToolCallerType,
    TransactionKind,
    TransactionStatus,
)
from app.features.transactions.models import TokenUsage, Transaction

# An invented upload time.
INVENTED_START_TIME = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)

# The operations that never belong to a transaction, and the operations that
# call the embedding model, so they have no prompt (DATA_MODEL §3.4). Written
# here a second time on purpose: the tests must not trust the app code.
OPERATIONS_WITHOUT_TRANSACTION = {"knowledge_ingestion", "mcp_query"}
EMBEDDING_OPERATIONS = {"retrieval_query", "knowledge_ingestion", "mcp_query"}


def build_transaction_column_values(
    user_id: UUID, **column_values: object
) -> dict[str, object]:
    """Build the column values of a new transaction with invented data.

    Args:
        user_id: The id of a saved user, who owns the transaction.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all required columns that have no database default.
    """
    invented_column_values: dict[str, object] = {
        "user_id": user_id,
        "transaction_kind": TransactionKind.UPLOADED_LETTER,
        "transaction_status": TransactionStatus.STARTED,
        "started_at": INVENTED_START_TIME,
    }
    return invented_column_values | column_values


def build_transaction(user_id: UUID, **column_values: object) -> Transaction:
    """Build a new, unsaved `Transaction` with invented data.

    Args:
        user_id: The id of a saved user, who owns the transaction.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The transaction. Add it to a session to save it.
    """
    return Transaction(**build_transaction_column_values(user_id, **column_values))


def build_token_usage_column_values(
    transaction_id: UUID,
    operation_type: str = TokenUsageOperationType.EXPLANATION,
    **column_values: object,
) -> dict[str, object]:
    """Build the column values of a valid token usage with invented data.

    The values fit the operation: an operation without a transaction gets no
    transaction id, and an embedding gets no prompt version and no output.

    Args:
        transaction_id: The id of a saved transaction.
        operation_type: The step that called the model.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that this operation needs.
    """
    is_embedding = operation_type in EMBEDDING_OPERATIONS
    has_transaction = operation_type not in OPERATIONS_WITHOUT_TRANSACTION
    invented_column_values: dict[str, object] = {
        "transaction_id": transaction_id if has_transaction else None,
        "operation_type": operation_type,
        "provider_name": "invented_provider",
        "model_name": "invented-model-1",
        "used_fallback": False,
        "prompt_version": None if is_embedding else f"{operation_type}_v1",
        "input_tokens": 1200,
        "output_tokens": 0 if is_embedding else 300,
        "token_counts_complete": True,
    }
    return invented_column_values | column_values


def build_token_usage(
    transaction_id: UUID,
    operation_type: str = TokenUsageOperationType.EXPLANATION,
    **column_values: object,
) -> TokenUsage:
    """Build a new, unsaved and valid `TokenUsage` with invented data.

    Args:
        transaction_id: The id of a saved transaction.
        operation_type: The step that called the model.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The token usage. Add it to a session to save it.
    """
    return TokenUsage(
        **build_token_usage_column_values(
            transaction_id, operation_type, **column_values
        )
    )


def build_llm_tool_call_column_values(
    caller_type: str, *, transaction_id: UUID, mcp_access_token_id: UUID
) -> dict[str, object]:
    """Build the column values of a valid, successful tool call.

    The values fit the caller: only our own step has a transaction, an
    operation and a round, and only MCP over HTTP has an access token. A test
    that needs a wrong row changes one value in the result.

    Args:
        caller_type: Who ran the tool.
        transaction_id: The id of a saved transaction.
        mcp_access_token_id: The id of a saved MCP access token.

    Returns:
        The values of all columns that have no database default.
    """
    is_application = caller_type == ToolCallerType.APPLICATION
    is_mcp_http = caller_type == ToolCallerType.MCP_HTTP
    invented_column_values: dict[str, object] = {
        "caller_type": caller_type,
        "transaction_id": transaction_id if is_application else None,
        "mcp_access_token_id": mcp_access_token_id if is_mcp_http else None,
        "operation_type": "chat_answer" if is_application else None,
        "tool_name": "look_up_topic",
        "round_number": 1 if is_application else None,
        "succeeded": True,
        "error_code": None,
        "duration_milliseconds": 25,
    }
    return invented_column_values
