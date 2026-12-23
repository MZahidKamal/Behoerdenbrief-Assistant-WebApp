"""Fixed values of the `transactions` feature (DATA_MODEL §3.4, §10).

The values match the CHECK constraints of the tables. Tests compare them with
the database (`tests/integration/features/transactions/`).
"""

from enum import StrEnum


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
