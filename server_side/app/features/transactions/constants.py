"""Fixed values of the `transactions` feature (DATA_MODEL §3.4, §10).

The values match the CHECK constraints of the tables. Tests compare them with
the database (`tests/integration/features/transactions/`).
"""

from datetime import timedelta
from enum import StrEnum
from typing import Final


class TransactionKind(StrEnum):
    """What the user started: an uploaded or a composed letter (PRD C-04)."""

    UPLOADED_LETTER = "uploaded_letter"
    COMPOSED_LETTER = "composed_letter"


class TransactionStatus(StrEnum):
    """The state of a transaction (DATA_MODEL §3.4, §11).

    A failed transaction does not count towards the monthly limit.
    """

    STARTED = "started"
    COMPLETED = "completed"
    FAILED = "failed"


# What counts towards the monthly limit (DATA_MODEL §5). A composed letter counts
# like an uploaded one, because its AI work costs the same (MEMORY D-384). A new
# kind counts only when it is added here.
COUNTED_TRANSACTION_STATUSES: Final = (
    TransactionStatus.STARTED,
    TransactionStatus.COMPLETED,
)
COUNTED_TRANSACTION_KINDS: Final = (
    TransactionKind.UPLOADED_LETTER,
    TransactionKind.COMPOSED_LETTER,
)


# How long a short own transaction waits for a lock when it saves the cost of a
# search or of a tool-calling loop. A caller that holds a lock on the transaction
# row waits for that work itself, so without this limit both would wait for ever
# (MEMORY D-333).
TOKEN_USAGE_LOCK_TIMEOUT: Final = timedelta(seconds=5)


class TransactionsErrorCode(StrEnum):
    """The error codes of the `transactions` feature (API_DESIGN §3.5)."""

    TRANSACTION_LIMIT_REACHED = "transaction_limit_reached"


class TokenUsageOperationType(StrEnum):
    """The step that called a model (DATA_MODEL §3.4, RAG §6, §7.1).

    The last three call the embedding model, so they have no prompt version
    and no output tokens. The reply chat and the letter chat both use
    `CHAT_ANSWER`; their prompt versions tell them apart (MEMORY D-216).
    """

    LETTER_READING = "letter_reading"
    TRANSLATION = "translation"
    AUTHORITY_RECOGNITION = "authority_recognition"
    EXPLANATION = "explanation"
    REPLY_PREVIEW = "reply_preview"
    CHAT_ANSWER = "chat_answer"
    GERMAN_LETTER = "german_letter"
    RETRIEVAL_QUERY = "retrieval_query"
    KNOWLEDGE_INGESTION = "knowledge_ingestion"
    MCP_QUERY = "mcp_query"


class ToolCallerType(StrEnum):
    """Who ran a tool (DATA_MODEL §3.4).

    `APPLICATION` is a step of our own AI. The other two are the MCP server:
    over HTTP with an access token, or as a local process without one.
    """

    APPLICATION = "application"
    MCP_HTTP = "mcp_http"
    MCP_LOCAL = "mcp_local"


class ToolCallOperationType(StrEnum):
    """The steps of our own AI that have tools (ARCHITECTURE §7.11).

    The values are the same as in `TokenUsageOperationType`.
    """

    AUTHORITY_RECOGNITION = "authority_recognition"
    CHAT_ANSWER = "chat_answer"
