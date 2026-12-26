"""Table models of the `replies` feature (DATA_MODEL §3.6, §10).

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
    BigInteger,
    CheckConstraint,
    DateTime,
    FetchedValue,
    ForeignKey,
    Identity,
    Index,
    LargeBinary,
    Text,
    UniqueConstraint,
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
    DeliveryMethod,
    DocumentStatus,
    EmailDeliveryStatus,
    GenerationStatus,
    ReplyDocumentErrorCode,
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


class ReplyDocument(Base):
    """A German letter: the draft or a locked version (DATA_MODEL §3.6).

    A letter has at most one draft. The first download or email makes the draft
    a version with a number. From then on two triggers protect the row: its
    text and its PDF never change again (PRD R-09), and it is deleted only with
    its letter. Only a new encryption key may write both again.
    """

    __tablename__ = "reply_documents"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("document_status", DocumentStatus),
            name="document_status_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("generation_status", GenerationStatus),
            name="generation_status_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("error_code", ReplyDocumentErrorCode),
            name="error_code_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("delivery_method", DeliveryMethod),
            name="delivery_method_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("email_delivery_status", EmailDeliveryStatus),
            name="email_delivery_status_allowed_values",
        ),
        CheckConstraint(
            "(error_code IS NOT NULL) = (generation_status = 'failed')",
            name="error_code_set_exactly_when_failed",
        ),
        # A new generation may run or fail while the draft still has the text
        # and the PDF of the last one.
        CheckConstraint(
            "(german_text_encrypted IS NOT NULL) = (pdf_storage_path IS NOT NULL)",
            name="text_and_pdf_set_together",
        ),
        CheckConstraint(
            "generation_status <> 'ready' OR (german_text_encrypted IS NOT NULL "
            "AND pdf_storage_path IS NOT NULL)",
            name="ready_document_has_text_and_pdf",
        ),
        CheckConstraint("pdf_storage_path <> ''", name="pdf_storage_path_not_empty"),
        CheckConstraint(
            "document_status = 'draft' OR generation_status = 'ready'",
            name="locked_document_is_ready",
        ),
        CheckConstraint(
            "(version_number IS NULL) = (document_status = 'draft')",
            name="version_number_exactly_when_locked",
        ),
        CheckConstraint("version_number >= 1", name="version_number_from_one"),
        CheckConstraint(
            "(delivery_method IS NULL) = (document_status = 'draft')",
            name="delivery_method_exactly_when_locked",
        ),
        CheckConstraint(
            "(locked_at IS NULL) = (document_status = 'draft')",
            name="locked_at_exactly_when_locked",
        ),
        CheckConstraint(
            "document_status <> 'draft' OR (downloaded_at IS NULL "
            "AND emailed_at IS NULL AND email_delivery_status IS NULL "
            "AND email_delivery_start_count = 0)",
            name="draft_has_no_delivery",
        ),
        CheckConstraint(
            "(sent_on IS NOT NULL) = (document_status = 'sent')",
            name="sent_on_exactly_when_sent",
        ),
        CheckConstraint(
            "delivery_method <> 'email' OR email_delivery_status IS NOT NULL",
            name="email_delivery_has_a_status",
        ),
        CheckConstraint(
            "email_delivery_status <> 'sent' OR emailed_at IS NOT NULL",
            name="sent_email_has_a_time",
        ),
        # Explicit name: the naming convention would name only the first
        # column. Its index also serves the foreign key and the history.
        UniqueConstraint(
            "letter_id",
            "version_number",
            name="uq_reply_documents_letter_id_version_number",
        ),
        # One draft for each letter (PRD R-05).
        Index(
            "uq_reply_documents_draft",
            "letter_id",
            unique=True,
            postgresql_where=text("document_status = 'draft'"),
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
    document_status: Mapped[str] = mapped_column(Text)
    # A draft has no number. The first version of a letter is 1 (PRD R-08).
    version_number: Mapped[int | None] = mapped_column()
    generation_status: Mapped[str] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    work_start_count: Mapped[int] = create_work_start_count_column()
    german_text_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    # The path of the encrypted PDF. The encryption binds the file to this
    # path, so a file with a new key gets a new path (SECURITY §5.3).
    pdf_storage_path: Mapped[str | None] = mapped_column(Text, unique=True)
    delivery_method: Mapped[str | None] = mapped_column(Text)
    # Compared with `ReplyPreview.text_changed_at`: a preview that changed
    # later makes the draft outdated (PRD R-05).
    generation_requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    downloaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    emailed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_delivery_status: Mapped[str | None] = mapped_column(Text)
    # An own count: the email is another kind of work than the generation.
    email_delivery_start_count: Mapped[int] = create_work_start_count_column()
    # The date that the user enters (PRD R-10).
    sent_on: Mapped[date | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_reply_documents` sets this value on every
    # update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )
