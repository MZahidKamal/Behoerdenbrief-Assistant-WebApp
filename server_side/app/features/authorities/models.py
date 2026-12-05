"""Table models of the `authorities` feature (DATA_MODEL §3.2, §10).

A model describes its table, so Alembic can compare it with the database. The
migration `add_authorities_table` creates the table. Row level security, the
revoke, the trigger and the helper function exist only there.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    FetchedValue,
    Index,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Authority(Base):
    """A German office whose letters the app supports (DATA_MODEL §3.2).

    Authorities are never deleted, only deactivated (API_DESIGN §5.2). The
    API trims the texts and turns an empty `description` into `NULL` before
    it saves them; the checks only refuse what slips through (MEMORY D-175).
    """

    __tablename__ = "authorities"
    __table_args__ = (
        CheckConstraint(
            "char_length(display_name) BETWEEN 1 AND 100",
            name="display_name_length",
        ),
        CheckConstraint(
            "display_name = btrim(display_name)", name="display_name_trimmed"
        ),
        CheckConstraint(
            "char_length(description) BETWEEN 1 AND 1000",
            name="description_length",
        ),
        CheckConstraint("description = btrim(description)", name="description_trimmed"),
        CheckConstraint(
            "cardinality(alternative_names) <= 20", name="alternative_names_count"
        ),
        CheckConstraint(
            "public.text_array_values_are_trimmed_with_length_between("
            "alternative_names, 1, 100)",
            name="alternative_names_values_valid",
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the values that the database
    # sets (defaults, the `updated_at` trigger) back at once. In async code a
    # later hidden load would raise an error.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    display_name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    alternative_names: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{}'")
    )
    is_active: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    # The trigger `set_updated_at_on_authorities` sets this value on every
    # update.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        server_onupdate=FetchedValue(),
    )


# One name per authority, case ignored (MEMORY D-175). The index uses the
# column, so it is declared after the class.
Index(
    "uq_authorities_display_name_case_insensitive",
    func.lower(Authority.display_name),
    unique=True,
)
