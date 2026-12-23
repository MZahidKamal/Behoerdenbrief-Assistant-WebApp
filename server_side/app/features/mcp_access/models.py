"""Table models of the `mcp_access` feature (DATA_MODEL §3.11, §10).

A model describes its table, so Alembic can compare it with the database. The
migration `add_mcp_access_tokens_table` creates the table. Row level security,
the revoke and the triggers exist only there.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, FetchedValue, ForeignKey, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class McpAccessToken(Base):
    """One access token of an external AI client (DATA_MODEL §3.11).

    The token itself is never stored, only its SHA-256 hash and its first 8
    characters. A row is never deleted, only revoked, so the usage rows and the
    tool-call log keep their link: the trigger in the migration rejects every
    DELETE.
    """

    __tablename__ = "mcp_access_tokens"
    __table_args__ = (
        # The limits of API_DESIGN §1.12.
        CheckConstraint(
            "char_length(partner_name) BETWEEN 1 AND 100", name="partner_name_length"
        ),
        CheckConstraint(
            "partner_name = btrim(partner_name)", name="partner_name_trimmed"
        ),
        # A full token has another form, so it can never be stored by mistake.
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="token_hash_format"),
        CheckConstraint("char_length(token_prefix) = 8", name="token_prefix_length"),
    )

    # `eager_defaults`: INSERT and UPDATE read the values that the database
    # sets back at once. In async code a later hidden load would raise an error.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    partner_name: Mapped[str] = mapped_column(Text)
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    token_prefix: Mapped[str] = mapped_column(Text)
    # `None` means valid until revoked.
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_admin_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_mcp_access_tokens` sets this value on
    # every update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )
