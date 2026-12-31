"""Table models of the `letters` feature (DATA_MODEL §3.5, §10).

A model describes its table, so Alembic can compare it with the database. The
migrations create the tables. Row level security, the revokes and the triggers
exist only there.

Columns that end with `_encrypted` hold values that only `core/encryption.py`
writes and reads.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    FetchedValue,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.background_work import create_work_start_count_column
from app.core.database import Base, build_allowed_values_check
from app.features.letters.constants import (
    AuthorityRecognitionConfidence,
    ExplanationConfidenceLevel,
    LetterErrorCode,
    LetterHeaderVersionSource,
    LetterKind,
    LetterPageContentType,
    LetterProcessingStatus,
    LetterProcessingStep,
)


class Letter(Base):
    """One letter of a user (DATA_MODEL §3.5, §5).

    Deleting a letter also deletes its pages, explanation and translation. Its
    transaction stays, because it counts for the limits and the costs.

    There is no column for the receiver, a reference number or a contact. They
    are only in the encrypted header versions (MEMORY D-250).
    """

    __tablename__ = "letters"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("letter_kind", LetterKind),
            name="letter_kind_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("processing_status", LetterProcessingStatus),
            name="processing_status_allowed_values",
        ),
        # No rule ties the step to the status `processing`. The shared
        # background work changes only the status and the error code, so such a
        # rule could stop a letter from being marked as failed.
        CheckConstraint(
            build_allowed_values_check("processing_step", LetterProcessingStep),
            name="processing_step_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check(
                "authority_recognition_confidence", AuthorityRecognitionConfidence
            ),
            name="authority_recognition_confidence_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("error_code", LetterErrorCode),
            name="error_code_allowed_values",
        ),
        CheckConstraint(
            "(error_code IS NOT NULL) = (processing_status = 'failed')",
            name="error_code_set_exactly_when_failed",
        ),
        # The AI gives the authority and its confidence together. The
        # recognised authority is then also the first authority in use.
        CheckConstraint(
            "(recognised_authority_id IS NULL) = "
            "(authority_recognition_confidence IS NULL)",
            name="recognition_has_authority_and_confidence",
        ),
        CheckConstraint(
            "recognised_authority_id IS NULL OR authority_id IS NOT NULL",
            name="recognition_needs_authority_id",
        ),
        CheckConstraint(
            "letter_kind <> 'uploaded' OR processing_status <> 'ready' "
            "OR (authority_id IS NOT NULL AND extracted_text_encrypted IS NOT NULL)",
            name="ready_upload_has_authority_and_text",
        ),
        # Nobody reads a composed letter, so it has no result of the AI.
        CheckConstraint(
            "letter_kind <> 'composed' OR processing_status = 'ready'",
            name="composed_is_ready",
        ),
        CheckConstraint(
            "letter_kind <> 'composed' OR authority_id IS NOT NULL",
            name="composed_has_authority_id",
        ),
        CheckConstraint(
            "letter_kind <> 'composed' "
            "OR (extracted_text_encrypted IS NULL AND letter_date IS NULL)",
            name="composed_has_no_text_or_letter_date",
        ),
        CheckConstraint(
            "letter_kind <> 'composed' "
            "OR (recognised_authority_id IS NULL AND processing_step IS NULL)",
            name="composed_has_no_recognition_or_step",
        ),
        # Explicit name: the naming convention would name only the first
        # column. The index serves the history and also the foreign key.
        Index("ix_letters_user_id_created_at", "user_id", "created_at"),
        # One upload key gives one letter, also when the browser sends the
        # upload twice at the same moment. Two users never disturb each other.
        Index(
            "uq_letters_user_id_upload_key",
            "user_id",
            "upload_key",
            unique=True,
            postgresql_where=text("upload_key IS NOT NULL"),
        ),
        # `id` alone is unique already. The foreign keys of the header versions
        # and of the reminders need the pair (MEMORY D-334, D-228).
        UniqueConstraint("id", "user_id", name="uq_letters_id_user_id"),
    )

    # `eager_defaults`: INSERT and UPDATE read the values that the database
    # sets back at once. In async code a later hidden load would raise an error.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    letter_kind: Mapped[str] = mapped_column(Text)
    # The authority in use. The user can change it (PRD E-09).
    authority_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("authorities.id", ondelete="RESTRICT"), index=True
    )
    # What the AI recognised. It never changes, so wrong recognitions can be
    # counted without reading a letter.
    recognised_authority_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("authorities.id", ondelete="RESTRICT"), index=True
    )
    authority_recognition_confidence: Mapped[str | None] = mapped_column(Text)
    authority_changed_by_user_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    processing_status: Mapped[str] = mapped_column(Text)
    processing_step: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    work_start_count: Mapped[int] = create_work_start_count_column()
    extracted_text_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    # The deadline of the user counts before the one of the AI (PRD E-07).
    extracted_deadline: Mapped[date | None] = mapped_column(Date)
    user_deadline: Mapped[date | None] = mapped_column(Date)
    reply_needed: Mapped[bool | None] = mapped_column()
    # The date of the current header version.
    letter_date: Mapped[date | None] = mapped_column(Date)
    search_queries_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    # The random key that the browser sent with the upload. A second request
    # with it gets this letter. Empty when the upload failed for good.
    upload_key: Mapped[UUID | None] = mapped_column()
    # Empty until all files are stored. The upload sets it at its end.
    files_stored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_letters` sets this value on every update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )


class LetterPage(Base):
    """One stored file of an uploaded letter: an image or a PDF (DATA_MODEL §3.5).

    The background work replaces an image by its cleaned copy, which changes the
    path and the type. So this table has no trigger against updates.
    """

    __tablename__ = "letter_pages"
    __table_args__ = (
        CheckConstraint(
            "page_number BETWEEN 1 AND 10", name="page_number_between_1_and_10"
        ),
        CheckConstraint(
            build_allowed_values_check("content_type", LetterPageContentType),
            name="content_type_allowed_values",
        ),
        CheckConstraint("storage_path <> ''", name="storage_path_not_empty"),
        CheckConstraint(
            "file_key_version BETWEEN 1 AND 255",
            name="file_key_version_between_1_and_255",
        ),
        # Explicit name: the naming convention would name only the first
        # column. The index of this rule also serves the foreign key.
        UniqueConstraint(
            "letter_id", "page_number", name="uq_letter_pages_letter_id_page_number"
        ),
    )

    # `eager_defaults`: INSERT reads the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    letter_id: Mapped[UUID] = mapped_column(
        ForeignKey("letters.id", ondelete="CASCADE")
    )
    page_number: Mapped[int] = mapped_column(Integer)
    # The place of the encrypted file in the bucket `letters`. Two rows never
    # share a file, or deleting one letter would take a page from another.
    storage_path: Mapped[str] = mapped_column(Text, unique=True)
    # The key that encrypted the file. Everybody who stores a page file sets it.
    # Empty means unknown, so the file counts as old (SECURITY §5.3).
    file_key_version: Mapped[int | None] = mapped_column(Integer)
    content_type: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class LetterExplanation(Base):
    """What the AI explains about one letter (DATA_MODEL §3.5).

    A letter has at most one explanation. This table has no trigger against
    updates, because a new encryption key rewrites every encrypted value
    (SECURITY §5.3).
    """

    __tablename__ = "letter_explanations"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("confidence_level", ExplanationConfidenceLevel),
            name="confidence_level_allowed_values",
        ),
        CheckConstraint(
            "jsonb_typeof(source_references) = 'array'",
            name="source_references_is_array",
        ),
        # The app shows a warning when `is_uncertain` is true. A weak
        # explanation can never be saved without it.
        CheckConstraint(
            "is_uncertain OR (confidence_level <> 'low' AND official_sources_found)",
            name="uncertain_when_low_or_without_sources",
        ),
    )

    # `eager_defaults`: INSERT reads the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    letter_id: Mapped[UUID] = mapped_column(
        ForeignKey("letters.id", ondelete="CASCADE"), unique=True
    )
    summary_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    required_actions_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    uncertainty_note_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    confidence_level: Mapped[str] = mapped_column(Text)
    # Public information only: chunk ids, titles and links. Never text of the
    # letter, because this column is not encrypted.
    source_references: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    reply_needed_reason_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    is_uncertain: Mapped[bool] = mapped_column()
    official_sources_found: Mapped[bool] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class LetterHeaderVersion(Base):
    """One version of a letter's header (DATA_MODEL §3.5, §5).

    A version is a snapshot. Its triggers allow only two updates: confirm a
    version of the AI once, or write the same header again with a new
    encryption key. They allow a delete only together with the letter.
    """

    __tablename__ = "letter_header_versions"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("version_source", LetterHeaderVersionSource),
            name="version_source_allowed_values",
        ),
        CheckConstraint("version_number >= 1", name="version_number_at_least_one"),
        CheckConstraint(
            "version_source <> 'extracted' OR version_number = 1",
            name="extracted_is_version_one",
        ),
        # Only the AI writes a header that nobody has checked yet.
        CheckConstraint(
            "version_source = 'extracted' OR confirmed_at IS NOT NULL",
            name="only_extracted_is_unconfirmed",
        ),
        # The pair must exist in `letters`. So the owner of a version is always
        # the owner of its letter.
        ForeignKeyConstraint(
            ["letter_id", "user_id"],
            ["letters.id", "letters.user_id"],
            name="fk_letter_header_versions_letter_id_letters",
            ondelete="CASCADE",
        ),
        # Explicit name: the naming convention would name only the first
        # column. The index of this rule also serves the foreign key.
        UniqueConstraint(
            "letter_id",
            "version_number",
            name="uq_letter_header_versions_letter_id_version_number",
        ),
        # `id` alone is unique already. The foreign keys of the case history
        # need the pair (MEMORY D-382).
        UniqueConstraint(
            "id", "letter_id", name="uq_letter_header_versions_id_letter_id"
        ),
    )

    # `eager_defaults`: INSERT reads the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    letter_id: Mapped[UUID] = mapped_column()
    user_id: Mapped[UUID] = mapped_column()
    version_number: Mapped[int] = mapped_column(Integer)
    version_source: Mapped[str] = mapped_column(Text)
    header_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class LetterTranslation(Base):
    """The full translation of one letter (DATA_MODEL §3.5).

    The id of the letter is the primary key, so a letter has at most one
    translation. This table has no trigger against updates, because a new
    encryption key rewrites every encrypted value (SECURITY §5.3).
    """

    __tablename__ = "letter_translations"

    # `eager_defaults`: INSERT reads the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    letter_id: Mapped[UUID] = mapped_column(
        ForeignKey("letters.id", ondelete="CASCADE"), primary_key=True
    )
    translation_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
