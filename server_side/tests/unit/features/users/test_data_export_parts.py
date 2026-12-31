"""Unit tests: what belongs to a data export, and how its modules fit together."""

from typing import Final

import allure

from app import database_models  # noqa: F401  # It loads every table.
from app.core.config import Settings, get_settings
from app.core.database import Base
from app.features.users import tasks
from app.features.users.constants import (
    DATA_EXPORT_TIMEOUT_SECONDS,
    MAXIMUM_DATA_EXPORT_PART_BYTES,
)
from app.integrations.storage.base import STORAGE_BUCKET_RULES, StorageBucket
from app.integrations.storage.supabase import SupabaseStorageAdapter
from app.worker.background_tasks import MAXIMUM_TIMEOUT_SECONDS
from tests.support.allure_stories import story
from tests.support.module_imports import find_reached_modules

pytestmark = [allure.feature("users")]

CONTENT_STORY = "MEMORY D-371 (contents)"

TABLES_IN_THE_EXPORT: Final = {
    "users",
    "letters",
    "letter_pages",
    "letter_explanations",
    "letter_header_versions",
    "letter_translations",
    "reply_previews",
    "letter_chat_messages",
    "reply_documents",
    "transactions",
    "subscriptions",
    "invoices",
    # The devices and the dates, never the address or a key.
    "push_subscriptions",
}

# Every table here needs a reason. Only the owner of the project may add one.
TABLES_LEFT_OUT: Final = {
    "data_exports": "The exports themselves; the user sees them in the app.",
    "data_export_files": "Only the places of the ZIP files.",
    "reactivation_codes": "A secret of the login, valid for minutes.",
    "reminders": "Calculated from the deadline and the settings, both are inside.",
    "token_usages": "Costs and names of models are internal.",
    "llm_tool_calls": "Internal work of the AI, without a text of the user.",
    "admin_audit_logs": "Actions of the admins.",
    "mcp_access_tokens": "Only admins have them, and they are secrets.",
    "shared_identity_permissions": (
        "Only the email, which is in the export, and it is there for days."
    ),
    # Nothing writes these four tables before T-411, which puts them into the
    # export.
    "user_authority_cases": "Always empty until T-411.",
    "letter_cases": "Always empty until T-411.",
    "case_reference_numbers": "Always empty until T-411.",
    "case_contact_versions": "Always empty until T-411.",
}


def _list_tables_with_personal_data() -> set[str]:
    # From `users` along the foreign keys to every table that belongs to a user,
    # also over several steps. The names find a column without a foreign key.
    tables = Base.metadata.tables
    found_names = {"users"} | {
        name
        for name, table in tables.items()
        if any(
            column.name in ("letter_id", "email") or column.name.endswith("user_id")
            for column in table.columns
        )
    }
    while True:
        new_names = {
            name
            for name, table in tables.items()
            if any(
                foreign_key.column.table.name in found_names
                for foreign_key in table.foreign_keys
            )
        } - found_names
        if not new_names:
            return found_names
        found_names |= new_names


@story(CONTENT_STORY)
def test_every_table_of_a_user_is_exported_or_has_a_reason() -> None:
    """A new table fails here until somebody has decided about it."""
    assert not TABLES_IN_THE_EXPORT & set(TABLES_LEFT_OUT)
    assert _list_tables_with_personal_data() == TABLES_IN_THE_EXPORT | set(
        TABLES_LEFT_OUT
    )


@story("ARCHITECTURE §5")
def test_the_deletion_of_a_letter_can_end_the_exports() -> None:
    """`letters` will import this service, so it must never import `letters`."""
    reached_modules = find_reached_modules("app.features.users.data_export_service")

    # The empty case would also pass without this line.
    assert "app.features.users.data_export_repository" in reached_modules
    assert not [
        name for name in reached_modules if not name.startswith("app.features.users")
    ]


@story("ARCHITECTURE §5")
def test_only_the_task_reaches_the_module_that_builds_the_export() -> None:
    """The build module asks `letters`, and `letters` asks `users`."""
    build_module = "app.features.users.data_export_build_service"

    assert build_module in find_reached_modules("app.features.users.tasks")
    for start_module in (
        "app.features.users.service",
        "app.features.users.router",
        "app.features.letters.service",
        "app.features.replies.service",
    ):
        assert build_module not in find_reached_modules(start_module), start_module


@story("MEMORY D-371 (task)")
def test_the_time_limit_and_the_clean_up_fit_into_thirty_minutes() -> None:
    """No task may be longer (ARCHITECTURE §7.9)."""
    # 10 seconds are for the clean-up after the limit.
    assert DATA_EXPORT_TIMEOUT_SECONDS + 10 <= MAXIMUM_TIMEOUT_SECONDS


@story("MEMORY D-371 (size)")
def test_an_encrypted_part_fits_into_its_bucket() -> None:
    """The encryption adds a version, a nonce and a tag."""
    largest_stored_bytes = MAXIMUM_DATA_EXPORT_PART_BYTES + 100

    assert MAXIMUM_DATA_EXPORT_PART_BYTES == 40 * 1024 * 1024
    assert largest_stored_bytes <= (
        STORAGE_BUCKET_RULES[StorageBucket.EXPORTS].max_file_bytes
    )


@story("MEMORY D-371 (task)")
def test_the_task_gets_the_real_storage_and_keeps_an_export_seven_days() -> None:
    """Nothing here calls the storage."""
    settings = get_settings()

    assert isinstance(tasks.build_storage_adapter(settings), SupabaseStorageAdapter)
    assert Settings.model_fields["data_export_retention_days"].default == 7
