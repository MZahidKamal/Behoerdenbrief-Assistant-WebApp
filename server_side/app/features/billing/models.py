"""Table models of the `billing` feature (DATA_MODEL §3.8, §10).

A model describes its table, so Alembic can compare it with the database. The
migrations create the tables. Row level security, the revokes and the triggers
exist only there.

No table holds card or bank data (SECURITY §14).
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    FetchedValue,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, build_allowed_values_check
from app.features.billing.constants import (
    PLAN_DISPLAY_NAME_MAX_CHARACTERS,
    TRIAL_DURATION_MAX_DAYS,
    Currency,
    InvoiceStatus,
    LimitScope,
    PaymentMethodType,
    PlanType,
    StripeSyncStatus,
    SubscriptionStatus,
)


class Plan(Base):
    """One plan with its limits: the free trial or a paid plan (DATA_MODEL §3.8).

    A plan is never deleted, only deactivated, and its type never changes. A
    trigger in the migration rejects every DELETE. Another one rejects every
    UPDATE that names `plan_type`, also with the old value.
    """

    __tablename__ = "plans"
    __table_args__ = (
        CheckConstraint(
            "char_length(display_name) "
            f"BETWEEN 1 AND {PLAN_DISPLAY_NAME_MAX_CHARACTERS}",
            name="display_name_length",
        ),
        CheckConstraint(
            "display_name = btrim(display_name)", name="display_name_trimmed"
        ),
        CheckConstraint(
            build_allowed_values_check("plan_type", PlanType),
            name="plan_type_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("limit_scope", LimitScope),
            name="limit_scope_allowed_values",
        ),
        CheckConstraint(
            "(trial_duration_days IS NOT NULL) = (plan_type = 'trial')",
            name="trial_duration_days_set_exactly_for_trial",
        ),
        CheckConstraint(
            f"trial_duration_days BETWEEN 1 AND {TRIAL_DURATION_MAX_DAYS}",
            name="trial_duration_days_in_range",
        ),
        CheckConstraint(
            "transaction_limit >= 1", name="transaction_limit_at_least_one"
        ),
        CheckConstraint(
            "chat_message_limit_per_letter >= 0",
            name="chat_message_limit_per_letter_not_negative",
        ),
        # Stripe never sees the free trial.
        CheckConstraint(
            "stripe_product_id IS NULL OR plan_type = 'paid'",
            name="stripe_product_id_only_for_paid",
        ),
        # At most one active trial plan. Every row of this index has the same
        # type, so a second row is refused.
        Index(
            "uq_plans_plan_type_active_trial",
            "plan_type",
            unique=True,
            postgresql_where=text("plan_type = 'trial' AND is_active"),
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the values that the database
    # sets back at once. In async code a later hidden load would raise an error.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    display_name: Mapped[str] = mapped_column(Text)
    plan_type: Mapped[str] = mapped_column(Text)
    trial_duration_days: Mapped[int | None] = mapped_column(Integer)
    # Transactions per calendar month in Germany (PRD B-08).
    transaction_limit: Mapped[int] = mapped_column(Integer)
    limit_scope: Mapped[str] = mapped_column(Text)
    chat_message_limit_per_letter: Mapped[int] = mapped_column(Integer)
    # `None` until the worker has created the product in Stripe (T-303).
    stripe_product_id: Mapped[str | None] = mapped_column(Text, unique=True)
    is_active: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_plans` sets this value on every update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )


class PlanPrice(Base):
    """One price of a plan (DATA_MODEL §3.8, §5).

    A new price is a new row, so existing subscribers keep their old price. A
    trigger in the migration rejects a change of the plan, the amount and the
    currency. Another one rejects every DELETE.
    """

    __tablename__ = "plan_prices"
    __table_args__ = (
        CheckConstraint("price_amount_cents > 0", name="price_amount_cents_positive"),
        CheckConstraint(
            build_allowed_values_check("currency", Currency),
            name="currency_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("stripe_sync_status", StripeSyncStatus),
            name="stripe_sync_status_allowed_values",
        ),
        CheckConstraint(
            "(stripe_price_id IS NOT NULL) = (stripe_sync_status = 'synced')",
            name="stripe_price_id_set_exactly_when_synced",
        ),
        # Explicit name: the naming convention would name only the first
        # column. The subscriptions refer to this pair, so a price always
        # belongs to the plan of its subscription.
        UniqueConstraint("id", "plan_id", name="uq_plan_prices_id_plan_id"),
        Index(
            "uq_plan_prices_plan_id_current",
            "plan_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
        # The worker looks for the prices that Stripe does not know yet.
        Index(
            "ix_plan_prices_stripe_sync_status",
            "stripe_sync_status",
            postgresql_where=text("stripe_sync_status = 'pending'"),
        ),
    )

    # `eager_defaults`: INSERT reads the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("plans.id", ondelete="RESTRICT"), index=True
    )
    price_amount_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(Text)
    stripe_price_id: Mapped[str | None] = mapped_column(Text, unique=True)
    stripe_sync_status: Mapped[str] = mapped_column(Text)
    is_current: Mapped[bool]
    # No `updated_at`, although three columns can change (DATA_MODEL §1).
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class Subscription(Base):
    """The trial of a user, or one paid subscription (DATA_MODEL §3.8, §5).

    Both are separate rows: a trial never turns into a paid row, and a row never
    moves to another user or gets deleted. Otherwise a user could get a second
    trial. A trigger in the migration rejects every DELETE. Another one rejects
    every UPDATE that names `user_id` or `is_trial`, also with the old value.

    The database accepts two running paid subscriptions of one user. Stripe
    could have taken the money already, and then our record must not be refused.
    """

    __tablename__ = "subscriptions"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("subscription_status", SubscriptionStatus),
            name="subscription_status_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("payment_method_type", PaymentMethodType),
            name="payment_method_type_allowed_values",
        ),
        CheckConstraint(
            "is_trial = (subscription_status IN ('trialing', 'expired'))",
            name="subscription_status_fits_is_trial",
        ),
        # One rule per column, so an error names the exact rule.
        CheckConstraint(
            "(plan_price_id IS NULL) = is_trial",
            name="plan_price_id_set_exactly_for_paid",
        ),
        CheckConstraint(
            "(stripe_subscription_id IS NULL) = is_trial",
            name="stripe_subscription_id_set_exactly_for_paid",
        ),
        CheckConstraint(
            "payment_method_type IS NULL OR NOT is_trial",
            name="payment_method_type_only_for_paid",
        ),
        CheckConstraint(
            "canceled_at IS NULL OR NOT is_trial", name="canceled_at_only_for_paid"
        ),
        CheckConstraint(
            "trial_ending_email_sent_at IS NULL OR is_trial",
            name="trial_ending_email_sent_at_only_for_trial",
        ),
        # A shorter end than the rule above: a name in Postgres has at most 63
        # characters.
        CheckConstraint(
            "trial_ending_email_next_attempt_at IS NULL OR is_trial",
            name="trial_ending_email_next_attempt_at_only_trial",
        ),
        # Not the other way round: a user can cancel to the end of the period,
        # and until then the subscription is active.
        CheckConstraint(
            "subscription_status <> 'canceled' OR canceled_at IS NOT NULL",
            name="canceled_has_canceled_at",
        ),
        CheckConstraint(
            "past_due_since IS NULL OR subscription_status = 'past_due'",
            name="past_due_since_only_for_past_due",
        ),
        CheckConstraint(
            "current_period_end > current_period_start",
            name="current_period_end_after_start",
        ),
        # One foreign key over both columns: the price always belongs to the
        # plan. Without a price (trial) Postgres does not check this key, so
        # the plan has its own key too.
        ForeignKeyConstraint(
            ["plan_price_id", "plan_id"],
            ["plan_prices.id", "plan_prices.plan_id"],
            ondelete="RESTRICT",
        ),
        # Explicit names: the naming convention would name only the first
        # column. The invoices refer to this pair, so an invoice always has
        # the user of its subscription.
        UniqueConstraint("id", "user_id", name="uq_subscriptions_id_user_id"),
        Index(
            "uq_subscriptions_user_id_trial",
            "user_id",
            unique=True,
            postgresql_where=text("is_trial"),
        ),
        # The daily trial jobs.
        Index(
            "ix_subscriptions_subscription_status_current_period_end",
            "subscription_status",
            "current_period_end",
        ),
        # The read-only check. It also serves the foreign key to the user.
        Index(
            "ix_subscriptions_user_id_subscription_status",
            "user_id",
            "subscription_status",
        ),
        # Both foreign keys to the plan and to its price.
        Index("ix_subscriptions_plan_id_plan_price_id", "plan_id", "plan_price_id"),
    )

    # `eager_defaults`: INSERT and UPDATE read the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    plan_id: Mapped[UUID] = mapped_column(ForeignKey("plans.id", ondelete="RESTRICT"))
    plan_price_id: Mapped[UUID | None] = mapped_column()
    is_trial: Mapped[bool]
    subscription_status: Mapped[str] = mapped_column(Text)
    stripe_subscription_id: Mapped[str | None] = mapped_column(Text, unique=True)
    payment_method_type: Mapped[str | None] = mapped_column(Text)
    current_period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The end of the trial or of the paid period.
    current_period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # On an active row: the user has canceled to the end of the period.
    canceled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When a failed payment began. Empty on a row with a failed payment means that no
    # payment was ever successful. Then the user has no access.
    past_due_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Prevents a second email about the end of the trial.
    trial_ending_email_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    # Before this time no run tries the email. A run that works on the trial now
    # sets it, and a refused email moves it to the end of the trial. Empty means
    # that the email can be tried.
    trial_ending_email_next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_subscriptions` sets this value on every
    # update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )


class Invoice(Base):
    """One invoice that Stripe created (DATA_MODEL §3.8, §5).

    A row is never deleted and always stays with its user and its subscription.
    A trigger in the migration rejects every DELETE. Another one rejects every
    UPDATE that names `user_id` or `subscription_id`, also with the old value.
    """

    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("amount_cents >= 0", name="amount_cents_not_negative"),
        CheckConstraint(
            build_allowed_values_check("currency", Currency),
            name="currency_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("invoice_status", InvoiceStatus),
            name="invoice_status_allowed_values",
        ),
        # The app shows both as links. Only printable ASCII characters without
        # the space (`!` to `~`), as for `knowledge_sources.source_url`.
        CheckConstraint(
            "hosted_invoice_url ~ '^https://[!-~]+$'", name="hosted_invoice_url_format"
        ),
        CheckConstraint(
            "invoice_pdf_url ~ '^https://[!-~]+$'", name="invoice_pdf_url_format"
        ),
        CheckConstraint(
            "(paid_at IS NOT NULL) = (invoice_status = 'paid')",
            name="paid_at_set_exactly_when_paid",
        ),
        # Stripe gives the number when it finalizes the draft.
        CheckConstraint(
            "invoice_number IS NOT NULL OR invoice_status = 'draft'",
            name="invoice_number_missing_only_for_draft",
        ),
        CheckConstraint(
            "issued_at IS NOT NULL OR invoice_status = 'draft'",
            name="issued_at_missing_only_for_draft",
        ),
        # One foreign key over both columns: an invoice can never show up for
        # another user than the one of its subscription.
        ForeignKeyConstraint(
            ["subscription_id", "user_id"],
            ["subscriptions.id", "subscriptions.user_id"],
            ondelete="RESTRICT",
        ),
        # The invoice list of a user. It also serves the foreign key.
        Index("ix_invoices_user_id_issued_at", "user_id", "issued_at"),
    )

    # `eager_defaults`: INSERT and UPDATE read the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    subscription_id: Mapped[UUID] = mapped_column(index=True)
    stripe_invoice_id: Mapped[str] = mapped_column(Text, unique=True)
    invoice_number: Mapped[str | None] = mapped_column(Text)
    amount_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(Text)
    invoice_status: Mapped[str] = mapped_column(Text)
    hosted_invoice_url: Mapped[str | None] = mapped_column(Text)
    invoice_pdf_url: Mapped[str | None] = mapped_column(Text)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_invoices` sets this value on every update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )


class StripeEvent(Base):
    """One event of Stripe that the webhook has processed (DATA_MODEL §3.8).

    The primary key makes sure that an event counts only once. There is no
    column for the content of an event, because it holds personal data.

    The triggers in the migration reject every UPDATE, and a DELETE before the
    row is 1 year old.
    """

    __tablename__ = "stripe_events"
    __table_args__ = (
        CheckConstraint("id <> ''", name="id_not_empty"),
        CheckConstraint("event_type <> ''", name="event_type_not_empty"),
    )

    # `eager_defaults`: INSERT reads the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    # The id that Stripe gave the event, for example `evt_…`.
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    event_type: Mapped[str] = mapped_column(Text)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
