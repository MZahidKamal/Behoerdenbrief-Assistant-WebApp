"""Run the tasks of the data exports with the TestDB and a fake storage.

The task, the services and the database are real. Only the storage, the clock
and the keys are test ones. All texts are invented (SECURITY §16a).
"""

import asyncio
import io
import zipfile
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.encryption import (
    EncryptionKeys,
    encrypt_json_column_value,
    encrypt_text_column_value,
)
from app.core.file_storage import read_encrypted_file, store_encrypted_file_at_path
from app.features.billing.constants import InvoiceStatus, SubscriptionStatus
from app.features.letters.constants import (
    LetterErrorCode,
    LetterHeaderVersionSource,
    LetterKind,
    LetterPageContentType,
    LetterProcessingStatus,
    LetterProcessingStep,
)
from app.features.replies.constants import (
    ChatKind,
    ChatMessageStatus,
    ChatSenderRole,
    DocumentStatus,
    GenerationStatus,
)
from app.features.transactions.constants import TransactionStatus
from app.features.users import tasks
from app.features.users.data_export_build_service import DataExportTools
from app.features.users.models import DataExport, DataExportFile
from app.features.users.repository import UserAddress, UserIdentity
from app.integrations.storage.base import StorageBucket
from tests.factories.authorities import build_authority
from tests.factories.billing import build_invoice
from tests.factories.data_exports import build_data_export
from tests.factories.letters import (
    build_letter,
    build_letter_explanation,
    build_letter_header_version,
    build_letter_page,
    build_letter_translation,
)
from tests.factories.replies import (
    build_chat_message,
    build_reply_document,
    build_reply_preview,
)
from tests.factories.transactions import build_token_usage, build_transaction
from tests.support.case_rows import add_case_of_letter
from tests.support.database_rows import add_subscription_of_user
from tests.support.encrypted_account_rows import (
    TEST_ENCRYPTION_KEYS,
    build_user_with_encrypted_values,
)
from tests.support.manual_clock import ManualClock
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.worker_runtime import use_own_session

EXPORT_TIME: Final = datetime(2026, 12, 29, 9, 30, tzinfo=UTC)

ACCOUNT_IDENTITY: Final = UserIdentity(
    first_name="Jürgen", last_name="Groß", date_of_birth=date(1990, 5, 17)
)
ACCOUNT_ADDRESS: Final = UserAddress(
    address_line="Müllerstraße 1", postal_code="50667", city="Köln"
)
AUTHORITY_NAME: Final = "Jobcenter Köln"
EXPLANATION_CHAT_QUESTION: Final = "Frage im Erklärungschat"

# None of these words may be anywhere in an export of the first account.
FORBIDDEN_SEARCH_QUERY: Final = "geheime Suchanfrage"
FOREIGN_TEXT: Final = "Fremder Brief von Karim"
FOREIGN_PAGE: Final = b"\xff\xd8 foreign page"
FOREIGN_PLAN_NAME: Final = "Fremder Tarif"
FOREIGN_INVOICE_NUMBER: Final = "FREMD-0002"

LETTER_HEADER: Final[dict[str, Any]] = {
    "sender": {
        "department": "Leistungsabteilung",
        "officer_name": "Frau Möller",
        "phone": "0221 000000",
        "email": "amt@example.test",
        "address": "Amtsweg 1\n50667 Köln",
    },
    "receiver": {"name": "Jürgen Groß", "address": "Müllerstraße 1"},
    "letter_date": "2026-11-28",
    "deadlines": [{"date": "2027-01-15", "quote": "bis zum 15. Januar 2027"}],
    "reference_numbers": [
        {"kind": "aktenzeichen", "label": "Aktenzeichen", "value": "AZ-ÄÖ-77"}
    ],
}


def encrypt_text(table_name: str, column_name: str, row_id: UUID, text: str) -> bytes:
    """Encrypt a text for exactly this field of this row.

    Args:
        table_name: The table.
        column_name: The column.
        row_id: The id of the row.
        text: The invented text.

    Returns:
        The value of the column.
    """
    encrypted_text = encrypt_text_column_value(
        text, table_name, column_name, row_id, TEST_ENCRYPTION_KEYS
    )
    assert encrypted_text is not None
    return encrypted_text


def _encrypt_json(table_name: str, column_name: str, row_id: UUID, value: Any) -> bytes:
    encrypted_value = encrypt_json_column_value(
        value, table_name, column_name, row_id, TEST_ENCRYPTION_KEYS
    )
    assert encrypted_value is not None
    return encrypted_value


async def _add_rows(session: AsyncSession, *rows: object) -> None:
    session.add_all(rows)
    await session.flush()


def open_zip_file(zip_file: bytes) -> dict[str, bytes]:
    """Read every file of a ZIP file, with the check of each checksum.

    Args:
        zip_file: The ZIP file.

    Returns:
        The contents by name, in their order.
    """
    with zipfile.ZipFile(io.BytesIO(zip_file)) as opened_file:
        assert opened_file.testzip() is None
        return {name: opened_file.read(name) for name in opened_file.namelist()}


class DataExportWorld:
    """The parts around the tasks, and what is saved.

    Attributes:
        database_url: The checked TestDB URL.
        storage: The files of all buckets.
        clock: The time of the services.
        maximum_part_bytes: The largest ZIP file. `None` keeps the real value.
    """

    def __init__(self, database_url: SecretStr) -> None:
        self.database_url = database_url
        self.storage = ObservedStorageAdapter()
        self.clock = ManualClock(EXPORT_TIME)
        self.maximum_part_bytes: int | None = None

    def use_database[ResultType](
        self, session_function: Callable[[AsyncSession], Awaitable[ResultType]]
    ) -> ResultType:
        """Run a function in its own session and commit it.

        Args:
            session_function: Gets the session.

        Returns:
            The result of the function.
        """
        return asyncio.run(use_own_session(self.database_url, session_function))

    async def store_file(
        self, bucket: StorageBucket, storage_path: str, content: bytes
    ) -> None:
        """Store a file as the app does, so encrypted.

        Args:
            bucket: The bucket.
            storage_path: The place.
            content: The invented content.
        """
        await store_encrypted_file_at_path(
            content,
            bucket,
            storage_path,
            storage_adapter=self.storage,
            encryption_keys=TEST_ENCRYPTION_KEYS,
        )

    def add_export(self, user_id: UUID, **column_values: Any) -> UUID:
        """Save an export; without other values it waits for the worker.

        Args:
            user_id: The owner.
            **column_values: Columns to set instead of the invented values.

        Returns:
            The id of the export.
        """

        async def save(session: AsyncSession) -> UUID:
            data_export = build_data_export(user_id, **column_values)
            await _add_rows(session, data_export)
            return data_export.id

        return self.use_database(save)

    def run_export(self, data_export_id: UUID) -> None:
        """Run the real task in this thread, with its retries.

        Args:
            data_export_id: The export.
        """
        # From here on it counts only the files of the export.
        self.storage.upload_count = 0
        tasks.export_user_data_task.apply(args=(str(data_export_id),), throw=False)

    def read_export(self, data_export_id: UUID) -> tuple[DataExport | None, list[str]]:
        """Read the committed row and the places of its files.

        Args:
            data_export_id: The export.

        Returns:
            The row, or `None` when it is gone, and the places in part order.
        """

        async def read(session: AsyncSession) -> tuple[DataExport | None, list[str]]:
            storage_paths = await session.scalars(
                select(DataExportFile.storage_path)
                .where(DataExportFile.data_export_id == data_export_id)
                .order_by(DataExportFile.part_number)
            )
            return await session.get(DataExport, data_export_id), list(storage_paths)

        return self.use_database(read)

    def list_export_files(self) -> set[str]:
        """List the places of all ZIP files that the storage has.

        Returns:
            The places.
        """
        return {
            storage_path
            for bucket, storage_path in self.storage.files
            if bucket == StorageBucket.EXPORTS
        }

    def open_parts(self, data_export_id: UUID) -> list[dict[str, bytes]]:
        """Decrypt and open all ZIP files of a ready export.

        Args:
            data_export_id: The export.

        Returns:
            The contents of each part by name, in part order.
        """
        data_export, storage_paths = self.read_export(data_export_id)
        assert data_export is not None
        assert data_export.export_status == "ready", data_export.error_code

        async def read_all() -> list[bytes]:
            return [
                await read_encrypted_file(
                    StorageBucket.EXPORTS,
                    storage_path,
                    storage_adapter=self.storage,
                    encryption_keys=TEST_ENCRYPTION_KEYS,
                )
                for storage_path in storage_paths
            ]

        return [open_zip_file(zip_file) for zip_file in asyncio.run(read_all())]


def install_data_export_world(
    monkeypatch: pytest.MonkeyPatch, database_url: SecretStr
) -> DataExportWorld:
    """Put the test parts around the real tasks.

    Args:
        monkeypatch: Replaces the parts for this test only.
        database_url: The TestDB URL. The runtime of the worker uses it too.

    Returns:
        The parts.
    """
    world = DataExportWorld(database_url)
    build_real_tools = tasks.build_data_export_tools

    def build_tools(settings: Settings) -> DataExportTools:
        tools = build_real_tools(settings)
        if world.maximum_part_bytes is None:
            return tools
        return replace(tools, maximum_part_bytes=world.maximum_part_bytes)

    monkeypatch.setattr(tasks, "build_data_export_tools", build_tools)
    monkeypatch.setattr(tasks, "build_storage_adapter", lambda _settings: world.storage)
    monkeypatch.setattr(tasks, "SystemClock", lambda: world.clock)
    monkeypatch.setattr(
        EncryptionKeys, "from_settings", lambda _settings: TEST_ENCRYPTION_KEYS
    )
    return world


def save_empty_account(world: DataExportWorld, **column_values: object) -> UUID:
    """Save a user who has never done anything.

    Args:
        world: The parts with the database.
        **column_values: Columns of the user to set.

    Returns:
        The id of the user.
    """

    async def save(session: AsyncSession) -> UUID:
        user = build_user_with_encrypted_values(ACCOUNT_IDENTITY, None)
        for name, value in column_values.items():
            setattr(user, name, value)
        await _add_rows(session, user)
        return user.id

    return world.use_database(save)


def save_letter_with_pages(
    world: DataExportWorld,
    user_id: UUID,
    pages: Mapping[int, bytes],
    *,
    created_at: datetime = EXPORT_TIME - timedelta(days=1),
) -> UUID:
    """Save a letter whose pages are scanned, with the files of the pages.

    Args:
        world: The parts with the database and the storage.
        user_id: The owner.
        pages: The content of each page by its number.
        created_at: When the user has uploaded it.

    Returns:
        The id of the letter.
    """

    async def save(session: AsyncSession) -> UUID:
        letter = build_letter(
            user_id,
            LetterKind.UPLOADED,
            LetterProcessingStatus.PROCESSING,
            processing_step=LetterProcessingStep.READING,
            created_at=created_at,
        )
        await _add_rows(session, letter)
        for page_number, content in pages.items():
            page = build_letter_page(letter.id, page_number=page_number)
            await _add_rows(session, page)
            await world.store_file(StorageBucket.LETTERS, page.storage_path, content)
        return letter.id

    return world.use_database(save)


def save_complete_account(world: DataExportWorld) -> UUID:
    """Save a user with one letter in every state and everything that exists.

    The letters are from the 1st to the 7th December 2026: ready with a reply,
    queued, in work after the scan, failed at the scan, failed after the scan,
    composed, and ready with parts that wait or have failed.

    Args:
        world: The parts with the database and the storage.

    Returns:
        The id of the user.
    """

    async def save(session: AsyncSession) -> UUID:
        user = build_user_with_encrypted_values(ACCOUNT_IDENTITY, ACCOUNT_ADDRESS)
        user.email = "juergen.gross@example.test"
        authority = build_authority(display_name=AUTHORITY_NAME)
        await _add_rows(session, user, authority)

        await _save_ready_letter_with_reply(world, session, user.id, authority.id)
        await _save_letters_in_other_states(world, session, user.id, authority.id)

        subscription = await add_subscription_of_user(
            session, user.id, SubscriptionStatus.ACTIVE
        )
        await _add_rows(
            session,
            build_invoice(user.id, subscription.id, InvoiceStatus.PAID),
        )
        return user.id

    return world.use_database(save)


def save_foreign_account(world: DataExportWorld) -> UUID:
    """Save another user with a letter, its page, a subscription and an invoice.

    Args:
        world: The parts with the database and the storage.

    Returns:
        The id of the other user.
    """

    async def save(session: AsyncSession) -> UUID:
        user = build_user_with_encrypted_values(ACCOUNT_IDENTITY, None)
        authority = build_authority()
        await _add_rows(session, user, authority)
        letter_id = uuid4()
        letter = build_letter(
            user.id,
            LetterKind.UPLOADED,
            LetterProcessingStatus.READY,
            id=letter_id,
            authority_id=authority.id,
            extracted_text_encrypted=encrypt_text(
                "letters", "extracted_text_encrypted", letter_id, FOREIGN_TEXT
            ),
        )
        await _add_rows(session, letter)
        page = build_letter_page(letter_id)
        await _add_rows(session, page, build_transaction(user.id))
        await world.store_file(StorageBucket.LETTERS, page.storage_path, FOREIGN_PAGE)
        version_id = uuid4()
        version = build_letter_header_version(
            letter_id,
            user.id,
            id=version_id,
            header_encrypted=_encrypt_json(
                "letter_header_versions", "header_encrypted", version_id, LETTER_HEADER
            ),
        )
        await _add_rows(session, version)
        await add_case_of_letter(
            session,
            user_id=user.id,
            authority_id=authority.id,
            letter_id=letter_id,
            header_version_id=version_id,
        )
        subscription = await add_subscription_of_user(
            session,
            user.id,
            SubscriptionStatus.ACTIVE,
            {"display_name": FOREIGN_PLAN_NAME},
        )
        invoice = build_invoice(
            user.id, subscription.id, invoice_number=FOREIGN_INVOICE_NUMBER
        )
        await _add_rows(session, invoice)
        return user.id

    return world.use_database(save)


async def _save_ready_letter_with_reply(
    world: DataExportWorld, session: AsyncSession, user_id: UUID, authority_id: UUID
) -> None:
    letter_id = uuid4()
    created_at = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    letter = build_letter(
        user_id,
        LetterKind.UPLOADED,
        LetterProcessingStatus.READY,
        id=letter_id,
        authority_id=authority_id,
        extracted_text_encrypted=encrypt_text(
            "letters", "extracted_text_encrypted", letter_id, "Sehr geehrter Herr Groß"
        ),
        search_queries_encrypted=_encrypt_json(
            "letters", "search_queries_encrypted", letter_id, [FORBIDDEN_SEARCH_QUERY]
        ),
        extracted_deadline=date(2027, 1, 15),
        user_deadline=date(2027, 1, 10),
        letter_date=date(2026, 11, 28),
        reply_needed=True,
        created_at=created_at,
    )
    await _add_rows(session, letter)
    for page_number, content_type, content in (
        (1, LetterPageContentType.JPEG, b"\xff\xd8 page one"),
        (2, LetterPageContentType.HEIC, b"heic page two"),
    ):
        page = build_letter_page(
            letter_id, page_number=page_number, content_type=content_type
        )
        await _add_rows(session, page)
        await world.store_file(StorageBucket.LETTERS, page.storage_path, content)

    header_version_id = await _save_parts_of_letter(
        session, user_id, letter_id, created_at
    )
    await add_case_of_letter(
        session,
        user_id=user_id,
        authority_id=authority_id,
        letter_id=letter_id,
        header_version_id=header_version_id,
    )
    await _save_reply(world, session, letter_id, created_at)

    transaction = build_transaction(
        user_id,
        letter_id=letter_id,
        authority_id=authority_id,
        transaction_status=TransactionStatus.COMPLETED,
        started_at=created_at,
        completed_at=created_at + timedelta(minutes=2),
    )
    await _add_rows(session, transaction)
    await _add_rows(session, build_token_usage(transaction.id))


async def _save_parts_of_letter(
    session: AsyncSession, user_id: UUID, letter_id: UUID, created_at: datetime
) -> UUID:
    # Returns the id of the confirmed header version.
    explanation_id = uuid4()
    table_name = "letter_explanations"
    actions = [
        {
            "action": "আয়ের কাগজ পাঠান",
            "needed_documents": ["Lohnabrechnung für März"],
            "due_date": "2027-01-15",
        }
    ]
    explanation = build_letter_explanation(
        letter_id,
        id=explanation_id,
        summary_encrypted=encrypt_text(
            table_name, "summary_encrypted", explanation_id, "জবসেন্টার কাগজ চায়।"
        ),
        required_actions_encrypted=_encrypt_json(
            table_name, "required_actions_encrypted", explanation_id, actions
        ),
        reply_needed_reason_encrypted=encrypt_text(
            table_name, "reply_needed_reason_encrypted", explanation_id, "উত্তর দরকার।"
        ),
        source_references=[
            {
                "knowledge_chunk_id": str(uuid4()),
                "title": "Merkblatt Bürgergeld",
                "url": "https://amt.example.test/merkblatt",
            }
        ],
        created_at=created_at,
    )
    first_version_id, second_version_id = uuid4(), uuid4()
    changed_header = LETTER_HEADER | {"letter_date": "2026-11-29"}
    versions = [
        build_letter_header_version(
            letter_id,
            user_id,
            id=first_version_id,
            header_encrypted=_encrypt_json(
                "letter_header_versions",
                "header_encrypted",
                first_version_id,
                LETTER_HEADER,
            ),
            created_at=created_at,
        ),
        build_letter_header_version(
            letter_id,
            user_id,
            id=second_version_id,
            version_number=2,
            version_source=LetterHeaderVersionSource.USER,
            header_encrypted=_encrypt_json(
                "letter_header_versions",
                "header_encrypted",
                second_version_id,
                changed_header,
            ),
            confirmed_at=created_at + timedelta(hours=1),
            created_at=created_at + timedelta(hours=1),
        ),
    ]
    translation = build_letter_translation(
        letter_id,
        translation_encrypted=_encrypt_json(
            "letter_translations",
            "translation_encrypted",
            letter_id,
            {
                "paragraphs": [
                    {
                        "segments": [
                            {"text": "আপনার নম্বর ", "reference_value": None},
                            {"text": "AZ-ÄÖ-77", "reference_value": "AZ-ÄÖ-77"},
                        ]
                    },
                    {"segments": [{"text": "ধন্যবাদ", "reference_value": None}]},
                ]
            },
        ),
        created_at=created_at,
    )
    await _add_rows(session, explanation, *versions, translation)
    return second_version_id


async def _save_reply(
    world: DataExportWorld, session: AsyncSession, letter_id: UUID, created_at: datetime
) -> None:
    preview_id = uuid4()
    preview = build_reply_preview(
        letter_id,
        GenerationStatus.READY,
        id=preview_id,
        bengali_preview_encrypted=encrypt_text(
            "reply_previews", "bengali_preview_encrypted", preview_id, "আমি কাগজ পাঠাব।"
        ),
        open_questions_encrypted=_encrypt_json(
            "reply_previews", "open_questions_encrypted", preview_id, ["কত আয়?"]
        ),
        text_changed_at=created_at,
    )
    await _add_rows(session, preview)

    messages = [
        (ChatSenderRole.USER, ChatKind.REPLY, "আমার আয় ৪৫০ ইউরো।"),
        (ChatSenderRole.ASSISTANT, ChatKind.REPLY, "ধন্যবাদ।"),
        (ChatSenderRole.USER, ChatKind.EXPLANATION, EXPLANATION_CHAT_QUESTION),
        (ChatSenderRole.ASSISTANT, ChatKind.EXPLANATION, "চিঠির ব্যাখ্যা।"),
    ]
    for number, (sender_role, chat_kind, message_text) in enumerate(messages):
        message_id = uuid4()
        message = build_chat_message(
            letter_id,
            sender_role,
            id=message_id,
            chat_kind=chat_kind,
            message_text_encrypted=encrypt_text(
                "letter_chat_messages",
                "message_text_encrypted",
                message_id,
                message_text,
            ),
            created_at=created_at + timedelta(minutes=number),
        )
        await _add_rows(session, message)
    # An answer that has failed has no text.
    for chat_kind in ChatKind:
        failed_answer = build_chat_message(
            letter_id,
            ChatSenderRole.ASSISTANT,
            ChatMessageStatus.FAILED,
            chat_kind=chat_kind,
            created_at=created_at + timedelta(minutes=9),
        )
        await _add_rows(session, failed_answer)

    for document_status, german_text in (
        (DocumentStatus.SENT, "Erste Fassung mit Grüßen"),
        (DocumentStatus.DRAFT, "Neuer Entwurf"),
    ):
        document_id = uuid4()
        document = build_reply_document(
            letter_id,
            document_status,
            id=document_id,
            german_text_encrypted=encrypt_text(
                "reply_documents", "german_text_encrypted", document_id, german_text
            ),
            created_at=created_at,
        )
        await _add_rows(session, document)
        assert document.pdf_storage_path is not None
        await world.store_file(
            StorageBucket.REPLIES,
            document.pdf_storage_path,
            f"%PDF {document_status}".encode(),
        )


async def _save_letters_in_other_states(
    world: DataExportWorld, session: AsyncSession, user_id: UUID, authority_id: UUID
) -> None:
    uploaded, composed = LetterKind.UPLOADED, LetterKind.COMPOSED
    states: list[tuple[str, dict[str, object], bool]] = [
        (uploaded, {"processing_status": LetterProcessingStatus.QUEUED}, True),
        (
            uploaded,
            {
                "processing_status": LetterProcessingStatus.PROCESSING,
                "processing_step": LetterProcessingStep.TRANSLATING,
            },
            True,
        ),
        (
            uploaded,
            {
                "processing_status": LetterProcessingStatus.FAILED,
                "error_code": LetterErrorCode.MALWARE_DETECTED,
            },
            True,
        ),
        (
            uploaded,
            {
                "processing_status": LetterProcessingStatus.FAILED,
                "error_code": LetterErrorCode.LLM_UNAVAILABLE,
            },
            True,
        ),
        (
            composed,
            {
                "processing_status": LetterProcessingStatus.READY,
                "authority_id": authority_id,
            },
            False,
        ),
    ]
    for day, (letter_kind, column_values, has_page) in enumerate(states, start=2):
        letter = build_letter(
            user_id,
            letter_kind,
            **column_values,  # type: ignore[arg-type]  # The values fit their columns.
            created_at=datetime(2026, 12, day, 8, 0, tzinfo=UTC),
        )
        await _add_rows(session, letter)
        if has_page:
            page = build_letter_page(letter.id)
            await _add_rows(session, page)
            await world.store_file(
                StorageBucket.LETTERS,
                page.storage_path,
                f"page of day {day}".encode(),
            )

    # A ready letter whose reply has only begun: nothing of it can be exported.
    letter_id = uuid4()
    letter = build_letter(
        user_id,
        uploaded,
        LetterProcessingStatus.READY,
        id=letter_id,
        authority_id=authority_id,
        extracted_text_encrypted=encrypt_text(
            "letters", "extracted_text_encrypted", letter_id, "Zweiter Brief"
        ),
        created_at=datetime(2026, 12, 7, 8, 0, tzinfo=UTC),
    )
    await _add_rows(session, letter)
    await _add_rows(
        session,
        build_reply_preview(letter_id, GenerationStatus.FAILED),
        build_reply_document(
            letter_id, DocumentStatus.DRAFT, GenerationStatus.PROCESSING
        ),
    )
