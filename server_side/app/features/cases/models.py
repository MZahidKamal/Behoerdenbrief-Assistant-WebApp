"""Table models of the `cases` feature (DATA_MODEL §3.12, §10).

A model describes its table, so Alembic can compare it with the database. The
migrations create the tables. Row level security, the revokes and the triggers
exist only there.

Columns that end with `_encrypted` hold values that only `core/encryption.py`
writes and reads.
"""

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
    LargeBinary,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, build_allowed_values_check
from app.features.cases.constants import CaseReferenceKind


class UserAuthorityCase(Base):
    """One case of a user at an authority (DATA_MODEL §3.12, PRD C-01).

    A reference number identifies the case. The number itself is encrypted, so
    a keyed hash finds it again (SECURITY §5.6).
    """

    __tablename__ = "user_authority_cases"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("case_reference_kind", CaseReferenceKind),
            name="case_reference_kind_allowed_values",
        ),
        # The label is not encrypted. The limit keeps longer texts of a letter
        # out of it (API_DESIGN §1.12).
        CheckConstraint(
            "char_length(case_reference_label) BETWEEN 1 AND 50",
            name="case_reference_label_length",
        ),
        CheckConstraint(
            "case_reference_label = btrim(case_reference_label)",
            name="case_reference_label_trimmed",
        ),
        # The number itself can never be stored here by mistake.
        CheckConstraint(
            "case_reference_lookup_hash ~ '^[0-9a-f]{64}$'",
            name="case_reference_lookup_hash_format",
        ),
        # Explicit name: the naming convention would name only the first
        # column. The index of this rule also serves the foreign key to `users`.
        UniqueConstraint(
            "user_id",
            "authority_id",
            "case_reference_lookup_hash",
            name="uq_user_authority_cases_user_authority_lookup_hash",
        ),
        # `id` alone is unique already. The foreign key of `letter_cases` needs
        # the pair (MEMORY D-382).
        UniqueConstraint("id", "user_id", name="uq_user_authority_cases_id_user_id"),
    )

    # `eager_defaults`: INSERT and UPDATE read the values that the database
    # sets back at once. In async code a later hidden load would raise an error.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    authority_id: Mapped[UUID] = mapped_column(
        ForeignKey("authorities.id", ondelete="RESTRICT"), index=True
    )
    case_reference_kind: Mapped[str] = mapped_column(Text)
    case_reference_label: Mapped[str] = mapped_column(Text)
    case_reference_value_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    case_reference_lookup_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_user_authority_cases` sets this value on
    # every update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )


class LetterCase(Base):
    """The link between a letter and a case (DATA_MODEL §3.12).

    The owner stands in both foreign keys. So the database itself refuses a
    link between a letter and a case of two different users (MEMORY D-382).
    """

    __tablename__ = "letter_cases"
    __table_args__ = (
        ForeignKeyConstraint(
            ["letter_id", "user_id"],
            ["letters.id", "letters.user_id"],
            name="fk_letter_cases_letter_id_letters",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["case_id", "user_id"],
            ["user_authority_cases.id", "user_authority_cases.user_id"],
            name="fk_letter_cases_case_id_user_authority_cases",
            ondelete="CASCADE",
        ),
    )

    # `eager_defaults`: INSERT reads the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    # The index of the primary key also serves the foreign key to `letters`.
    letter_id: Mapped[UUID] = mapped_column(primary_key=True)
    case_id: Mapped[UUID] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[UUID] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class CaseReferenceNumber(Base):
    """One reference number in the history of a case (DATA_MODEL §3.12, §5).

    A row exists only while its letter is linked to its case. Its trigger
    allows only one update: the same value with a new encryption key.
    """

    __tablename__ = "case_reference_numbers"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("reference_kind", CaseReferenceKind),
            name="reference_kind_allowed_values",
        ),
        # Not encrypted, as in `user_authority_cases`.
        CheckConstraint(
            "char_length(reference_label) BETWEEN 1 AND 50",
            name="reference_label_length",
        ),
        CheckConstraint(
            "reference_label = btrim(reference_label)", name="reference_label_trimmed"
        ),
        ForeignKeyConstraint(
            ["source_letter_id", "case_id"],
            ["letter_cases.letter_id", "letter_cases.case_id"],
            name="fk_case_reference_numbers_source_letter_id_letter_cases",
            ondelete="CASCADE",
        ),
        # The version always belongs to the letter of the row.
        ForeignKeyConstraint(
            ["source_header_version_id", "source_letter_id"],
            ["letter_header_versions.id", "letter_header_versions.letter_id"],
            name="fk_case_reference_numbers_header_version_letter",
            ondelete="CASCADE",
        ),
        # A letter without a date comes last, so it is current only when no
        # other letter has a date (MEMORY D-382).
        Index(
            "ix_case_reference_numbers_case_id_source_letter_date",
            "case_id",
            text("source_letter_date DESC NULLS LAST"),
        ),
    )

    # `eager_defaults`: INSERT reads the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    case_id: Mapped[UUID] = mapped_column()
    # This index serves both foreign keys and the replacing of one letter.
    source_letter_id: Mapped[UUID] = mapped_column(index=True)
    source_header_version_id: Mapped[UUID] = mapped_column()
    # Empty when the header has no letter date (RAG §7.5).
    source_letter_date: Mapped[date | None] = mapped_column(Date)
    reference_kind: Mapped[str] = mapped_column(Text)
    reference_label: Mapped[str] = mapped_column(Text)
    reference_value_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class CaseContactVersion(Base):
    """One contact in the history of a case (DATA_MODEL §3.12, §5).

    The contact is the sender of the letter. The receiver is never stored here
    (PRD C-01). A row exists only while its letter is linked to its case. Its
    trigger allows only one update: the same values with a new encryption key.
    """

    __tablename__ = "case_contact_versions"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(department_encrypted, officer_name_encrypted, "
            "phone_encrypted, email_encrypted, address_encrypted) >= 1",
            name="has_a_value",
        ),
        ForeignKeyConstraint(
            ["source_letter_id", "case_id"],
            ["letter_cases.letter_id", "letter_cases.case_id"],
            name="fk_case_contact_versions_source_letter_id_letter_cases",
            ondelete="CASCADE",
        ),
        # The version always belongs to the letter of the row.
        ForeignKeyConstraint(
            ["source_header_version_id", "source_letter_id"],
            ["letter_header_versions.id", "letter_header_versions.letter_id"],
            name="fk_case_contact_versions_header_version_letter",
            ondelete="CASCADE",
        ),
        # The same order as in `case_reference_numbers`.
        Index(
            "ix_case_contact_versions_case_id_source_letter_date",
            "case_id",
            text("source_letter_date DESC NULLS LAST"),
        ),
    )

    # `eager_defaults`: INSERT reads the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    case_id: Mapped[UUID] = mapped_column()
    # This index serves both foreign keys and the replacing of one letter.
    source_letter_id: Mapped[UUID] = mapped_column(index=True)
    source_header_version_id: Mapped[UUID] = mapped_column()
    # Empty when the header has no letter date (RAG §7.5).
    source_letter_date: Mapped[date | None] = mapped_column(Date)
    department_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    officer_name_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    phone_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    email_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    address_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
