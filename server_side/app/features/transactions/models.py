"""Table models of the `transactions` feature (DATA_MODEL §3.4, §10).

A model describes its table, so Alembic can compare it with the database. The
migrations create the tables. Row level security, the revokes, the sequence,
the trigger function and the triggers exist only there.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    FetchedValue,
    ForeignKey,
    Index,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, build_allowed_values_check
from app.features.transactions.constants import TransactionKind, TransactionStatus

# The database makes the number from its own sequence. The year is the year in
# Germany, not in UTC (DATA_MODEL §1).
TRANSACTION_NUMBER_DEFAULT = (
    "'TX-' || to_char(now() AT TIME ZONE 'Europe/Berlin', 'YYYY') || '-' || "
    "lpad(nextval('public.transactions_transaction_number_sequence')::text, 6, '0')"
)


class Transaction(Base):
    """One letter of a user, as it counts for limits (DATA_MODEL §3.4, §5).

    A row is never deleted: the trigger in the migration rejects every DELETE.
    The number is only a label. It can have gaps, and around New Year its year
    can differ from the year of `started_at` (MEMORY D-216).
    """

    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(
            "transaction_number ~ '^TX-[0-9]{4}-[0-9]{6}$'",
            name="transaction_number_format",
        ),
        CheckConstraint(
            build_allowed_values_check("transaction_kind", TransactionKind),
            name="transaction_kind_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("transaction_status", TransactionStatus),
            name="transaction_status_allowed_values",
        ),
        CheckConstraint(
            "(transaction_status = 'completed') = (completed_at IS NOT NULL)",
            name="completed_at_set_exactly_when_completed",
        ),
        # Explicit names: the naming convention would name only the first
        # column. Both indexes serve the monthly limits (DATA_MODEL §7).
        Index("ix_transactions_user_id_started_at", "user_id", "started_at"),
        Index(
            "ix_transactions_user_id_authority_id_started_at",
            "user_id",
            "authority_id",
            "started_at",
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the values that the database
    # sets back at once. In async code a later hidden load would raise an error.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    transaction_number: Mapped[str] = mapped_column(
        Text, unique=True, server_default=text(TRANSACTION_NUMBER_DEFAULT)
    )
    transaction_kind: Mapped[str] = mapped_column(Text)
    # The `(user_id, started_at)` index also serves this foreign key.
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    # `None` until the AI has recognised the authority.
    authority_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("authorities.id", ondelete="RESTRICT"), index=True
    )
    # T-212 creates the table `letters` and adds the foreign key (`SET NULL`).
    letter_id: Mapped[UUID | None] = mapped_column(unique=True)
    transaction_status: Mapped[str] = mapped_column(Text)
    # The upload time decides the calendar month for the limits.
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_transactions` sets this value on every
    # update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )
