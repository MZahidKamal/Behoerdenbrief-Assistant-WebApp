"""Database table of the `notifications` feature (DATA_MODEL §3.7)."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    FetchedValue,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, build_allowed_values_check
from app.features.notifications.constants import ReminderStatus


class Reminder(Base):
    """One day on which a user is reminded of the deadline of a letter.

    A trigger refuses every change of a sent or canceled row, because such a
    change could send the user a second message (MEMORY D-228).
    """

    __tablename__ = "reminders"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("reminder_status", ReminderStatus),
            name="reminder_status_allowed_values",
        ),
        CheckConstraint(
            "(sent_at IS NOT NULL) = (reminder_status = 'sent')",
            name="sent_at_set_exactly_when_sent",
        ),
        # The pair must exist in `letters`. So the owner of a reminder is always
        # the owner of its letter.
        ForeignKeyConstraint(
            ["letter_id", "user_id"],
            ["letters.id", "letters.user_id"],
            name="fk_reminders_letter_id_letters",
            ondelete="CASCADE",
        ),
        # Explicit name: the naming convention would name only the first
        # column. The index of this rule also serves the foreign key.
        UniqueConstraint(
            "letter_id", "remind_on", name="uq_reminders_letter_id_remind_on"
        ),
        # The daily job reads only scheduled rows, and old rows stay for years.
        Index(
            "ix_reminders_remind_on",
            "remind_on",
            postgresql_where=text("reminder_status = 'scheduled'"),
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the values that the database
    # sets back at once. In async code a later hidden load would raise an error.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    letter_id: Mapped[UUID] = mapped_column()
    user_id: Mapped[UUID] = mapped_column()
    # A calendar day in Germany.
    remind_on: Mapped[date] = mapped_column(Date)
    reminder_status: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_reminders` sets this value on every update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )
