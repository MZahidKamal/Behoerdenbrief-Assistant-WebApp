"""Database tables of the `notifications` feature (DATA_MODEL §3.1, §3.7)."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    FetchedValue,
    ForeignKey,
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


class PushSubscription(Base):
    """One browser of a user that gets push messages (DATA_MODEL §3.1).

    The address and the secret of the browser are as good as passwords: never
    log them and never show them to anybody (MEMORY D-377).
    """

    __tablename__ = "push_subscriptions"
    __table_args__ = (
        CheckConstraint(
            "char_length(endpoint_url) <= 2000", name="endpoint_url_length"
        ),
        # The lengths of 65 and 16 bytes as base64url.
        CheckConstraint("char_length(public_key) = 87", name="public_key_length"),
        CheckConstraint(
            "char_length(authentication_secret) = 22",
            name="authentication_secret_length",
        ),
        CheckConstraint(
            "char_length(device_description) BETWEEN 1 AND 200",
            name="device_description_length",
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # Unique: a browser belongs to one user at a time.
    endpoint_url: Mapped[str] = mapped_column(Text, unique=True)
    public_key: Mapped[str] = mapped_column(Text)
    authentication_secret: Mapped[str] = mapped_column(Text)
    device_description: Mapped[str | None] = mapped_column(Text)
    last_successful_push_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_push_subscriptions` sets this value on every
    # update. So it is also the last time of a save or of a sent message, and
    # the limit of the devices uses it.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )
