"""Table models of the `knowledge` feature (DATA_MODEL §3.3, §10).

A model describes its table, so Alembic can compare it with the database. The
migrations create the tables. Row level security, the revokes and the triggers
exist only there.
"""

from datetime import datetime
from uuid import UUID

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    CheckConstraint,
    Computed,
    DateTime,
    FetchedValue,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.background_work import create_work_start_count_column
from app.core.database import Base, build_allowed_values_check
from app.features.knowledge.constants import (
    EMBEDDING_DIMENSION,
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
        CheckConstraint("page_count >= 0", name="page_count_not_negative"),
        CheckConstraint("empty_page_count >= 0", name="empty_page_count_not_negative"),
        CheckConstraint(
            "skipped_document_count >= 0", name="skipped_document_count_not_negative"
        ),
        # `IS NOT NULL` is needed: a comparison with NULL refuses nothing.
        CheckConstraint(
            "empty_page_count IS NULL "
            "OR (page_count IS NOT NULL AND empty_page_count <= page_count)",
            name="empty_page_count_at_most_page_count",
        ),
        CheckConstraint("embedding_model <> ''", name="embedding_model_not_empty"),
        CheckConstraint(
            "documents_kept_since IS NULL OR source_type = 'url'",
            name="documents_kept_since_only_for_url",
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
    # What the last good indexing found: the pages of all its PDFs, the pages
    # without any text, and the linked PDFs that a web page lost (RAG §4).
    page_count: Mapped[int | None] = mapped_column(Integer)
    empty_page_count: Mapped[int | None] = mapped_column(Integer)
    skipped_document_count: Mapped[int | None] = mapped_column(Integer)
    # Which provider and model made the vectors, for example
    # "fake/text-multilingual-embedding-002". One source never has the vectors
    # of two models (RAG §6.1).
    embedding_model: Mapped[str | None] = mapped_column(Text)
    # Since when at least one linked PDF lives only from old chunks (RAG §4).
    documents_kept_since: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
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


class KnowledgeChunk(Base):
    """One piece of the text of a source, ready for the search (DATA_MODEL §6).

    A chunk never changes: the trigger in the migration rejects every UPDATE.
    Indexing deletes the old chunks of a source and writes new ones.
    """

    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        CheckConstraint("chunk_position >= 0", name="chunk_position_not_negative"),
        CheckConstraint("page_number >= 1", name="page_number_at_least_one"),
        CheckConstraint("token_count >= 1", name="token_count_at_least_one"),
        CheckConstraint("content <> ''", name="content_not_empty"),
        # The search filters only by the authority of the chunk. With this
        # pair, a chunk can never show the rules of another authority.
        ForeignKeyConstraint(
            ["knowledge_source_id", "authority_id"],
            ["knowledge_sources.id", "knowledge_sources.authority_id"],
            ondelete="CASCADE",
        ),
        # Explicit name: the naming convention would name only the first
        # column. The index of this rule also serves the foreign key.
        UniqueConstraint(
            "knowledge_source_id",
            "chunk_position",
            name="uq_knowledge_chunks_knowledge_source_id_chunk_position",
        ),
        # The vector search (`<=>`) and the full-text search (DATA_MODEL §6).
        Index(
            "ix_knowledge_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "extensions.vector_cosine_ops"},
        ),
        Index(
            "ix_knowledge_chunks_content_search_vector",
            "content_search_vector",
            postgresql_using="gin",
        ),
    )

    # `eager_defaults`: INSERT reads the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    knowledge_source_id: Mapped[UUID] = mapped_column()
    authority_id: Mapped[UUID] = mapped_column(index=True)
    chunk_position: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(VECTOR(EMBEDDING_DIMENSION))
    # Postgres makes this value from `content`: the German stems of its words.
    content_search_vector: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "to_tsvector('pg_catalog.german'::regconfig, content)", persisted=True
        ),
    )
    # The page or the linked PDF where the text comes from.
    document_url: Mapped[str | None] = mapped_column(Text)
    page_number: Mapped[int | None] = mapped_column(Integer)
    section_title: Mapped[str | None] = mapped_column(Text)
    token_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class ApplicationSetting(Base):
    """One global setting that an admin can change (DATA_MODEL §3.3).

    The database checks only the form of a setting. The service checks whether
    the key is known and whether the value is allowed for it.
    """

    __tablename__ = "application_settings"
    __table_args__ = (
        CheckConstraint(
            "setting_key ~ '^[a-z][a-z0-9]*(_[a-z0-9]+)*$'",
            name="setting_key_snake_case",
        ),
        CheckConstraint(
            "char_length(setting_key) <= 64", name="setting_key_at_most_64_characters"
        ),
        # NOT NULL does not refuse the JSON value `null`.
        CheckConstraint(
            "jsonb_typeof(setting_value) <> 'null'", name="setting_value_not_json_null"
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    setting_key: Mapped[str] = mapped_column(Text, primary_key=True)
    setting_value: Mapped[object] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_application_settings` sets this value on
    # every update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )
