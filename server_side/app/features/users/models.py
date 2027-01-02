"""Table models of the `users` feature (DATA_MODEL §3.1, §10).

A model describes its table, so Alembic can compare it with the database. The
migration `add_users_table` creates the table. Row level security, the
revoke, the trigger and the customer number sequence exist only there.
"""

from datetime import date, datetime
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

from app.core.background_work import create_work_start_count_column
from app.core.database import Base, build_allowed_values_check
from app.features.users.constants import (
    AccountStatus,
    DataExportErrorCode,
    DataExportStatus,
    UserRole,
)

# The database makes the customer number from its own sequence (DATA_MODEL §1).
CUSTOMER_NUMBER_DEFAULT = (
    "'C-' || lpad(nextval('public.users_customer_number_sequence')::text, 6, '0')"
)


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
        # One account per person. Only an account with a permission of the
        # developer may have the hash of another account (MEMORY D-375).
        Index(
            "uq_users_identity_hash",
            "identity_hash",
            unique=True,
            postgresql_where=text("identity_distinguisher IS NULL"),
        ),
        # For the duplicate check, which looks at all accounts.
        Index("ix_users_identity_hash", "identity_hash"),
        CheckConstraint(
            "identity_distinguisher IS NULL OR identity_hash IS NOT NULL",
            name="identity_distinguisher_only_with_hash",
        ),
        CheckConstraint("previous_user_id <> id", name="previous_user_not_self"),
        CheckConstraint(
            build_allowed_values_check("account_status", AccountStatus),
            name="account_status_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("role", UserRole),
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
        # An account that can log in again must have an empty value, or its next
        # deletion would never disable the login.
        CheckConstraint(
            f"login_disabled_at IS NULL OR account_status IN "
            f"('{AccountStatus.DELETED}', '{AccountStatus.PURGED}')",
            name="login_disabled_only_when_deleted",
        ),
        # A day that is forgotten at a reactivation could purge a living account.
        CheckConstraint(
            f"identity_data_retained_until IS NULL OR account_status IN "
            f"('{AccountStatus.DELETED}', '{AccountStatus.PURGED}')",
            name="identity_data_retained_until_only_when_deleted",
        ),
        CheckConstraint(
            "payment_state_saved_at IS NULL OR stripe_customer_id IS NOT NULL",
            name="payment_state_saved_at_only_with_customer",
        ),
        # The job that disables logins finds nothing here almost every time.
        Index(
            "ix_users_login_not_disabled",
            "deleted_at",
            postgresql_where=text(
                f"account_status = '{AccountStatus.DELETED}' "
                "AND login_disabled_at IS NULL"
            ),
        ),
        # An account that can pay again must have an empty value, or its next
        # deletion would never end its payments.
        CheckConstraint(
            f"payments_ended_at IS NULL OR account_status IN "
            f"('{AccountStatus.DELETED}', '{AccountStatus.PURGED}')",
            name="payments_ended_only_when_deleted",
        ),
        CheckConstraint(
            f"payment_end_next_attempt_at IS NULL OR "
            f"(account_status = '{AccountStatus.DELETED}' "
            "AND payments_ended_at IS NULL)",
            name="payment_end_next_attempt_only_while_open",
        ),
        # The job that ends payments finds nothing here almost every time.
        Index(
            "ix_users_payments_not_ended",
            "payment_end_next_attempt_at",
            postgresql_where=text(
                f"account_status = '{AccountStatus.DELETED}' "
                "AND payments_ended_at IS NULL"
            ),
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
    identity_hash: Mapped[str | None] = mapped_column(Text)
    # Set only for a real other person with the name and the date of birth of an
    # existing account. A random value that says nothing about anybody. It goes
    # when the hash goes or changes.
    identity_distinguisher: Mapped[UUID | None]
    previous_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    address_line_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    postal_code_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    city_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    account_status: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text, server_default=text(f"'{UserRole.USER}'"))
    stripe_customer_id: Mapped[str | None] = mapped_column(Text, unique=True)
    # When our rows were last made equal to Stripe. A worker reads it before it asks
    # Stripe. When it has changed afterwards, the answer can be old.
    payment_state_saved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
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
    # When Supabase Auth disabled the user of a deleted account. While it is
    # empty, a periodic job tries again (ARCHITECTURE §7.10).
    login_disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When a look at Stripe found nothing of a deleted account that can still take
    # money. While it is empty, a periodic job looks again (ARCHITECTURE §7.4).
    payments_ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The next look at Stripe. A run moves it forward before its first call, so two
    # workers never do the same work. Its exact value is also the proof of a run
    # that the account still belongs to it.
    payment_end_next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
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


class DataExport(Base):
    """One export of all data of a user (DATA_MODEL §3.9, MEMORY D-371).

    `ready` and `expires_at` must be saved in the same UPDATE, because the
    database accepts neither of them alone.
    """

    __tablename__ = "data_exports"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("export_status", DataExportStatus),
            name="export_status_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("error_code", DataExportErrorCode),
            name="error_code_allowed_values",
        ),
        CheckConstraint(
            "(error_code IS NOT NULL) = (export_status = 'failed')",
            name="error_code_set_exactly_when_failed",
        ),
        CheckConstraint(
            "(expires_at IS NOT NULL) = (export_status IN ('ready', 'expired'))",
            name="expires_at_set_exactly_when_ready_or_expired",
        ),
        # Explicit names: the naming convention would name only the first
        # column. The first index also serves the foreign key.
        Index("ix_data_exports_user_id_created_at", "user_id", "created_at"),
        # Two clicks at the same moment cannot start two exports.
        Index(
            "uq_data_exports_open_export",
            "user_id",
            unique=True,
            postgresql_where=text("export_status IN ('queued', 'processing')"),
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    export_status: Mapped[str] = mapped_column(Text)
    work_start_count: Mapped[int] = create_work_start_count_column()
    # From this moment nobody can download the export any more, also when the
    # hourly job is late.
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )
    error_code: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_data_exports` sets this value on every
    # update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )


class DataExportFile(Base):
    """One ZIP file of a data export (DATA_MODEL §3.9, MEMORY D-371).

    The row is committed before its file is stored. So every stored file has a
    row that names it, also when the worker dies in the middle.
    """

    __tablename__ = "data_export_files"
    __table_args__ = (
        CheckConstraint("part_number >= 1", name="part_number_from_one"),
        CheckConstraint("size_bytes > 0", name="size_bytes_above_zero"),
        CheckConstraint("storage_path <> ''", name="storage_path_not_empty"),
        # The part that is built last becomes part 1. `deferrable`: Postgres
        # then checks the rule at the end of the UPDATE that turns the numbers
        # round, and not after each row.
        UniqueConstraint(
            "data_export_id",
            "part_number",
            name="uq_data_export_files_data_export_id_part_number",
            deferrable=True,
            initially="IMMEDIATE",
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    data_export_id: Mapped[UUID] = mapped_column(
        ForeignKey("data_exports.id", ondelete="CASCADE")
    )
    part_number: Mapped[int] = mapped_column(Integer)
    # The place of the encrypted file in the bucket `exports`.
    storage_path: Mapped[str] = mapped_column(Text, unique=True)
    # The size of the ZIP file that the user gets, so before the encryption.
    size_bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class SharedIdentityPermission(Base):
    """One permission to register with the identity of another account.

    For a real other person with the same name and date of birth. The developer
    has checked the case and gives it by command (DATA_MODEL §3.1, MEMORY
    D-375). It belongs to an email, because the person has no account yet. It
    works one time and says nothing about the other account.
    """

    __tablename__ = "shared_identity_permissions"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint("char_length(email) <= 254", name="email_length"),
    )

    # `eager_defaults`: INSERT and UPDATE read the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    # Unique: a new permission for the same email renews the old one.
    email: Mapped[str] = mapped_column(Text, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set in the transaction that creates the account.
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_shared_identity_permissions` sets this
    # value on every update.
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
