"""Table models of the `replies` feature (DATA_MODEL §3.6, §10).

A model describes its table, so Alembic can compare it with the database. The
migrations create the tables. Row level security, the revokes and the triggers
exist only there.

Columns that end with `_encrypted` hold values that only `core/encryption.py`
writes and reads.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    FetchedValue,
    ForeignKey,
    LargeBinary,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.background_work import create_work_start_count_column
from app.core.database import Base, build_allowed_values_check
from app.features.replies.constants import GenerationStatus, ReplyPreviewErrorCode


class ReplyPreview(Base):
    """The Bengali preview of the reply to one letter (DATA_MODEL §3.6).

    A letter has at most one preview. The chat changes its text. The text and
    the status `ready` must be saved in the same UPDATE, because the database
    accepts neither of them alone.
    """

    __tablename__ = "reply_previews"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("generation_status", GenerationStatus),
            name="generation_status_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("error_code", ReplyPreviewErrorCode),
            name="error_code_allowed_values",
        ),
        CheckConstraint(
            "(error_code IS NOT NULL) = (generation_status = 'failed')",
            name="error_code_set_exactly_when_failed",
        ),
        CheckConstraint(
            "(bengali_preview_encrypted IS NOT NULL) = (generation_status = 'ready')",
            name="text_set_exactly_when_ready",
        ),
        # A preview without an open question has an encrypted empty list.
        CheckConstraint(
            "(open_questions_encrypted IS NOT NULL) = (generation_status = 'ready')",
            name="open_questions_set_exactly_when_ready",
        ),
        CheckConstraint(
            "(text_changed_at IS NOT NULL) = (bengali_preview_encrypted IS NOT NULL)",
            name="text_changed_at_set_exactly_with_text",
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the values that the database
    # sets back at once. In async code a later hidden load would raise an error.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    letter_id: Mapped[UUID] = mapped_column(
        ForeignKey("letters.id", ondelete="CASCADE"), unique=True
    )
    bengali_preview_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    open_questions_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    # When the content of the text changed. A draft is outdated when this time
    # is later than its request. `updated_at` cannot tell that: it also changes
    # with a new encryption key (MEMORY D-336).
    text_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    generation_status: Mapped[str] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    work_start_count: Mapped[int] = create_work_start_count_column()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_reply_previews` sets this value on every
    # update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )
