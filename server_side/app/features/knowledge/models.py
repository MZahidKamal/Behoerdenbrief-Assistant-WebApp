"""Table models of the `knowledge` feature (DATA_MODEL §3.3, §10).

A model describes its table, so Alembic can compare it with the database. The
migrations create the tables. Row level security, the revokes and the triggers
exist only there.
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
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.background_work import create_work_start_count_column
from app.core.database import Base, build_allowed_values_check
from app.features.knowledge.constants import (
    IndexingStatus,
    KnowledgeSourceErrorCode,
    KnowledgeSourceType,
)


class KnowledgeSource(Base):
    """One official source of an authority, added by an admin (DATA_MODEL §3.3).

    The type decides which of the three contents is set: a web address, a
    stored PDF or a text block. All of them are public official information, so
    nothing here is encrypted.
    """

    __tablename__ = "knowledge_sources"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("source_type", KnowledgeSourceType),
            name="source_type_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("indexing_status", IndexingStatus),
            name="indexing_status_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("error_code", KnowledgeSourceErrorCode),
            name="error_code_allowed_values",
        ),
        CheckConstraint("char_length(title) BETWEEN 1 AND 300", name="title_length"),
        CheckConstraint("title = btrim(title)", name="title_trimmed"),
        # Each type has exactly its own kind of content.
        CheckConstraint(
            "(source_url IS NOT NULL) = (source_type = 'url')",
            name="source_url_set_exactly_for_url",
        ),
        CheckConstraint(
            "(storage_path IS NOT NULL) = (source_type = 'pdf')",
            name="storage_path_set_exactly_for_pdf",
        ),
        CheckConstraint(
            "(text_content IS NOT NULL) = (source_type = 'text')",
            name="text_content_set_exactly_for_text",
        ),
        # Only printable ASCII characters without the space (`!` to `~`). So
        # the address always fits into the unique index, and one page has only
        # one spelling (MEMORY D-218).
        CheckConstraint("source_url ~ '^https://[!-~]+$'", name="source_url_format"),
        CheckConstraint(
            "char_length(source_url) <= 2000",
            name="source_url_at_most_2000_characters",
        ),
        CheckConstraint("storage_path <> ''", name="storage_path_not_empty"),
        CheckConstraint("text_content <> ''", name="text_content_not_empty"),
        CheckConstraint("content_hash ~ '^[0-9a-f]{64}$'", name="content_hash_format"),
        CheckConstraint(
            "(error_code IS NOT NULL) = (indexing_status = 'failed')",
            name="error_code_set_exactly_when_failed",
        ),
        CheckConstraint(
            "next_crawl_at IS NULL OR source_type = 'url'",
            name="next_crawl_at_only_for_url",
        ),
        CheckConstraint(
            "indexing_status <> 'indexed' "
            "OR (last_indexed_at IS NOT NULL AND content_hash IS NOT NULL)",
            name="indexed_has_time_and_content_hash",
        ),
        # Explicit names: the naming convention would name only the first
        # column. The chunks refer to this pair, so a chunk always has the
        # authority of its source.
        UniqueConstraint(
            "id", "authority_id", name="uq_knowledge_sources_id_authority_id"
        ),
        # One authority never has the same page twice. The index starts with
        # `authority_id`, so it also serves that foreign key.
        Index(
            "uq_knowledge_sources_authority_id_source_url",
            "authority_id",
            "source_url",
            unique=True,
        ),
        # The job for the re-crawls looks only at web pages.
        Index(
            "ix_knowledge_sources_next_crawl_at",
            "next_crawl_at",
            postgresql_where=text("source_type = 'url'"),
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the values that the database
    # sets back at once. In async code a later hidden load would raise an error.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    authority_id: Mapped[UUID] = mapped_column(
        ForeignKey("authorities.id", ondelete="RESTRICT")
    )
    source_type: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    storage_path: Mapped[str | None] = mapped_column(Text)
    text_content: Mapped[str | None] = mapped_column(Text)
    # The hash of the last extracted text. The same hash means that the chunks
    # can stay (RAG §4).
    content_hash: Mapped[str | None] = mapped_column(Text)
    indexing_status: Mapped[str] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    work_start_count: Mapped[int] = create_work_start_count_column()
    last_indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_crawl_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_knowledge_sources` sets this value on
    # every update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )
