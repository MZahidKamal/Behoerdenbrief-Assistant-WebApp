"""Run the change of the encryption key with the TestDB and a fake storage.

The task, the services and the database are real. Only the storage, the queue
and the keys are test ones. All keys and texts are invented (RULES §10.2).
"""

import json
import logging
from typing import Any, Final
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import DecryptionFailedError, EncryptionKeys, decrypt_bytes
from app.integrations.storage.base import StorageBucket
from app.worker import maintenance_tasks
from tests.factories.replies import build_reply_document
from tests.support.data_exports import DataExportWorld, encrypt_text
from tests.support.encrypted_account_rows import FIRST_TEST_KEY

SECOND_TEST_KEY: Final = bytes(range(100, 132))
THIRD_TEST_KEY: Final = bytes(range(200, 232))

# The old key can still read, and the new one writes.
OLD_AND_NEW_KEYS: Final = EncryptionKeys(
    keys_by_version={1: FIRST_TEST_KEY, 2: SECOND_TEST_KEY}, current_version=2
)
ONLY_NEW_KEY: Final = EncryptionKeys(
    keys_by_version={2: SECOND_TEST_KEY}, current_version=2
)

# Written out on purpose: the id column and the encrypted columns of each table.
ENCRYPTED_COLUMNS: Final[dict[str, tuple[str, tuple[str, ...]]]] = {
    "users": (
        "id",
        (
            "first_name_encrypted",
            "last_name_encrypted",
            "date_of_birth_encrypted",
            "address_line_encrypted",
            "postal_code_encrypted",
            "city_encrypted",
        ),
    ),
    "letters": ("id", ("extracted_text_encrypted", "search_queries_encrypted")),
    "letter_explanations": (
        "id",
        (
            "summary_encrypted",
            "required_actions_encrypted",
            "uncertainty_note_encrypted",
            "reply_needed_reason_encrypted",
        ),
    ),
    "letter_header_versions": ("id", ("header_encrypted",)),
    "letter_translations": ("letter_id", ("translation_encrypted",)),
    "reply_previews": ("id", ("bengali_preview_encrypted", "open_questions_encrypted")),
    "letter_chat_messages": ("id", ("message_text_encrypted",)),
    "reply_documents": ("id", ("german_text_encrypted",)),
    "user_authority_cases": ("id", ("case_reference_value_encrypted",)),
    "case_reference_numbers": ("id", ("reference_value_encrypted",)),
    "case_contact_versions": (
        "id",
        (
            "department_encrypted",
            "officer_name_encrypted",
            "phone_encrypted",
            "email_encrypted",
            "address_encrypted",
        ),
    ),
}

FILE_COLUMNS: Final = (
    ("letter_pages", "storage_path", StorageBucket.LETTERS),
    ("reply_documents", "pdf_storage_path", StorageBucket.REPLIES),
)

# The table, the column and the row of a value or a file.
type ContentPlace = tuple[str, str, UUID]


class KeyRotationWorld(DataExportWorld):
    """The parts around the task, and what is saved.

    Attributes:
        encryption_keys: The keys of the worker.
        waiting_messages: What the task has sent for its next parts.
        run_part_count: How many parts have run.
    """

    def __init__(self, database_url: SecretStr) -> None:
        super().__init__(database_url)
        self.encryption_keys = OLD_AND_NEW_KEYS
        self.waiting_messages: list[dict[str, Any]] = []
        self.run_part_count = 0

    def remember_message(self, *, args: tuple[dict[str, Any]]) -> None:
        """Take the message of the next part in place of the queue.

        Args:
            args: The arguments of the task.
        """
        # Through JSON and back, as in Redis.
        self.waiting_messages.append(json.loads(json.dumps(args[0])))

    def run_part(self, progress_message: dict[str, Any] | None = None) -> None:
        """Run the real task once in this thread, with its retries.

        Args:
            progress_message: The end of the part before.
        """
        self.run_part_count += 1
        arguments = () if progress_message is None else (progress_message,)
        maintenance_tasks.reencrypt_with_current_key.apply(args=arguments, throw=False)

    def run_all_parts(self) -> None:
        """Start a new run and go on until it sends no more parts."""
        self.waiting_messages.clear()
        self.run_part()
        while self.waiting_messages:
            assert self.run_part_count < 500, "The run has no end."
            self.run_part(self.waiting_messages.pop(0))

    def execute(self, statement: str, **values: object) -> None:
        """Run one SQL statement and commit it.

        Args:
            statement: The SQL text.
            **values: The values of its parameters.
        """

        async def run(session: AsyncSession) -> None:
            await session.execute(text(statement), values)

        self.use_database(run)

    def read_rows(self, query: str, **values: object) -> list[tuple[Any, ...]]:
        """Read the committed rows of a query.

        Args:
            query: The SQL text.
            **values: The values of its parameters.

        Returns:
            The rows.
        """

        async def read(session: AsyncSession) -> list[tuple[Any, ...]]:
            return [tuple(row) for row in await session.execute(text(query), values)]

        return self.use_database(read)

    def read_encrypted_values(self) -> dict[ContentPlace, bytes | None]:
        """Read every encrypted column of every row as it is.

        Returns:
            The stored bytes by their place.
        """
        values: dict[ContentPlace, bytes | None] = {}
        for table_name, (id_column, column_names) in ENCRYPTED_COLUMNS.items():
            columns = ", ".join((id_column, *column_names))
            # Only the names above are in the text.
            for row in self.read_rows(f"SELECT {columns} FROM {table_name}"):  # noqa: S608
                for column_name, value in zip(column_names, row[1:], strict=True):
                    values[table_name, column_name, row[0]] = value
        return values

    def read_file_paths(self) -> dict[ContentPlace, str]:
        """Read where the files of all rows are.

        Returns:
            The paths by the place of the row.
        """
        return {
            (table_name, column_name, row_id): storage_path
            for table_name, column_name, _bucket in FILE_COLUMNS
            for row_id, storage_path in self.read_rows(
                f"SELECT id, {column_name} FROM {table_name} "  # noqa: S608
                f"WHERE {column_name} IS NOT NULL"
            )
        }

    def open_everything(self, encryption_keys: EncryptionKeys) -> dict[Any, Any]:
        """Decrypt every value and every file, without the code of the job.

        Args:
            encryption_keys: The only keys that may be used.

        Returns:
            The plain bytes by their place. `None` stays `None`. A value or a
            file that does not open is a new object, which equals nothing else.
        """
        contents: dict[ContentPlace, object] = {}
        for place, value in self.read_encrypted_values().items():
            table_name, column_name, row_id = place
            associated_data = f"column|{table_name}|{column_name}|{row_id}".encode()
            contents[place] = _open(value, associated_data, encryption_keys)
        buckets = {table_name: bucket for table_name, _column, bucket in FILE_COLUMNS}
        for place, storage_path in self.read_file_paths().items():
            bucket = buckets[place[0]]
            contents[place] = _open(
                self.storage.files.get((bucket, storage_path), b""),
                f"file|{bucket}|{storage_path}".encode(),
                encryption_keys,
            )
        return contents


def _open(
    value: bytes | None, associated_data: bytes, encryption_keys: EncryptionKeys
) -> object:
    if value is None:
        return None
    try:
        return decrypt_bytes(value, associated_data, encryption_keys)
    except DecryptionFailedError:
        return object()


def install_key_rotation_world(
    monkeypatch: pytest.MonkeyPatch, database_url: SecretStr
) -> KeyRotationWorld:
    """Put the test parts around the real task.

    Args:
        monkeypatch: Replaces the parts for this test only.
        database_url: The TestDB URL. The runtime of the worker uses it too.

    Returns:
        The parts.
    """
    world = KeyRotationWorld(database_url)
    monkeypatch.setattr(
        maintenance_tasks, "SupabaseStorageAdapter", lambda *_arguments: world.storage
    )
    monkeypatch.setattr(
        EncryptionKeys, "from_settings", lambda _settings: world.encryption_keys
    )
    monkeypatch.setattr(
        maintenance_tasks.reencrypt_with_current_key,
        "apply_async",
        world.remember_message,
    )
    return world


def save_document(world: KeyRotationWorld, letter_id: UUID) -> UUID:
    """Save a ready draft of a reply with its PDF, with the first key.

    Args:
        world: The parts with the database and the storage.
        letter_id: The letter.

    Returns:
        The id of the document.
    """
    document_id = uuid4()

    async def save(session: AsyncSession) -> None:
        document = build_reply_document(
            letter_id,
            id=document_id,
            german_text_encrypted=encrypt_text(
                "reply_documents", "german_text_encrypted", document_id, "Entwurf"
            ),
        )
        session.add(document)
        assert document.pdf_storage_path is not None
        await world.store_file(
            StorageBucket.REPLIES, document.pdf_storage_path, b"%PDF"
        )

    world.use_database(save)
    return document_id


def read_final_numbers(
    caplog: pytest.LogCaptureFixture,
) -> tuple[object, object, object, object]:
    """Read the one line that a finished run writes.

    Args:
        caplog: The captured log lines, from the level INFO.

    Returns:
        Changed, still old, not readable, and whether the old key can go.
    """
    final_lines = [
        vars(record)
        for record in caplog.records
        if record.levelno == logging.INFO and "old_key_can_be_removed" in vars(record)
    ]
    assert len(final_lines) == 1, "The run did not finish exactly once."
    values = final_lines[0]
    return (
        values.get("changed_count"),
        values.get("still_old_count"),
        values.get("unreadable_count"),
        values.get("old_key_can_be_removed"),
    )
