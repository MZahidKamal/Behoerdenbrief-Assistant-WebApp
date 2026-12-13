"""Table models of the `users` feature (DATA_MODEL §3.1, §10).

A model describes its table, so Alembic can compare it with the database. The
migration `add_users_table` creates the table. Row level security, the
revoke, the trigger and the customer number sequence exist only there.
"""

from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    FetchedValue,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.features.users.constants import AccountStatus, UserRole

# The database makes the customer number from its own sequence (DATA_MODEL §1).
CUSTOMER_NUMBER_DEFAULT = (
    "'C-' || lpad(nextval('public.users_customer_number_sequence')::text, 6, '0')"
)


def _build_allowed_values_check(column_name: str, allowed_values: type[StrEnum]) -> str:
    # For example: role IN ('user', 'admin').
    quoted_values = ", ".join(f"'{allowed_value}'" for allowed_value in allowed_values)
    return f"{column_name} IN ({quoted_values})"


class User(Base):
    """One account. `id` is the Supabase Auth user id (DATA_MODEL §3.1).

    There is no foreign key to `auth.users`: a purged account outlives its
    Supabase Auth user (DATA_MODEL §4). Columns that end with `_encrypted`
    hold values from `core/encryption.py`, never plain text.
    """

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "customer_number ~ '^C-[0-9]{6}$'", name="customer_number_format"
        ),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint("char_length(email) <= 254", name="email_length"),
        CheckConstraint(
            f"account_status = '{AccountStatus.PURGED}' OR (email IS NOT NULL "
            "AND first_name_encrypted IS NOT NULL "
            "AND last_name_encrypted IS NOT NULL "
            "AND date_of_birth_encrypted IS NOT NULL)",
            name="identity_data_present_when_not_purged",
        ),
        CheckConstraint(
            f"account_status = '{AccountStatus.PURGED}' OR identity_hash IS NOT NULL",
            name="identity_hash_present_when_not_purged",
        ),
        CheckConstraint("previous_user_id <> id", name="previous_user_not_self"),
        CheckConstraint(
            _build_allowed_values_check("account_status", AccountStatus),
            name="account_status_allowed_values",
        ),
        CheckConstraint(
            _build_allowed_values_check("role", UserRole),
            name="role_allowed_values",
        ),
        CheckConstraint(
            "cardinality(reminder_days_before_deadline) >= 1 "
            "AND array_position(reminder_days_before_deadline, NULL) IS NULL "
            "AND 1 <= ALL (reminder_days_before_deadline) "
            "AND 60 >= ALL (reminder_days_before_deadline)",
            name="reminder_days_before_deadline_valid",
        ),
        # Only deleted accounts wait for the purge job (DATA_MODEL §7).
        Index(
            "ix_users_identity_data_retained_until",
            "identity_data_retained_until",
            postgresql_where=text(f"account_status = '{AccountStatus.DELETED}'"),
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the values that the database
    # sets (defaults, the `updated_at` trigger) back at once. In async code a
    # later hidden load would raise an error.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(primary_key=True)
    customer_number: Mapped[str] = mapped_column(
        Text, unique=True, server_default=text(CUSTOMER_NUMBER_DEFAULT)
    )
    email: Mapped[str | None] = mapped_column(Text, unique=True)
    first_name_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    last_name_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    date_of_birth_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    identity_hash: Mapped[str | None] = mapped_column(Text, unique=True)
    previous_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    address_line_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    postal_code_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    city_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    account_status: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text, server_default=text(f"'{UserRole.USER}'"))
    stripe_customer_id: Mapped[str | None] = mapped_column(Text, unique=True)
    reminder_email_enabled: Mapped[bool] = mapped_column(server_default=text("true"))
    reminder_push_enabled: Mapped[bool] = mapped_column(server_default=text("false"))
    reminder_days_before_deadline: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), server_default=text("'{7,3,1}'")
    )
    disclaimer_accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    privacy_terms_accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    profile_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )
    inactivity_warning_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    inactivity_final_warning_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    identity_data_retained_until: Mapped[date | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_users` sets this value on every update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )


class ReactivationCode(Base):
    """The code of the last reactivation request of a deleted account.

    One row per user; a new request replaces the old code (DATA_MODEL §3.1,
    MEMORY D-195, D-196). Only the HMAC of the code is stored.
    """

    __tablename__ = "reactivation_codes"
    __table_args__ = (
        CheckConstraint("code_hash ~ '^[0-9a-f]{64}$'", name="code_hash_format"),
        CheckConstraint(
            "failed_attempt_count >= 0", name="failed_attempt_count_not_negative"
        ),
        CheckConstraint("expires_at > created_at", name="expires_after_created"),
    )

    # `eager_defaults`: INSERT and UPDATE read the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    code_hash: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_attempt_count: Mapped[int] = mapped_column(server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_reactivation_codes` sets this value on
    # every update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )


class UserAuthorityReferenceNumber(Base):
    """The user's reference number at one authority, used in replies.

    One number per user and authority (DATA_MODEL §3.1, §7, MEMORY D-200).
    `reference_number_encrypted` holds a value from `core/encryption.py`,
    never plain text.
    """

    __tablename__ = "user_authority_reference_numbers"
    __table_args__ = (
        # An explicit name: the naming convention would name only `user_id`.
        UniqueConstraint(
            "user_id",
            "authority_id",
            name="uq_user_authority_reference_numbers_user_id_authority_id",
        ),
        CheckConstraint(
            "char_length(reference_label) BETWEEN 1 AND 50",
            name="reference_label_length",
        ),
        CheckConstraint(
            "reference_label = btrim(reference_label)",
            name="reference_label_trimmed",
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # Own index: deleting an authority checks this table by `authority_id`.
    authority_id: Mapped[UUID] = mapped_column(
        ForeignKey("authorities.id", ondelete="RESTRICT"), index=True
    )
    reference_label: Mapped[str] = mapped_column(Text)
    reference_number_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_user_authority_reference_numbers` sets
    # this value on every update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )
