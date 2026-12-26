"""Table models of the `replies` feature (DATA_MODEL §3.6, §10).

A model describes its table, so Alembic can compare it with the database. The
migrations create the tables. Row level security, the revokes and the triggers
exist only there.

Columns that end with `_encrypted` hold values that only `core/encryption.py`
writes and reads.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    FetchedValue,
    ForeignKey,
    Identity,
    Index,
    LargeBinary,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.background_work import create_work_start_count_column
from app.core.database import Base, build_allowed_values_check
from app.features.replies.constants import (
    ChatAnswerBasis,
    ChatKind,
    ChatMessageErrorCode,
    ChatMessageStatus,
    ChatSenderRole,
    GenerationStatus,
    ReplyPreviewErrorCode,
)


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


class LetterChatMessage(Base):
    """One message of the letter chat or the reply chat (DATA_MODEL §3.6).

    A question of the user is complete when it is saved. An answer starts empty
    and waits for the background work. Its text, its basis and the status
    `ready` must be saved in the same UPDATE, because the database accepts none
    of them alone.
    """

    __tablename__ = "letter_chat_messages"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("sender_role", ChatSenderRole),
            name="sender_role_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("chat_kind", ChatKind),
            name="chat_kind_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("processing_status", ChatMessageStatus),
            name="processing_status_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("answer_basis", ChatAnswerBasis),
            name="answer_basis_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("error_code", ChatMessageErrorCode),
            name="error_code_allowed_values",
        ),
        CheckConstraint(
            "(error_code IS NOT NULL) = (processing_status = 'failed')",
            name="error_code_set_exactly_when_failed",
        ),
        # Nothing works on a message of the user.
        CheckConstraint(
            "sender_role <> 'user' OR processing_status = 'ready'",
            name="user_message_is_ready",
        ),
        CheckConstraint(
            "sender_role <> 'user' OR work_start_count = 0",
            name="user_message_has_no_work_start",
        ),
        CheckConstraint(
            "(message_text_encrypted IS NOT NULL) = (processing_status = 'ready')",
            name="text_set_exactly_when_ready",
        ),
        CheckConstraint(
            "(answer_basis IS NOT NULL) = "
            "(sender_role = 'assistant' AND processing_status = 'ready')",
            name="answer_basis_exactly_in_ready_answer",
        ),
        # The letter chat never changes the preview (PRD E-14).
        CheckConstraint(
            "NOT preview_was_updated OR (sender_role = 'assistant' "
            "AND processing_status = 'ready' AND chat_kind = 'reply')",
            name="preview_update_only_in_reply_answer",
        ),
        CheckConstraint(
            "jsonb_typeof(source_references) = 'array'",
            name="source_references_is_array",
        ),
        CheckConstraint(
            "source_references = '[]'::jsonb "
            "OR (sender_role = 'assistant' AND processing_status = 'ready')",
            name="sources_only_in_ready_answer",
        ),
        # The user must be able to open what the answer refers to (PRD R-02).
        CheckConstraint(
            "answer_basis NOT IN ('official_sources', 'both') "
            "OR source_references <> '[]'::jsonb",
            name="official_basis_has_a_source",
        ),
        # Explicit name: the naming convention would name only the first
        # column. The index serves both chats, the limit and the foreign key.
        Index(
            "ix_letter_chat_messages_letter_id_message_sequence",
            "letter_id",
            "message_sequence",
        ),
        # Two clicks at the same moment cannot start two answers in one chat.
        Index(
            "uq_letter_chat_messages_open_answer",
            "letter_id",
            "chat_kind",
            unique=True,
            postgresql_where=text("processing_status IN ('queued', 'processing')"),
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the values that the database
    # sets back at once. In async code a later hidden load would raise an error.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    letter_id: Mapped[UUID] = mapped_column(
        ForeignKey("letters.id", ondelete="CASCADE")
    )
    # The order of the messages. A question and its answer are saved in one
    # transaction, so both have the same `created_at`. Never in an API answer:
    # the number would show how many messages all users write.
    message_sequence: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), unique=True
    )
    sender_role: Mapped[str] = mapped_column(Text)
    chat_kind: Mapped[str] = mapped_column(Text)
    message_text_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    processing_status: Mapped[str] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    work_start_count: Mapped[int] = create_work_start_count_column()
    preview_was_updated: Mapped[bool] = mapped_column()
    answer_basis: Mapped[str | None] = mapped_column(Text)
    # Public information only: chunk ids, titles and links. Never text of the
    # letter or the chat, because this column is not encrypted.
    source_references: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_letter_chat_messages` sets this value on
    # every update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )
