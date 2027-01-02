"""Fixed values of the `billing` feature (DATA_MODEL §3.8, §11).

The same values are fixed text in the migrations. The tests compare both, so a
change here without a new migration fails.
"""

from datetime import timedelta
from enum import StrEnum

# The limits of a plan. The CHECKs of `plans` and the seed file use both.
PLAN_DISPLAY_NAME_MAX_CHARACTERS = 100
TRIAL_DURATION_MAX_DAYS = 365

# So long a user keeps the full access after a monthly payment has failed
# (decision of 2027-01-02, DATA_MODEL §5).
ACCESS_AFTER_FAILED_PAYMENT = timedelta(days=7)

# The full names of the tasks in `tasks.py`. The API sends all of them except
# `repair_payments`, and it cannot import that module.
PROCESS_STRIPE_EVENT_TASK_NAME = "app.features.billing.tasks.process_stripe_event"
REPAIR_PAYMENTS_OF_USER_TASK_NAME = "app.features.billing.tasks.repair_payments_of_user"
REPAIR_PAYMENTS_TASK_NAME = "app.features.billing.tasks.repair_payments"
END_PAYMENTS_TASK_NAME = "app.features.billing.tasks.end_payments_of_deleted_accounts"


class BillingErrorCode(StrEnum):
    """The error codes that only this feature uses (API_DESIGN §4.8)."""

    SUBSCRIPTION_ALREADY_ACTIVE = "subscription_already_active"
    PLAN_NOT_AVAILABLE = "plan_not_available"
    NO_BILLING_ACCOUNT = "no_billing_account"
    INVALID_STRIPE_SIGNATURE = "invalid_stripe_signature"


class PlanType(StrEnum):
    """Whether a plan is the free trial or costs money."""

    TRIAL = "trial"
    PAID = "paid"


class LimitScope(StrEnum):
    """What the monthly limit of a plan counts (PRD B-07)."""

    PER_AUTHORITY = "per_authority"
    TOTAL = "total"


class Currency(StrEnum):
    """The currencies of prices and invoices."""

    EUR = "EUR"


class StripeSyncStatus(StrEnum):
    """Whether Stripe knows a price already."""

    PENDING = "pending"
    SYNCED = "synced"
    FAILED = "failed"


class SubscriptionStatus(StrEnum):
    """The state of a trial or of a paid subscription.

    A trial is only `trialing` or `expired`. A paid subscription is only
    `active`, `past_due` or `canceled`.
    """

    TRIALING = "trialing"
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELED = "canceled"
    EXPIRED = "expired"


class PaymentMethodType(StrEnum):
    """How a user pays. Only the type, never a number (SECURITY §14)."""

    VISA = "visa"
    MASTERCARD = "mastercard"
    PAYPAL = "paypal"
    SEPA_DEBIT = "sepa_debit"
    # Every other type that Stripe accepts. A payment must never fail to be
    # saved because of its card brand.
    OTHER = "other"


class InvoiceStatus(StrEnum):
    """The state of an invoice, with the names of Stripe."""

    DRAFT = "draft"
    OPEN = "open"
    PAID = "paid"
    UNCOLLECTIBLE = "uncollectible"
    VOID = "void"
