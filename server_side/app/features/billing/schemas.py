"""Request and response models of the `billing` feature (API_DESIGN §4.8).

They name every field that a user may see. An id of Stripe is never one of them;
only the two links to the pages of Stripe hold one.
"""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.features.billing.constants import (
    Currency,
    InvoiceStatus,
    LimitScope,
    PaymentMethodType,
    SubscriptionStatus,
)


class PlanResponse(BaseModel):
    """One plan that a user can subscribe to.

    Attributes:
        id: The plan.
        display_name: The name of the plan.
        price_amount_cents: The current price per month in cents.
        currency: The currency of the price.
        transaction_limit: The letters per month.
        limit_scope: Whether the limit counts in total or per authority.
        chat_message_limit_per_letter: The messages a user can write per letter.
    """

    id: UUID
    display_name: str
    price_amount_cents: int
    currency: Currency
    transaction_limit: int
    limit_scope: LimitScope
    chat_message_limit_per_letter: int


class PlanListResponse(BaseModel):
    """All plans that a user can subscribe to.

    Attributes:
        items: The plans, the cheapest first. Can be empty.
    """

    items: list[PlanResponse]


class SubscriptionResponse(BaseModel):
    """The trial or the paid subscription of the user.

    Attributes:
        plan_name: The name of the plan.
        is_trial: Whether it is the free trial.
        subscription_status: The state of the subscription.
        current_period_end: The end of the trial or of the paid period.
        canceled_at: When the user canceled it, or `null`. An active subscription
            with this value runs until `current_period_end`.
        access_ends_at: When a monthly payment has failed: until this moment the
            user keeps the full access. `null` in every other case, and when no
            payment was ever successful.
        payment_method_type: Only the type, never a number; `null` for a trial.
        price_amount_cents: The price that this user pays per month. It can
            differ from the current price of the plan. `null` for a trial.
        currency: The currency of the price; `null` for a trial.
    """

    plan_name: str
    is_trial: bool
    subscription_status: SubscriptionStatus
    current_period_end: datetime
    canceled_at: datetime | None
    access_ends_at: datetime | None
    payment_method_type: PaymentMethodType | None
    price_amount_cents: int | None
    currency: Currency | None


class AuthorityUsageResponse(BaseModel):
    """The letters of this month for one authority.

    Attributes:
        authority_id: The authority.
        display_name: The name of the authority.
        used_this_month: The letters that count.
        remaining_this_month: The free places, never below 0.
    """

    authority_id: UUID
    display_name: str
    used_this_month: int
    remaining_this_month: int


class UsageResponse(BaseModel):
    """The limit and the used letters of this month.

    Attributes:
        limit_scope: Whether the limit counts in total or per authority.
        transaction_limit: The letters per month, in total or per authority.
        used_this_month: All letters of this month that count.
        remaining_this_month: The free places, never below 0; `null` when the
            limit counts per authority.
        per_authority: One entry per authority with a letter this month, sorted
            by name; `null` when the limit counts in total.
        resets_on: The first day of the next month in Berlin.
    """

    limit_scope: LimitScope
    transaction_limit: int
    used_this_month: int
    remaining_this_month: int | None
    per_authority: list[AuthorityUsageResponse] | None
    resets_on: date


class SubscriptionOverviewResponse(BaseModel):
    """The plan and the usage of the user.

    Attributes:
        is_read_only: Whether the user can only read, because no plan is usable.
        subscription: The usable subscription. For a read-only account the one
            with a failed payment, or `null`.
        usage: The usage of this month; `null` for a read-only account.
        chat_message_limit_per_letter: The messages per letter; `null` for a
            read-only account.
    """

    is_read_only: bool
    subscription: SubscriptionResponse | None
    usage: UsageResponse | None
    chat_message_limit_per_letter: int | None


class CheckoutSessionRequest(BaseModel):
    """The plan that the user wants to pay for.

    Nothing else is accepted: the server decides about the price, the amount,
    the customer and the way back.

    Attributes:
        plan_id: One of the offered plans.
    """

    model_config = ConfigDict(extra="forbid")

    plan_id: UUID


class CheckoutSessionResponse(BaseModel):
    """The link to the payment page of Stripe.

    Attributes:
        checkout_url: Only for this user. The browser opens it at once.
    """

    checkout_url: str


class PortalSessionResponse(BaseModel):
    """The link to the page of Stripe where a user manages the subscription.

    Attributes:
        portal_url: Only for this user and only for a short time.
    """

    portal_url: str


class InvoiceResponse(BaseModel):
    """One invoice of the user.

    Attributes:
        id: The invoice.
        invoice_number: The number on the invoice; `null` for a draft.
        amount_cents: The amount in cents.
        currency: The currency of the amount.
        invoice_status: The state of the invoice.
        invoice_pdf_url: The link to the PDF; `null` for a draft.
        hosted_invoice_url: The link to the page of the invoice; `null` for a
            draft.
        issued_at: When the invoice was issued; `null` for a draft.
        paid_at: When it was paid; `null` when it is not paid.
    """

    id: UUID
    invoice_number: str | None
    amount_cents: int
    currency: Currency
    invoice_status: InvoiceStatus
    invoice_pdf_url: str | None
    hosted_invoice_url: str | None
    issued_at: datetime | None
    paid_at: datetime | None
