"""Query values and response models of the admin lists (API_DESIGN §5.6 to §5.8).

The response models name every field that an admin may see. An address, a date of
birth, letter content and an id or link of Stripe are never one of them.
"""

from datetime import datetime
from typing import Annotated, Any, Final
from uuid import UUID

from pydantic import AfterValidator, BaseModel
from pydantic_core import PydanticCustomError

from app.core.exceptions import FieldErrorCode
from app.core.schema_validators import refuse_nul_character
from app.features.admin.constants import AdminAuditActionType
from app.features.billing.constants import (
    Currency,
    InvoiceStatus,
    PaymentMethodType,
    SubscriptionStatus,
)
from app.features.transactions.constants import TransactionStatus
from app.features.users.constants import AccountStatus

SEARCH_TEXT_MIN_LENGTH: Final = 2
# The longest email address (DATA_MODEL §3.1).
SEARCH_TEXT_MAX_LENGTH: Final = 254
# The longest name of a table in Postgres.
TABLE_NAME_MAX_LENGTH: Final = 63


def _normalise_search_text(text: str) -> str | None:
    # No message repeats the text: it can be an email address (SECURITY §15).
    search_text = refuse_nul_character(text).strip().lower()
    if not search_text:
        return None
    if len(search_text) < SEARCH_TEXT_MIN_LENGTH:
        raise PydanticCustomError(
            FieldErrorCode.TOO_SHORT, "The search text must have at least 2 characters."
        )
    if len(search_text) > SEARCH_TEXT_MAX_LENGTH:
        raise PydanticCustomError(
            FieldErrorCode.TOO_LONG, "The search text must have at most 254 characters."
        )
    return search_text


def _check_table_name(text: str) -> str:
    if len(refuse_nul_character(text)) > TABLE_NAME_MAX_LENGTH:
        raise PydanticCustomError(
            FieldErrorCode.TOO_LONG, "The table name must have at most 63 characters."
        )
    return text


# In small letters and without spaces at the ends; an empty text is no search.
SearchText = Annotated[str, AfterValidator(_normalise_search_text)]
TableName = Annotated[str, AfterValidator(_check_table_name)]


class AdminTransactionAuthorityResponse(BaseModel):
    """The authority of a transaction.

    Attributes:
        id: The authority id.
        display_name: The name of the authority.
    """

    id: UUID
    display_name: str


class AdminTransactionResponse(BaseModel):
    """One transaction, without its user and its letter.

    Attributes:
        transaction_number: The number that the user sees too.
        authority: The authority; `null` when none is known.
        transaction_status: The state of the transaction.
        input_tokens: The tokens that the models read.
        output_tokens: The tokens that the models wrote.
        token_counts_complete: `false` when the count of a model call is
            missing. Then the real numbers are higher.
        started_at: When the work started.
        completed_at: When it was completed; `null` before that.
    """

    transaction_number: str
    authority: AdminTransactionAuthorityResponse | None
    transaction_status: TransactionStatus
    input_tokens: int
    output_tokens: int
    token_counts_complete: bool
    started_at: datetime
    completed_at: datetime | None


class AdminUserResponse(BaseModel):
    """One account with its plan and its usage.

    Attributes:
        user_id: The account.
        customer_number: The number that the user sees too.
        email: The email address; `null` for a purged account.
        first_name: The first name; `null` for a purged account.
        last_name: The last name; `null` for a purged account.
        account_status: The state of the account.
        subscription_status: The status of the usable subscription, else of the
            one with a failed payment, else of the one that ends last; `null`
            only for a user who never had one. A trial that is over is
            `expired`.
        transaction_count: All transactions, in any status.
        download_count: The locked reply versions of letters that still exist.
        created_at: When the account was created.
    """

    user_id: UUID
    customer_number: str
    email: str | None
    first_name: str | None
    last_name: str | None
    account_status: AccountStatus
    subscription_status: SubscriptionStatus | None
    transaction_count: int
    download_count: int
    created_at: datetime


class AdminInvoiceResponse(BaseModel):
    """One invoice of any user.

    Attributes:
        invoice_number: The number on the invoice; `null` for a draft.
        customer_number: The number of the user.
        amount_cents: The amount in cents.
        currency: The currency of the amount.
        invoice_status: The state of the invoice.
        payment_method_type: Only the type, from the subscription of the
            invoice; `null` when it is not known.
        issued_at: When the invoice was issued; `null` for a draft.
        paid_at: When it was paid; `null` when it is not paid.
    """

    invoice_number: str | None
    customer_number: str
    amount_cents: int
    currency: Currency
    invoice_status: InvoiceStatus
    payment_method_type: PaymentMethodType | None
    issued_at: datetime | None
    paid_at: datetime | None


class AdminAuditLogResponse(BaseModel):
    """One entry of the audit log.

    Attributes:
        id: The entry.
        admin_user_id: The admin who acted, as the filter of the list needs it.
        admin_customer_number: The number of the admin who acted.
        action_type: What the admin did.
        target_table: The changed or viewed table.
        target_id: The changed or viewed row; `null` for the view of a list.
        change_details: The changed fields with their old and new values;
            `null` when nothing changed.
        created_at: When it happened.
    """

    id: UUID
    admin_user_id: UUID
    admin_customer_number: str
    action_type: AdminAuditActionType
    target_table: str
    target_id: str | None
    change_details: dict[str, Any] | None
    created_at: datetime
