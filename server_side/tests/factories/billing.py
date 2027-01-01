"""Factories for rows of the `billing` feature with invented data."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.features.billing.constants import (
    Currency,
    InvoiceStatus,
    LimitScope,
    PaymentMethodType,
    PlanType,
    StripeSyncStatus,
    SubscriptionStatus,
)
from app.features.billing.models import (
    Invoice,
    Plan,
    PlanPrice,
    StripeEvent,
    Subscription,
)

INVENTED_PERIOD_START = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
INVENTED_PERIOD_END = datetime(2026, 2, 4, 9, 0, tzinfo=UTC)
# A time inside the period: a cancellation, a payment or an email.
INVENTED_EVENT_TIME = datetime(2026, 1, 20, 12, 0, tzinfo=UTC)


def build_plan_column_values(
    plan_type: str = PlanType.PAID, **column_values: object
) -> dict[str, object]:
    """Build the column values of an active plan with invented data.

    Args:
        plan_type: Free trial or paid plan. A trial also gets its duration.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that this type needs.
    """
    invented_column_values: dict[str, object] = {
        "display_name": "Invented plan",
        "plan_type": plan_type,
        "trial_duration_days": 14 if plan_type == PlanType.TRIAL else None,
        "transaction_limit": 7,
        "limit_scope": LimitScope.TOTAL,
        "chat_message_limit_per_letter": 9,
        "is_active": True,
    }
    return invented_column_values | column_values


def build_plan(plan_type: str = PlanType.PAID, **column_values: object) -> Plan:
    """Build a new, unsaved `Plan` with invented data.

    Args:
        plan_type: Free trial or paid plan.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The plan. Add it to a session to save it.
    """
    return Plan(**build_plan_column_values(plan_type, **column_values))


def build_plan_price_column_values(
    plan_id: UUID,
    stripe_sync_status: str = StripeSyncStatus.PENDING,
    **column_values: object,
) -> dict[str, object]:
    """Build the column values of the current price of a plan.

    Args:
        plan_id: The id of a saved plan.
        stripe_sync_status: Whether Stripe knows the price. A synced price
            also gets an invented id of Stripe.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that this status needs.
    """
    is_synced = stripe_sync_status == StripeSyncStatus.SYNCED
    invented_column_values: dict[str, object] = {
        "plan_id": plan_id,
        "price_amount_cents": 650,
        "currency": Currency.EUR,
        "stripe_price_id": f"price_{uuid4().hex}" if is_synced else None,
        "stripe_sync_status": stripe_sync_status,
        "is_current": True,
    }
    return invented_column_values | column_values


def build_plan_price(
    plan_id: UUID,
    stripe_sync_status: str = StripeSyncStatus.PENDING,
    **column_values: object,
) -> PlanPrice:
    """Build a new, unsaved `PlanPrice` with invented data.

    Args:
        plan_id: The id of a saved plan.
        stripe_sync_status: Whether Stripe knows the price.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The price. Add it to a session to save it.
    """
    return PlanPrice(
        **build_plan_price_column_values(plan_id, stripe_sync_status, **column_values)
    )


def build_subscription_column_values(
    user_id: UUID,
    plan_id: UUID,
    plan_price_id: UUID | None = None,
    subscription_status: str | None = None,
    **column_values: object,
) -> dict[str, object]:
    """Build the column values of a trial or of a paid subscription.

    Args:
        user_id: The id of a saved user.
        plan_id: The id of a saved plan.
        plan_price_id: The id of a saved price of this plan, or `None` for a
            trial.
        subscription_status: The state. `None` means `trialing` for a trial
            and `active` for a paid subscription.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that this kind and status need.
    """
    is_trial = plan_price_id is None
    if subscription_status is None:
        subscription_status = (
            SubscriptionStatus.TRIALING if is_trial else SubscriptionStatus.ACTIVE
        )
    is_canceled = subscription_status == SubscriptionStatus.CANCELED
    invented_column_values: dict[str, object] = {
        "user_id": user_id,
        "plan_id": plan_id,
        "plan_price_id": plan_price_id,
        "is_trial": is_trial,
        "subscription_status": subscription_status,
        "stripe_subscription_id": None if is_trial else f"sub_{uuid4().hex}",
        "payment_method_type": None if is_trial else PaymentMethodType.SEPA_DEBIT,
        "current_period_start": INVENTED_PERIOD_START,
        "current_period_end": INVENTED_PERIOD_END,
        "canceled_at": INVENTED_EVENT_TIME if is_canceled else None,
        "trial_ending_email_sent_at": None,
        "trial_ending_email_next_attempt_at": None,
    }
    return invented_column_values | column_values


def build_subscription(
    user_id: UUID,
    plan_id: UUID,
    plan_price_id: UUID | None = None,
    subscription_status: str | None = None,
    **column_values: object,
) -> Subscription:
    """Build a new, unsaved `Subscription` with invented data.

    Args:
        user_id: The id of a saved user.
        plan_id: The id of a saved plan.
        plan_price_id: The id of a saved price of this plan, or `None` for a
            trial.
        subscription_status: The state, or `None` for a running one.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The subscription. Add it to a session to save it.
    """
    return Subscription(
        **build_subscription_column_values(
            user_id, plan_id, plan_price_id, subscription_status, **column_values
        )
    )


def build_invoice_column_values(
    user_id: UUID,
    subscription_id: UUID,
    invoice_status: str = InvoiceStatus.OPEN,
    **column_values: object,
) -> dict[str, object]:
    """Build the column values of an invoice with invented data.

    Args:
        user_id: The id of the user of the subscription.
        subscription_id: The id of a saved subscription.
        invoice_status: The state. A draft has no number, no date and no
            links yet. Only a paid invoice has the time of the payment.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that this status needs.
    """
    is_draft = invoice_status == InvoiceStatus.DRAFT
    is_paid = invoice_status == InvoiceStatus.PAID
    invented_column_values: dict[str, object] = {
        "user_id": user_id,
        "subscription_id": subscription_id,
        "stripe_invoice_id": f"in_{uuid4().hex}",
        "invoice_number": None if is_draft else "INVENTED-0001",
        "amount_cents": 650,
        "currency": Currency.EUR,
        "invoice_status": invoice_status,
        "hosted_invoice_url": None if is_draft else "https://example.invalid/i/1",
        "invoice_pdf_url": None if is_draft else "https://example.invalid/i/1/pdf",
        "issued_at": None if is_draft else INVENTED_PERIOD_START,
        "paid_at": INVENTED_EVENT_TIME if is_paid else None,
    }
    return invented_column_values | column_values


def build_invoice(
    user_id: UUID,
    subscription_id: UUID,
    invoice_status: str = InvoiceStatus.OPEN,
    **column_values: object,
) -> Invoice:
    """Build a new, unsaved `Invoice` with invented data.

    Args:
        user_id: The id of the user of the subscription.
        subscription_id: The id of a saved subscription.
        invoice_status: The state of the invoice.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The invoice. Add it to a session to save it.
    """
    return Invoice(
        **build_invoice_column_values(
            user_id, subscription_id, invoice_status, **column_values
        )
    )


def build_stripe_event_column_values(**column_values: object) -> dict[str, object]:
    """Build the column values of a processed Stripe event.

    Args:
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all required columns. Each call has its own id.
    """
    invented_column_values: dict[str, object] = {
        "id": f"evt_{uuid4().hex}",
        "event_type": "invoice.paid",
        "processed_at": INVENTED_EVENT_TIME,
    }
    return invented_column_values | column_values


def build_stripe_event(**column_values: object) -> StripeEvent:
    """Build a new, unsaved `StripeEvent` with invented data.

    Args:
        **column_values: Columns to set instead of the invented values.

    Returns:
        The event. Add it to a session to save it.
    """
    return StripeEvent(**build_stripe_event_column_values(**column_values))
