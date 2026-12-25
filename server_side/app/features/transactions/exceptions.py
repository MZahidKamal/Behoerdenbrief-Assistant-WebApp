"""Errors of the `transactions` feature (API_DESIGN §3.3, §4.5)."""

from app.core.exceptions import AppException
from app.features.transactions.constants import TransactionsErrorCode


class TransactionLimitReachedError(AppException):
    """The monthly limit of the plan is used up (PRD B-07)."""

    code = TransactionsErrorCode.TRANSACTION_LIMIT_REACHED
    status = 403
    title = "Monthly transaction limit reached"
