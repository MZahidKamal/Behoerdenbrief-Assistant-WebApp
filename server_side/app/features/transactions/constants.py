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
