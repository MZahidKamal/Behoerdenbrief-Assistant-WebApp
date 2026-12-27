"""Table models of the `transactions` feature (DATA_MODEL §3.4, §10).

A model describes its table, so Alembic can compare it with the database. The
migrations create the tables. Row level security, the revokes, the sequence,
the trigger function and the triggers exist only there.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    FetchedValue,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, build_allowed_values_check
from app.features.transactions.constants import (
    TokenUsageOperationType,
    ToolCallerType,
    ToolCallOperationType,
    TransactionKind,
    TransactionStatus,
)
from app.integrations.llm.tools import ToolErrorCode

# The database makes the number from its own sequence. The year is the year in
# Germany, not in UTC (DATA_MODEL §1).
TRANSACTION_NUMBER_DEFAULT = (
    "'TX-' || to_char(now() AT TIME ZONE 'Europe/Berlin', 'YYYY') || '-' || "
    "lpad(nextval('public.transactions_transaction_number_sequence')::text, 6, '0')"
)


class Transaction(Base):
    """One letter of a user, as it counts for limits (DATA_MODEL §3.4, §5).

    A row is never deleted: the trigger in the migration rejects every DELETE.
    The number is only a label. It can have gaps, and around New Year its year
    can differ from the year of `started_at` (MEMORY D-216).
    """

    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(
            "transaction_number ~ '^TX-[0-9]{4}-[0-9]{6}$'",
            name="transaction_number_format",
        ),
        CheckConstraint(
            build_allowed_values_check("transaction_kind", TransactionKind),
            name="transaction_kind_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("transaction_status", TransactionStatus),
            name="transaction_status_allowed_values",
        ),
        CheckConstraint(
            "(transaction_status = 'completed') = (completed_at IS NOT NULL)",
            name="completed_at_set_exactly_when_completed",
        ),
        # Explicit names: the naming convention would name only the first
        # column. Both indexes serve the monthly limits (DATA_MODEL §7).
        Index("ix_transactions_user_id_started_at", "user_id", "started_at"),
        Index(
            "ix_transactions_user_id_authority_id_started_at",
            "user_id",
            "authority_id",
            "started_at",
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the values that the database
    # sets back at once. In async code a later hidden load would raise an error.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    transaction_number: Mapped[str] = mapped_column(
        Text, unique=True, server_default=text(TRANSACTION_NUMBER_DEFAULT)
    )
    transaction_kind: Mapped[str] = mapped_column(Text)
    # The `(user_id, started_at)` index also serves this foreign key.
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    # `None` until the AI has recognised the authority.
    authority_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("authorities.id", ondelete="RESTRICT"), index=True
    )
    # `None` after the user has deleted the letter. The transaction stays.
    letter_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("letters.id", ondelete="SET NULL"), unique=True
    )
    transaction_status: Mapped[str] = mapped_column(Text)
    # The upload time decides the calendar month for the limits.
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_transactions` sets this value on every
    # update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )


class TokenUsage(Base):
    """The tokens of one model or embedding call (DATA_MODEL §3.4, §5).

    A row is never deleted: the trigger in the migration rejects every DELETE.
    It has no trigger against updates, because `SET NULL` of a deleted
    knowledge source is an update. It never holds text of a prompt or an answer.
    """

    __tablename__ = "token_usages"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("operation_type", TokenUsageOperationType),
            name="operation_type_allowed_values",
        ),
        # A letter pays for its calls through its transaction. Ingestion and
        # MCP searches belong to no user, so they never have one.
        CheckConstraint(
            "(transaction_id IS NULL) = "
            "(operation_type IN ('knowledge_ingestion', 'mcp_query'))",
            name="transaction_id_matches_operation_type",
        ),
        CheckConstraint(
            "knowledge_source_id IS NULL OR operation_type = 'knowledge_ingestion'",
            name="knowledge_source_id_only_for_ingestion",
        ),
        CheckConstraint(
            "mcp_access_token_id IS NULL OR operation_type = 'mcp_query'",
            name="mcp_access_token_id_only_for_mcp_query",
        ),
        # An embedding call has no prompt; every other call has one (RAG §7.1).
        CheckConstraint(
            "(prompt_version IS NULL) = (operation_type IN "
            "('retrieval_query', 'knowledge_ingestion', 'mcp_query'))",
            name="prompt_version_missing_only_for_embeddings",
        ),
        CheckConstraint(
            "tool_round_number >= 1", name="tool_round_number_at_least_one"
        ),
        CheckConstraint("input_tokens >= 0", name="input_tokens_not_negative"),
        CheckConstraint("output_tokens >= 0", name="output_tokens_not_negative"),
        # Explicit name: the naming convention would name only the first column.
        Index(
            "ix_token_usages_operation_type_created_at", "operation_type", "created_at"
        ),
    )

    # `eager_defaults`: INSERT reads the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    transaction_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("transactions.id", ondelete="RESTRICT"), index=True
    )
    # A deleted source keeps its usage rows, because the cost stays.
    knowledge_source_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("knowledge_sources.id", ondelete="SET NULL"), index=True
    )
    # `None` also for a search through the local MCP command.
    mcp_access_token_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("mcp_access_tokens.id", ondelete="RESTRICT"), index=True
    )
    operation_type: Mapped[str] = mapped_column(Text)
    provider_name: Mapped[str] = mapped_column(Text)
    model_name: Mapped[str] = mapped_column(Text)
    used_fallback: Mapped[bool]
    prompt_version: Mapped[str | None] = mapped_column(Text)
    tool_round_number: Mapped[int | None] = mapped_column(SmallInteger)
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    # `False`: the real cost is unknown and can be higher than the two counts. A
    # sum of tokens must say so (MEMORY D-343).
    token_counts_complete: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class LlmToolCall(Base):
    """One run of a tool, by our own AI or through MCP (DATA_MODEL §3.4, §5).

    It never holds the input or the result of the tool. A model can invent the
    name of a tool, and such a name could hold text of a letter. So the
    database accepts only short names in snake_case, and an unknown tool is
    stored as `unknown_tool` (SECURITY §10a.1).

    The triggers in the migration reject every UPDATE, and a DELETE before the
    row is 1 year old.
    """

    __tablename__ = "llm_tool_calls"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("caller_type", ToolCallerType),
            name="caller_type_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("operation_type", ToolCallOperationType),
            name="operation_type_allowed_values",
        ),
        CheckConstraint(
            build_allowed_values_check("error_code", ToolErrorCode),
            name="error_code_allowed_values",
        ),
        # Only a step of our own AI belongs to a letter and has rounds. Only
        # MCP over HTTP has an access token.
        CheckConstraint(
            "(transaction_id IS NOT NULL) = (caller_type = 'application')",
            name="transaction_id_set_exactly_for_application",
        ),
        CheckConstraint(
            "(mcp_access_token_id IS NOT NULL) = (caller_type = 'mcp_http')",
            name="mcp_access_token_id_set_exactly_for_mcp_http",
        ),
        CheckConstraint(
            "(operation_type IS NOT NULL) = (caller_type = 'application')",
            name="operation_type_set_exactly_for_application",
        ),
        CheckConstraint(
            "(round_number IS NOT NULL) = (caller_type = 'application')",
            name="round_number_set_exactly_for_application",
        ),
        CheckConstraint("round_number >= 1", name="round_number_at_least_one"),
        CheckConstraint(
            "duration_milliseconds >= 0", name="duration_milliseconds_not_negative"
        ),
        CheckConstraint(
            "succeeded = (error_code IS NULL)",
            name="succeeded_exactly_without_error_code",
        ),
        # The same form as `ToolDefinition`. A sentence can never fit.
        CheckConstraint(
            "tool_name ~ '^[a-z][a-z0-9]*(_[a-z0-9]+)*$'", name="tool_name_format"
        ),
        CheckConstraint(
            "char_length(tool_name) <= 64", name="tool_name_at_most_64_characters"
        ),
        # `IS NOT DISTINCT FROM` also works when there is no error code. With
        # `=` the result would be NULL, and a CHECK accepts NULL.
        CheckConstraint(
            "(tool_name = 'unknown_tool') = "
            "(error_code IS NOT DISTINCT FROM 'unknown_tool')",
            name="tool_name_unknown_exactly_for_unknown_tool",
        ),
        # Explicit names: the naming convention would name only the first
        # column (DATA_MODEL §7). The first index also serves the foreign key.
        Index(
            "ix_llm_tool_calls_mcp_access_token_id_created_at",
            "mcp_access_token_id",
            "created_at",
        ),
        Index("ix_llm_tool_calls_tool_name_created_at", "tool_name", "created_at"),
    )

    # `eager_defaults`: INSERT reads the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    caller_type: Mapped[str] = mapped_column(Text)
    transaction_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("transactions.id", ondelete="RESTRICT"), index=True
    )
    mcp_access_token_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("mcp_access_tokens.id", ondelete="RESTRICT")
    )
    operation_type: Mapped[str | None] = mapped_column(Text)
    tool_name: Mapped[str] = mapped_column(Text)
    round_number: Mapped[int | None] = mapped_column(SmallInteger)
    succeeded: Mapped[bool]
    error_code: Mapped[str | None] = mapped_column(Text)
    duration_milliseconds: Mapped[int] = mapped_column(Integer)
    # The retention job looks for old rows, so this column has its own index.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), index=True
    )
