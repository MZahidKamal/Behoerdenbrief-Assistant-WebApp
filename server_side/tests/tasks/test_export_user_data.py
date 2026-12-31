"""Task tests: the worker builds the ZIP files of a data export (T-340).

The real task runs on the TestDB with a fake storage. While a file is stored, a
step of the test can change the database, as another user or job would do.
"""

import asyncio
import json
import logging
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.background_work import BackgroundWorkStoppedError
from app.core.database import (
    commit_and_run_after_commit_callbacks,
    create_database_engine,
    create_session_factory,
)
from app.features.billing.models import Invoice, Subscription
from app.features.letters import export_service as letters_export_service
from app.features.letters.models import Letter, LetterPage
from app.features.notifications.models import PushSubscription
from app.features.replies.export_service import read_reply_for_export
from app.features.transactions.models import Transaction
from app.features.users import (
    data_export_build_service,
    data_export_repository,
    data_export_service,
)
from app.features.users.constants import DataExportStatus
from app.features.users.data_export_build_service import (
    DataExportTools,
    export_user_data,
)
from app.features.users.models import DataExport, DataExportFile, User
from app.integrations.storage.base import (
    StorageBucket,
    StorageRequestRefusedError,
)
from tests.support.allure_stories import story
from tests.support.case_rows import INVENTED_REFERENCE_VALUE
from tests.support.data_exports import (
    ACCOUNT_ADDRESS,
    AUTHORITY_NAME,
    EXPLANATION_CHAT_QUESTION,
    EXPORT_TIME,
    FORBIDDEN_SEARCH_QUERY,
    FOREIGN_INVOICE_NUMBER,
    FOREIGN_PAGE,
    FOREIGN_PLAN_NAME,
    FOREIGN_TEXT,
    LETTER_HEADER,
    DataExportWorld,
    install_data_export_world,
    save_complete_account,
    save_empty_account,
    save_foreign_account,
    save_letter_with_pages,
)
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.knowledge_requests import wait_until_a_statement_waits
from tests.support.push_subscription_rows import (
    build_browser_target,
    build_push_subscription,
)
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("users")]

CONTENT_STORY = "MEMORY D-371 (contents)"
FILES_STORY = "MEMORY D-371 (no file stays behind)"
DELETION_STORY = "PRD H-04"

FIRST_FOLDER = "letters/letter-001-2026-12-01"
LAST_FOLDER = "letters/letter-007-2026-12-07"

# The README needs about 4,000 bytes, and each page of these tests 5,000. So
# every letter gets a part of its own.
SMALL_PART_BYTES = 9_000
FIRST_PAGE = b"first" * 1_000
SECOND_PAGE = b"other" * 1_000


@pytest.fixture
def world(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> DataExportWorld:
    """Put the test storage, clock and keys around the real task."""
    return install_data_export_world(monkeypatch, worker_runtime_on_test_database)


def _read_json(part: dict[str, bytes], name: str) -> Any:
    return json.loads(part[name].decode())


def _save_two_letters(world: DataExportWorld) -> tuple[UUID, UUID, UUID]:
    user_id = save_empty_account(world)
    first_letter_id = save_letter_with_pages(
        world, user_id, {1: FIRST_PAGE}, created_at=EXPORT_TIME - timedelta(days=2)
    )
    second_letter_id = save_letter_with_pages(world, user_id, {1: SECOND_PAGE})
    world.maximum_part_bytes = SMALL_PART_BYTES
    return user_id, first_letter_id, second_letter_id


def _list_page_contents(parts: list[dict[str, bytes]]) -> list[bytes]:
    return [
        content
        for part in parts
        for name, content in part.items()
        if name.endswith(".jpg")
    ]


async def _delete_letter(session: AsyncSession, letter_id: UUID) -> None:
    await session.execute(delete(LetterPage).where(LetterPage.letter_id == letter_id))
    await session.execute(delete(Letter).where(Letter.id == letter_id))


def _run_once_after_upload(world: DataExportWorld, step: Any) -> None:
    async def run_step() -> None:
        # Only the first time, so the next start can finish.
        world.storage.after_upload = None
        await use_own_session(world.database_url, step)

    world.storage.after_upload = run_step


@story(CONTENT_STORY)
def test_the_export_has_every_value_of_the_account(world: DataExportWorld) -> None:
    """The JSON files are the same as the invented account, field by field."""
    user_id = save_complete_account(world)
    foreign_user_id = save_foreign_account(world)
    target = build_browser_target("own")
    foreign_target = build_browser_target("foreign")

    async def save_devices(session: AsyncSession) -> None:
        session.add_all(
            [
                build_push_subscription(
                    user_id, target, last_successful_push_at=EXPORT_TIME
                ),
                build_push_subscription(foreign_user_id, foreign_target),
            ]
        )
        await session.flush()

    world.use_database(save_devices)
    export_id = world.add_export(user_id)

    world.run_export(export_id)

    parts = world.open_parts(export_id)
    assert len(parts) == 1
    part = parts[0]
    # Whoever finds the file must not be able to use the subscription.
    all_content = b"".join(part.values())
    is_hidden = [
        value.encode() not in all_content
        for value in (
            target.endpoint_url,
            target.public_key,
            target.authentication_secret,
        )
    ]
    assert is_hidden == [True, True, True]
    assert list(part) == [
        f"{LAST_FOLDER}/letter.json",
        "letters/letter-006-2026-12-06/letter.json",
        "letters/letter-005-2026-12-05/letter.json",
        "letters/letter-005-2026-12-05/page-01.jpg",
        "letters/letter-004-2026-12-04/letter.json",
        "letters/letter-003-2026-12-03/letter.json",
        "letters/letter-003-2026-12-03/page-01.jpg",
        "letters/letter-002-2026-12-02/letter.json",
        f"{FIRST_FOLDER}/letter.json",
        f"{FIRST_FOLDER}/page-01.jpg",
        f"{FIRST_FOLDER}/page-02.heic",
        f"{FIRST_FOLDER}/reply.json",
        f"{FIRST_FOLDER}/reply-version-1.pdf",
        f"{FIRST_FOLDER}/reply-draft.pdf",
        "account.json",
        "cases.json",
        "transactions.json",
        "billing.json",
        "README.txt",
    ]

    async def read_rows(
        session: AsyncSession,
    ) -> tuple[User, Transaction, PushSubscription]:
        transactions = await session.scalars(
            select(Transaction).where(Transaction.user_id == user_id)
        )
        devices = await session.scalars(
            select(PushSubscription).where(PushSubscription.user_id == user_id)
        )
        return (
            await session.get_one(User, user_id),
            transactions.one(),
            devices.one(),
        )

    user, transaction, device = world.use_database(read_rows)
    assert _read_json(part, "account.json") == {
        "customer_number": user.customer_number,
        "email": "juergen.gross@example.test",
        "first_name": "Jürgen",
        "last_name": "Groß",
        "date_of_birth": "1990-05-17",
        "address": {
            "address_line": ACCOUNT_ADDRESS.address_line,
            "postal_code": "50667",
            "city": "Köln",
        },
        "settings": {
            "reminder_email_enabled": user.reminder_email_enabled,
            "reminder_push_enabled": user.reminder_push_enabled,
            "reminder_days_before_deadline": list(user.reminder_days_before_deadline),
            "push_devices": [
                {
                    "device_description": "Firefox on Android",
                    "created_at": _show_time(device.created_at),
                    "updated_at": _show_time(device.updated_at),
                    "last_successful_push_at": _show_time(EXPORT_TIME),
                }
            ],
        },
        "account_status": user.account_status,
        "disclaimer_accepted_at": _show_time(user.disclaimer_accepted_at),
        "privacy_terms_accepted_at": _show_time(user.privacy_terms_accepted_at),
        "profile_completed_at": _show_time(user.profile_completed_at),
        "last_login_at": _show_time(user.last_login_at),
        "created_at": _show_time(user.created_at),
    }
    # The other user has a case too. Only the own one is here, without an id.
    case_reference = {
        "kind": "aktenzeichen",
        "label": "Aktenzeichen",
        "value": INVENTED_REFERENCE_VALUE,
    }
    source = {"source_letter_date": "2026-11-28", "is_current": True}
    assert _read_json(part, "cases.json") == {
        "cases": [
            {
                "authority": AUTHORITY_NAME,
                "case_reference": case_reference,
                "reference_numbers": [case_reference | source],
                "contacts": [LETTER_HEADER["sender"] | source],
            }
        ]
    }
    assert _read_json(part, "transactions.json") == {
        "transactions": [
            {
                "transaction_number": transaction.transaction_number,
                "transaction_kind": "uploaded_letter",
                "transaction_status": "completed",
                "authority": AUTHORITY_NAME,
                "started_at": "2026-12-01T08:00:00+00:00",
                "completed_at": "2026-12-01T08:02:00+00:00",
            }
        ]
    }
    assert _read_json(part, "billing.json") == {
        "subscriptions": [
            {
                "plan_name": "Invented plan",
                "is_trial": False,
                "subscription_status": "active",
                "price_amount_cents": 650,
                "currency": "EUR",
                "payment_method_type": "sepa_debit",
                "current_period_start": "2026-01-05T09:00:00+00:00",
                "current_period_end": "2026-02-04T09:00:00+00:00",
                "canceled_at": None,
            }
        ],
        "invoices": [
            {
                "invoice_number": "INVENTED-0001",
                "amount_cents": 650,
                "currency": "EUR",
                "invoice_status": "paid",
                "issued_at": "2026-01-05T09:00:00+00:00",
                "paid_at": "2026-01-20T12:00:00+00:00",
            }
        ],
    }
    assert _read_json(part, f"{FIRST_FOLDER}/letter.json") == {
        "transaction_number": transaction.transaction_number,
        "letter_kind": "uploaded",
        "processing_status": "ready",
        "uploaded_at": "2026-12-01T08:00:00+00:00",
        "authority": AUTHORITY_NAME,
        "authority_changed_by_user_at": None,
        "letter_date": "2026-11-28",
        "extracted_deadline": "2027-01-15",
        "user_deadline": "2027-01-10",
        "reply_needed": True,
        "pages": [
            {
                "page_number": 1,
                "content_type": "image/jpeg",
                "file_name": "page-01.jpg",
            },
            {
                "page_number": 2,
                "content_type": "image/heic",
                "file_name": "page-02.heic",
            },
        ],
        "extracted_text": "Sehr geehrter Herr Groß",
        "explanation": {
            "summary": "জবসেন্টার কাগজ চায়।",
            "required_actions": [
                {
                    "action": "আয়ের কাগজ পাঠান",
                    "needed_documents": ["Lohnabrechnung für März"],
                    "due_date": "2027-01-15",
                }
            ],
            "reply_needed_reason": "উত্তর দরকার।",
            "confidence_level": "high",
            "is_uncertain": False,
            "uncertainty_note": None,
            "sources": [
                {
                    "title": "Merkblatt Bürgergeld",
                    "url": "https://amt.example.test/merkblatt",
                }
            ],
            "created_at": "2026-12-01T08:00:00+00:00",
        },
        "header_versions": [
            {
                "version_number": 1,
                "version_source": "extracted",
                "confirmed_at": None,
                "created_at": "2026-12-01T08:00:00+00:00",
                "header": LETTER_HEADER,
            },
            {
                "version_number": 2,
                "version_source": "user",
                "confirmed_at": "2026-12-01T09:00:00+00:00",
                "created_at": "2026-12-01T09:00:00+00:00",
                "header": LETTER_HEADER | {"letter_date": "2026-11-29"},
            },
        ],
        "translation": {
            "paragraphs": ["আপনার নম্বর AZ-ÄÖ-77", "ধন্যবাদ"],
            "created_at": "2026-12-01T08:00:00+00:00",
        },
    }
    assert _read_json(part, f"{FIRST_FOLDER}/reply.json") == {
        "preview": {
            "preview_text": "আমি কাগজ পাঠাব।",
            "open_questions": ["কত আয়?"],
            "text_changed_at": "2026-12-01T08:00:00+00:00",
        },
        "explanation_chat": [
            {
                "sender_role": "user",
                "message_text": EXPLANATION_CHAT_QUESTION,
                "answer_basis": None,
                "sources": [],
                "created_at": "2026-12-01T08:02:00+00:00",
            },
            {
                "sender_role": "assistant",
                "message_text": "চিঠির ব্যাখ্যা।",
                "answer_basis": "letter",
                "sources": [],
                "created_at": "2026-12-01T08:03:00+00:00",
            },
        ],
        "reply_chat": [
            {
                "sender_role": "user",
                "message_text": "আমার আয় ৪৫০ ইউরো।",
                "answer_basis": None,
                "preview_was_updated": False,
                "sources": [],
                "created_at": "2026-12-01T08:00:00+00:00",
            },
            {
                "sender_role": "assistant",
                "message_text": "ধন্যবাদ।",
                "answer_basis": "letter",
                "preview_was_updated": False,
                "sources": [],
                "created_at": "2026-12-01T08:01:00+00:00",
            },
        ],
        "versions": [
            {
                "version_number": 1,
                "document_status": "sent",
                "german_text": "Erste Fassung mit Grüßen",
                "file_name": "reply-version-1.pdf",
                "delivery_method": "download",
                "locked_at": "2026-11-03T10:00:00+00:00",
                "downloaded_at": "2026-11-03T10:00:00+00:00",
                "emailed_at": None,
                "sent_on": "2026-11-04",
                "created_at": "2026-12-01T08:00:00+00:00",
            }
        ],
        "draft": {
            "version_number": None,
            "document_status": "draft",
            "german_text": "Neuer Entwurf",
            "file_name": "reply-draft.pdf",
            "delivery_method": None,
            "locked_at": None,
            "downloaded_at": None,
            "emailed_at": None,
            "sent_on": None,
            "created_at": "2026-12-01T08:00:00+00:00",
        },
    }
    assert part[f"{FIRST_FOLDER}/page-01.jpg"] == b"\xff\xd8 page one"
    assert part[f"{FIRST_FOLDER}/page-02.heic"] == b"heic page two"
    assert part[f"{FIRST_FOLDER}/reply-version-1.pdf"] == b"%PDF sent"
    assert part[f"{FIRST_FOLDER}/reply-draft.pdf"] == b"%PDF draft"


def _show_time(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(UTC).isoformat()


@story(CONTENT_STORY)
def test_a_letter_in_each_state_has_only_what_exists(world: DataExportWorld) -> None:
    """A page without a clean malware scan has no file, and the JSON says so."""
    user_id = save_complete_account(world)
    export_id = world.add_export(user_id)

    world.run_export(export_id)

    part = world.open_parts(export_id)[0]
    letters = {
        name.split("/")[1][7:10]: json.loads(content)
        for name, content in part.items()
        if name.endswith("letter.json")
    }
    statuses = {
        number: letter["processing_status"] for number, letter in letters.items()
    }
    assert statuses == {
        "001": "ready",
        "002": "queued",
        "003": "processing",
        "004": "failed",
        "005": "failed",
        "006": "ready",
        "007": "ready",
    }
    left_out_page = {
        "page_number": 1,
        "content_type": "image/jpeg",
        "file_left_out_because": "not_scanned_for_malware",
    }
    given_page = {
        "page_number": 1,
        "content_type": "image/jpeg",
        "file_name": "page-01.jpg",
    }
    assert letters["002"]["pages"] == [left_out_page]
    assert letters["003"]["pages"] == [given_page]
    assert letters["004"]["pages"] == [left_out_page]
    assert letters["005"]["pages"] == [given_page]
    assert letters["006"]["pages"] == []
    assert letters["006"]["letter_kind"] == "composed"
    for number in ("002", "003", "004", "005", "006"):
        assert not {
            "extracted_text",
            "explanation",
            "header_versions",
            "translation",
        } & (set(letters[number]))
    assert letters["007"]["extracted_text"] == "Zweiter Brief"
    assert f"{LAST_FOLDER}/reply.json" not in part


@story("SECURITY §16.3")
def test_the_export_has_no_internal_and_no_foreign_value(
    world: DataExportWorld,
) -> None:
    """No id, path, error code, cost or Stripe value, and nobody else's data."""
    user_id = save_complete_account(world)
    save_foreign_account(world)
    export_id = world.add_export(user_id)

    world.run_export(export_id)

    part = world.open_parts(export_id)[0]
    json_text = "".join(
        content.decode() for name, content in part.items() if name.endswith(".json")
    )

    async def read_internal_values(session: AsyncSession) -> list[str]:
        letters = (await session.scalars(select(Letter))).all()
        pages = (await session.scalars(select(LetterPage))).all()
        invoices = (await session.scalars(select(Invoice))).all()
        subscriptions = (await session.scalars(select(Subscription))).all()
        assert len(invoices) == len(subscriptions) == 2
        user = await session.get_one(User, user_id)
        return [
            str(value)
            for value in (
                user_id,
                user.identity_hash,
                *(invoice.stripe_invoice_id for invoice in invoices),
                *(invoice.hosted_invoice_url for invoice in invoices),
                *(row.stripe_subscription_id for row in subscriptions),
                *(letter.id for letter in letters),
                *(page.id for page in pages),
                *(page.storage_path for page in pages),
            )
            if value is not None
        ]

    internal_values = world.use_database(read_internal_values)
    fixed_values = [
        FORBIDDEN_SEARCH_QUERY,
        FOREIGN_TEXT,
        FOREIGN_PLAN_NAME,
        FOREIGN_INVOICE_NUMBER,
        "malware_detected",
        "llm_unavailable",
        "internal_error",
        "knowledge_chunk_id",
        "token",
        "invented-model-1",
    ]
    assert [
        value for value in internal_values + fixed_values if value in json_text
    ] == []
    assert FOREIGN_PAGE not in part.values()


@story("API_DESIGN §2.3")
def test_each_function_asks_for_the_owner_itself(world: DataExportWorld) -> None:
    """One missing check must not depend on the other checks."""
    user_id = save_complete_account(world)
    other_user_id = save_foreign_account(world)

    async def ask(session: AsyncSession) -> None:
        own_letters = await letters_export_service.list_letters_for_export(
            session, user_id
        )
        letter_id = own_letters[0].letter_id
        assert len(own_letters) == 7
        assert not await letters_export_service.are_all_letters_kept(
            session, user_id=other_user_id, letter_ids=[letter_id]
        )
        for read_content in (
            letters_export_service.read_letter_for_export,
            read_reply_for_export,
        ):
            own_content, foreign_content = [
                await read_content(
                    session,
                    user_id=asking_user_id,
                    letter_id=letter_id,
                    encryption_keys=TEST_ENCRYPTION_KEYS,
                )
                for asking_user_id in (user_id, other_user_id)
            ]
            assert own_content is not None
            assert foreign_content is None

    world.use_database(ask)


@story(CONTENT_STORY)
def test_an_empty_account_gets_an_export_too(world: DataExportWorld) -> None:
    """No letter, no address and no payment are no error."""
    user_id = save_empty_account(world)
    export_id = world.add_export(user_id)

    world.run_export(export_id)

    part = world.open_parts(export_id)[0]
    assert list(part) == [
        "account.json",
        "cases.json",
        "transactions.json",
        "billing.json",
        "README.txt",
    ]
    account = _read_json(part, "account.json")
    assert account["address"] == {
        "address_line": None,
        "postal_code": None,
        "city": None,
    }
    assert _read_json(part, "cases.json") == {"cases": []}
    assert _read_json(part, "transactions.json") == {"transactions": []}
    assert _read_json(part, "billing.json") == {"subscriptions": [], "invoices": []}


@story("MEMORY D-371 (size)")
def test_a_large_export_has_several_small_parts(world: DataExportWorld) -> None:
    """Part 1 has the README and the account, and no part is over the limit."""
    user_id, _, _ = _save_two_letters(world)
    export_id = world.add_export(user_id)

    world.run_export(export_id)

    parts = world.open_parts(export_id)
    assert len(parts) == 3
    assert "account.json" in parts[0]
    assert "(parts): 3\r\n" in parts[0]["README.txt"].decode()
    assert _list_page_contents(parts) == [FIRST_PAGE, SECOND_PAGE]
    assert all("README.txt" not in part for part in parts[1:])

    async def read_sizes(session: AsyncSession) -> list[int]:
        details = await data_export_service.list_data_exports(
            session, user_id=user_id, clock=world.clock
        )
        return [part.size_bytes for part in details[0].parts]

    sizes = world.use_database(read_sizes)
    assert len(sizes) == 3
    assert max(sizes) <= SMALL_PART_BYTES


@story("SECURITY §5.2")
def test_every_stored_part_is_encrypted(world: DataExportWorld) -> None:
    """The storage never gets a ZIP file that opens without our key."""
    user_id, _, _ = _save_two_letters(world)
    export_id = world.add_export(user_id)

    world.run_export(export_id)

    _, storage_paths = world.read_export(export_id)
    stored_files = [
        world.storage.files[StorageBucket.EXPORTS, path] for path in storage_paths
    ]
    assert len(stored_files) == 3
    for stored_file in stored_files:
        assert b"PK\x03\x04" not in stored_file
        assert b"account.json" not in stored_file
        assert FIRST_PAGE not in stored_file


@story("MEMORY D-371 (one copy)")
def test_a_new_export_ends_the_older_ready_ones(world: DataExportWorld) -> None:
    """Their files are deleted, and another user keeps the own export."""
    user_id = save_empty_account(world)
    other_user_id = save_foreign_account(world)
    other_export_id = world.add_export(other_user_id)
    world.run_export(other_export_id)
    first_export_id = world.add_export(user_id)
    world.run_export(first_export_id)
    second_export_id = world.add_export(user_id)
    world.clock.move_forward(timedelta(hours=1))

    world.run_export(second_export_id)

    first_export, _ = world.read_export(first_export_id)
    second_export, second_paths = world.read_export(second_export_id)
    other_export, other_paths = world.read_export(other_export_id)
    assert first_export is not None
    assert second_export is not None
    assert other_export is not None
    assert first_export.export_status == DataExportStatus.EXPIRED
    assert first_export.expires_at == world.clock.now()
    assert second_export.export_status == DataExportStatus.READY
    assert second_export.expires_at == world.clock.now() + timedelta(days=7)
    assert other_export.export_status == DataExportStatus.READY
    assert world.list_export_files() == {*second_paths, *other_paths}


@story("MEMORY D-371 (one copy)")
def test_an_end_time_that_is_over_is_not_moved_later(world: DataExportWorld) -> None:
    """The user sees when the older export really ended."""
    user_id = save_empty_account(world)
    first_export_id = world.add_export(user_id)
    world.run_export(first_export_id)
    end_time = world.clock.now() + timedelta(days=7)
    world.clock.move_forward(timedelta(days=8))
    second_export_id = world.add_export(user_id)

    world.run_export(second_export_id)

    first_export, _ = world.read_export(first_export_id)
    assert first_export is not None
    assert first_export.export_status == DataExportStatus.EXPIRED
    assert first_export.expires_at == end_time


@story(FILES_STORY)
def test_the_place_of_a_file_is_saved_before_the_file(world: DataExportWorld) -> None:
    """A worker that dies during an upload leaves a row that names the file."""
    user_id, _, _ = _save_two_letters(world)
    export_id = world.add_export(user_id)
    seen_rows: list[set[str]] = []
    seen_files: list[set[str]] = []

    async def read_rows(session: AsyncSession) -> set[str]:
        return set(await session.scalars(select(DataExportFile.storage_path)))

    async def compare() -> None:
        seen_rows.append(await use_own_session(world.database_url, read_rows))
        seen_files.append(world.list_export_files())

    world.storage.after_upload = compare

    world.run_export(export_id)

    assert len(seen_files) == 3
    assert seen_rows == seen_files


@story(FILES_STORY)
def test_an_error_deletes_the_files_of_this_start(world: DataExportWorld) -> None:
    """The export has failed, and the storage has nothing of it."""
    user_id, _, _ = _save_two_letters(world)
    export_id = world.add_export(user_id)

    async def refuse_second_file() -> None:
        if world.storage.upload_count == 2:
            raise StorageRequestRefusedError("The fake storage refuses the file.")

    world.storage.after_upload = refuse_second_file

    world.run_export(export_id)

    data_export, _ = world.read_export(export_id)
    assert data_export is not None
    assert data_export.export_status == DataExportStatus.FAILED
    assert data_export.error_code == "internal_error"
    assert world.storage.upload_count == 2
    assert world.list_export_files() == set()


def _leave_files_of_a_dead_worker(
    world: DataExportWorld, export_id: UUID, *, last_upload: int = 2
) -> set[str]:
    # A worker that dies does no clean-up. Here the delete does not work either,
    # so the rows and the files are the same as after a dead worker.
    async def stop() -> None:
        if world.storage.upload_count == last_upload:
            raise StorageRequestRefusedError("The worker is gone.")

    world.storage.after_upload = stop
    world.storage.is_delete_failing = True
    world.run_export(export_id)
    world.storage.after_upload = None
    world.storage.is_delete_failing = False
    return world.list_export_files()


@story(FILES_STORY)
def test_a_second_start_deletes_the_files_of_the_first(world: DataExportWorld) -> None:
    """It finds them by their rows, and the finished export has only its own."""
    user_id, _, _ = _save_two_letters(world)
    export_id = world.add_export(user_id)
    old_paths = _leave_files_of_a_dead_worker(world, export_id)
    assert len(old_paths) == 2

    async def send_again(session: AsyncSession) -> None:
        # As the job for stuck work does it.
        await session.execute(
            update(DataExport)
            .where(DataExport.id == export_id)
            .values(export_status=DataExportStatus.QUEUED, error_code=None)
        )

    world.use_database(send_again)

    world.run_export(export_id)

    data_export, new_paths = world.read_export(export_id)
    assert data_export is not None
    assert data_export.export_status == DataExportStatus.READY
    assert len(new_paths) == 3
    assert world.list_export_files() == set(new_paths)
    assert not old_paths & set(new_paths)


@story(FILES_STORY)
async def test_the_time_limit_deletes_the_files_of_this_start(
    world: DataExportWorld,
) -> None:
    """The time limit cancels the work in the middle of an upload."""
    user_id, _, _ = await asyncio.to_thread(_save_two_letters, world)
    export_id = await asyncio.to_thread(
        world.add_export, user_id, export_status=DataExportStatus.PROCESSING
    )
    is_waiting = asyncio.Event()

    async def wait_for_ever() -> None:
        is_waiting.set()
        await asyncio.Event().wait()

    world.storage.after_upload = wait_for_ever
    engine = create_database_engine(world.database_url)
    session_factory = create_session_factory(engine)
    tools = DataExportTools(
        session_factory=session_factory,
        storage_adapter=world.storage,
        encryption_keys=TEST_ENCRYPTION_KEYS,
        clock=world.clock,
        kept_for=timedelta(days=7),
        maximum_part_bytes=SMALL_PART_BYTES,
    )
    try:
        async with session_factory() as session:
            work = asyncio.create_task(
                export_user_data(session, export_id, tools=tools)
            )
            async with asyncio.timeout(20):
                await is_waiting.wait()
            assert len(world.list_export_files()) == 1
            work.cancel()
            with pytest.raises(asyncio.CancelledError):
                await work
    finally:
        await engine.dispose()

    assert world.list_export_files() == set()


@story(FILES_STORY)
def test_an_account_that_goes_away_leaves_no_file(world: DataExportWorld) -> None:
    """The row of the export goes with the account, and the run cleans up."""
    user_id = save_empty_account(world)
    export_id = world.add_export(user_id)

    async def delete_account(session: AsyncSession) -> None:
        await session.execute(delete(User).where(User.id == user_id))

    _run_once_after_upload(world, delete_account)

    world.run_export(export_id)

    assert world.storage.upload_count == 1
    assert world.read_export(export_id) == (None, [])
    assert world.list_export_files() == set()


@story(FILES_STORY)
def test_an_account_deleted_with_its_letters_leaves_no_file(
    world: DataExportWorld,
) -> None:
    """The work stops when it wants to read the account."""
    user_id, _, _ = _save_two_letters(world)
    export_id = world.add_export(user_id)

    async def delete_everything(session: AsyncSession) -> None:
        await session.execute(delete(LetterPage))
        await session.execute(delete(Letter).where(Letter.user_id == user_id))
        await session.execute(delete(User).where(User.id == user_id))

    _run_once_after_upload(world, delete_everything)

    world.run_export(export_id)

    assert world.storage.upload_count == 1
    assert world.read_export(export_id) == (None, [])
    assert world.list_export_files() == set()


@story(FILES_STORY)
def test_an_export_that_is_gone_at_the_start_does_nothing(
    world: DataExportWorld,
) -> None:
    """The account was deleted after the work was claimed."""

    async def run_unknown_export(session: AsyncSession) -> None:
        await export_user_data(
            session,
            uuid4(),
            tools=DataExportTools(
                session_factory=async_sessionmaker(session.bind),
                storage_adapter=world.storage,
                encryption_keys=TEST_ENCRYPTION_KEYS,
                clock=world.clock,
                kept_for=timedelta(days=7),
            ),
        )

    with pytest.raises(BackgroundWorkStoppedError):
        world.use_database(run_unknown_export)

    assert world.storage.files == {}


@story(FILES_STORY)
def test_a_clean_up_that_takes_too_long_ends(
    world: DataExportWorld,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The export has failed, and its rows still name the files."""
    monkeypatch.setattr(data_export_build_service, "_CLEAN_UP_TIMEOUT_SECONDS", 0.05)
    user_id, _, _ = _save_two_letters(world)
    export_id = world.add_export(user_id)

    async def refuse_file() -> None:
        raise StorageRequestRefusedError("The fake storage refuses the file.")

    async def wait_for_ever() -> None:
        await asyncio.Event().wait()

    world.storage.after_upload = refuse_file
    world.storage.before_delete = wait_for_ever

    with caplog.at_level(logging.WARNING, logger="app"):
        world.run_export(export_id)

    data_export, storage_paths = world.read_export(export_id)
    assert data_export is not None
    assert data_export.export_status == DataExportStatus.FAILED
    assert "The clean-up of a data export took too long" in caplog.messages
    assert world.list_export_files() == set(storage_paths)
    assert len(storage_paths) == 1


@story(DELETION_STORY)
def test_a_letter_deleted_meanwhile_is_not_in_the_export(
    world: DataExportWorld,
) -> None:
    """The work notices it at its end, and builds everything again."""
    user_id, first_letter_id, second_letter_id = _save_two_letters(world)
    export_id = world.add_export(user_id)

    # The newest letter is stored first, so its content is already in a part.
    async def delete_letter(session: AsyncSession) -> None:
        await _delete_letter(session, second_letter_id)

    _run_once_after_upload(world, delete_letter)

    world.run_export(export_id)

    parts = world.open_parts(export_id)
    assert _list_page_contents(parts) == [FIRST_PAGE]
    _, storage_paths = world.read_export(export_id)
    assert world.list_export_files() == set(storage_paths)
    assert first_letter_id != second_letter_id


@story(DELETION_STORY)
def test_a_letter_deleted_before_its_turn_is_left_out(world: DataExportWorld) -> None:
    """The list of letters is older than the delete, so there is no error."""
    user_id, _, _ = _save_two_letters(world)
    # The oldest letter comes last. It is not read yet at the first upload.
    oldest_letter_id = save_letter_with_pages(
        world, user_id, {1: b"oldest"}, created_at=EXPORT_TIME - timedelta(days=9)
    )
    export_id = world.add_export(user_id)

    async def delete_letter(session: AsyncSession) -> None:
        await _delete_letter(session, oldest_letter_id)

    _run_once_after_upload(world, delete_letter)

    world.run_export(export_id)

    parts = world.open_parts(export_id)
    assert _list_page_contents(parts) == [FIRST_PAGE, SECOND_PAGE]
    # One start was enough: each part was stored once.
    assert world.storage.upload_count == len(parts)


@story(DELETION_STORY)
def test_an_export_that_is_ended_meanwhile_stops(world: DataExportWorld) -> None:
    """The deletion of a letter ends the export, and no file stays."""
    user_id, _, _ = _save_two_letters(world)
    export_id = world.add_export(user_id)

    async def end_exports(session: AsyncSession) -> None:
        await data_export_service.end_all_exports_of_user(
            session, user_id=user_id, storage_adapter=world.storage, clock=world.clock
        )

    _run_once_after_upload(world, end_exports)

    world.run_export(export_id)

    data_export, _ = world.read_export(export_id)
    assert data_export is not None
    assert data_export.export_status == DataExportStatus.EXPIRED
    assert world.storage.upload_count == 1
    assert world.list_export_files() == set()


@story(DELETION_STORY)
def test_an_export_that_is_ended_at_the_last_moment_stops(
    world: DataExportWorld,
) -> None:
    """All parts are stored already, but the export does not become ready."""
    user_id = save_empty_account(world)
    export_id = world.add_export(user_id)

    async def end_exports(session: AsyncSession) -> None:
        await data_export_service.end_all_exports_of_user(
            session, user_id=user_id, storage_adapter=world.storage, clock=world.clock
        )

    _run_once_after_upload(world, end_exports)

    world.run_export(export_id)

    data_export, _ = world.read_export(export_id)
    assert data_export is not None
    assert data_export.export_status == DataExportStatus.EXPIRED
    assert world.list_export_files() == set()


@story(DELETION_STORY)
def test_a_letter_cannot_go_away_while_its_export_ends(
    world: DataExportWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    """From the last check of the letters to the commit, a deletion waits."""
    user_id, _, letter_id = _save_two_letters(world)
    export_id = world.add_export(user_id)
    set_export_ready = data_export_repository.set_export_ready
    database_error_codes: list[str | None] = []

    async def delete_letter(session: AsyncSession) -> None:
        await session.execute(text("SET LOCAL lock_timeout = '500ms'"))
        await _delete_letter(session, letter_id)

    async def try_to_delete_first(*arguments: Any, **named_arguments: Any) -> None:
        try:
            await use_own_session(world.database_url, delete_letter)
        except DBAPIError as error:
            database_error_codes.append(getattr(error.orig, "sqlstate", None))
        await set_export_ready(*arguments, **named_arguments)

    monkeypatch.setattr(data_export_repository, "set_export_ready", try_to_delete_first)

    world.run_export(export_id)

    # The code of Postgres for "the lock was not free in time".
    assert database_error_codes == ["55P03"]
    assert _list_page_contents(world.open_parts(export_id)) == [FIRST_PAGE, SECOND_PAGE]


@story(DELETION_STORY)
def test_a_finished_export_and_a_deletion_never_block_each_other(
    world: DataExportWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both lock the exports of the user in the same order (no deadlock)."""
    user_id = save_empty_account(world)
    # A deletion locks the smaller id first. This is the older export, which the
    # work of the newer one wants to end.
    older_export_id, newer_export_id = sorted((uuid4(), uuid4()))
    world.run_export(world.add_export(user_id, id=older_export_id))
    world.add_export(user_id, id=newer_export_id)
    end_ready_exports = data_export_repository.end_ready_exports_of_user
    deletions: list[Future[None]] = []

    async def end_exports(session: AsyncSession) -> None:
        await data_export_service.end_all_exports_of_user(
            session, user_id=user_id, storage_adapter=world.storage, clock=world.clock
        )
        # As a request does it: the files go right after the commit.
        await commit_and_run_after_commit_callbacks(session)

    async def let_a_deletion_begin_first(
        *arguments: Any, **named_arguments: Any
    ) -> list[UUID]:
        if not deletions:
            deletions.append(executor.submit(world.use_database, end_exports))
            engine = create_database_engine(world.database_url)
            try:
                await wait_until_a_statement_waits(engine)
            finally:
                await engine.dispose()
        return await end_ready_exports(*arguments, **named_arguments)

    monkeypatch.setattr(
        data_export_repository, "end_ready_exports_of_user", let_a_deletion_begin_first
    )

    with ThreadPoolExecutor(max_workers=1) as executor:
        world.run_export(newer_export_id)
        assert len(deletions) == 1
        deletion_error = deletions[0].exception(timeout=20)

    assert deletion_error is None
    # One start was enough, so Postgres did not stop the work either.
    assert world.storage.upload_count == 1
    for export_id in (older_export_id, newer_export_id):
        data_export, _ = world.read_export(export_id)
        assert data_export is not None
        assert data_export.export_status == DataExportStatus.EXPIRED
    assert world.list_export_files() == set()


@story(CONTENT_STORY)
def test_a_missing_source_file_never_gives_a_half_export(
    world: DataExportWorld,
) -> None:
    """The work tries again, and then the export has failed."""
    user_id, _, _ = _save_two_letters(world)
    for key in list(world.storage.files):
        if key[0] == StorageBucket.LETTERS:
            del world.storage.files[key]
            break
    export_id = world.add_export(user_id)

    world.run_export(export_id)

    data_export, _ = world.read_export(export_id)
    assert data_export is not None
    assert data_export.export_status == DataExportStatus.FAILED
    assert world.list_export_files() == set()


@story("SECURITY §15")
def test_the_logs_have_no_personal_data(
    world: DataExportWorld, caplog: pytest.LogCaptureFixture
) -> None:
    """Neither a good run nor a failed one with a failed clean-up tells who."""
    user_id = save_complete_account(world)
    good_export_id = world.add_export(user_id)
    with caplog.at_level(logging.DEBUG, logger="app"):
        world.run_export(good_export_id)
        bad_export_id = world.add_export(user_id)
        _leave_files_of_a_dead_worker(world, bad_export_id, last_upload=1)

    logged_text = " ".join(str(vars(record)) for record in caplog.records)
    assert "A data export was built" in logged_text
    assert "could not be deleted yet" in logged_text
    forbidden_values = [
        str(user_id),
        "Jürgen",
        "Groß",
        "juergen.gross",
        "Köln",
        "জবসেন্টার",
        "letter-001",
        *(path for _, path in world.storage.files),
    ]
    assert [value for value in forbidden_values if value in logged_text] == []


def test_the_ready_export_has_no_open_row_left(world: DataExportWorld) -> None:
    """After the work the user can ask for a new export."""
    user_id = save_empty_account(world)
    world.run_export(world.add_export(user_id))

    async def count_open(session: AsyncSession) -> int:
        result = await session.execute(
            select(func.count())
            .select_from(DataExport)
            .where(DataExport.export_status.in_(["queued", "processing"]))
        )
        return result.scalar_one()

    assert world.use_database(count_open) == 0
