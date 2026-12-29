"""API tests: `DELETE /api/v1/letters/{letter_id}` (API_DESIGN §4.5, PRD H-04)."""

import asyncio
import logging
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.letters.constants import LetterProcessingStatus
from app.features.letters.models import Letter, LetterPage
from app.features.replies.constants import DocumentStatus
from app.features.replies.models import ReplyDocument
from app.features.transactions.models import Transaction
from app.features.transactions.service import get_monthly_usage
from app.features.users.constants import AccountStatus, DataExportStatus
from app.features.users.models import DataExport
from app.integrations.storage.base import StorageBucket
from tests.factories.data_exports import build_data_export, build_data_export_file
from tests.factories.replies import build_reply_document
from tests.support.access_tokens import sign_access_token
from tests.support.authenticated_requests import (
    NOW,
    assert_problem,
    build_bearer_header,
    build_claims,
    save_user,
)
from tests.support.database_rows import save_and_commit_rows
from tests.support.knowledge_requests import wait_until_a_statement_waits
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    save_letter,
    save_letter_user,
    save_ready_letter,
)
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.pending_files import read_pending_files
from tests.support.recorded_task_sender import RecordedTaskSender

pytestmark = [allure.feature("letters")]

DELETION_STORY = "PRD H-04"
OWNERSHIP_STORY = "API_DESIGN §2.3"
OUTAGE_STORY = "ARCHITECTURE §7.4"

DELETE_FILES_TASK_NAME = "app.features.file_deletion.tasks.delete_pending_files"


async def _list_letter_ids(engine: AsyncEngine) -> set[UUID]:
    async with create_session_factory(engine)() as session:
        return set(await session.scalars(select(Letter.id)))


async def _read_page_paths(engine: AsyncEngine, letter_id: UUID) -> set[str]:
    async with create_session_factory(engine)() as session:
        return set(
            await session.scalars(
                select(LetterPage.storage_path).where(LetterPage.letter_id == letter_id)
            )
        )


async def _save_export_with_file(
    engine: AsyncEngine, storage_adapter: ObservedStorageAdapter, user_id: UUID
) -> tuple[UUID, str]:
    data_export = build_data_export(user_id, DataExportStatus.READY, id=uuid4())
    await save_and_commit_rows(engine, data_export)
    file = build_data_export_file(data_export.id)
    await save_and_commit_rows(engine, file)
    await storage_adapter.upload_file(StorageBucket.EXPORTS, file.storage_path, b"zip")
    return data_export.id, file.storage_path


@pytest.mark.parametrize("processing_status", ["queued", "processing", "failed"])
async def test_delete_letter_works_in_every_state(
    processing_status: str,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(DELETION_STORY)

    # Arrange: a read-only user may do this too. The second letter must stay.
    user_id, header = await save_letter_user(
        test_database_engine, signing_key, is_read_only=True
    )
    letter_id, _ = await save_letter(test_database_engine, user_id, processing_status)
    other_letter_id, _ = await save_letter(test_database_engine, user_id)
    page_paths = await _read_page_paths(test_database_engine, letter_id)

    # Act
    response = await access_level_client.delete(
        f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
    )

    # Assert: the letter is gone, and its file waits for the worker.
    assert response.status_code == 204
    assert response.content == b""
    assert await _list_letter_ids(test_database_engine) == {other_letter_id}
    assert len(page_paths) == 1
    assert await read_pending_files(test_database_engine) == {
        ("letters", path) for path in page_paths
    }
    assert task_sender.sent_tasks == [(DELETE_FILES_TASK_NAME, None)]


async def test_delete_letter_remembers_the_pdf_of_every_version(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(DELETION_STORY)

    # Arrange: two locked versions and a draft. Another letter has a PDF too.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id = await save_ready_letter(test_database_engine, user_id)
    other_letter_id = await save_ready_letter(test_database_engine, user_id)
    documents = [
        build_reply_document(letter_id, DocumentStatus.SENT, version_number=1),
        build_reply_document(letter_id, DocumentStatus.LOCKED, version_number=2),
        build_reply_document(letter_id, DocumentStatus.DRAFT),
    ]
    other_document = build_reply_document(other_letter_id, DocumentStatus.DRAFT)
    await save_and_commit_rows(test_database_engine, *documents, other_document)
    page_paths = await _read_page_paths(test_database_engine, letter_id)

    # Act
    response = await access_level_client.delete(
        f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
    )

    # Assert
    assert response.status_code == 204
    pdf_paths = {document.pdf_storage_path for document in documents}
    assert len(pdf_paths) == 3
    assert await read_pending_files(test_database_engine) == {
        ("letters", path) for path in page_paths
    } | {("replies", path) for path in pdf_paths}
    async with create_session_factory(test_database_engine)() as session:
        kept_paths = await session.scalars(select(ReplyDocument.pdf_storage_path))
        assert list(kept_paths) == [other_document.pdf_storage_path]


async def test_delete_letter_keeps_its_transaction_and_the_monthly_count(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD H-04 (transaction)")

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id, transaction_number = await save_letter(test_database_engine, user_id)
    async with create_session_factory(test_database_engine)() as session:
        old_transaction = (await session.scalars(select(Transaction))).one()
        old_usage = await get_monthly_usage(session, user_id, NOW)

    # Act
    response = await access_level_client.delete(
        f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
    )

    # Assert: only the link to the letter is gone.
    assert response.status_code == 204
    async with create_session_factory(test_database_engine)() as session:
        transaction = (await session.scalars(select(Transaction))).one()
        assert await get_monthly_usage(session, user_id, NOW) == old_usage
    assert transaction.letter_id is None
    assert transaction.transaction_number == transaction_number
    assert transaction.transaction_status == old_transaction.transaction_status
    assert transaction.user_id == user_id


async def test_delete_letter_ends_the_exports_of_this_user_only(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    storage_adapter: ObservedStorageAdapter,
) -> None:
    allure.dynamic.story("PRD H-04 (export)")

    # Arrange: both users have a ready export with a file.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    other_user_id, _ = await save_letter_user(test_database_engine, signing_key)
    letter_id, _ = await save_letter(test_database_engine, user_id)
    own_export_id, _ = await _save_export_with_file(
        test_database_engine, storage_adapter, user_id
    )
    other_export_id, other_path = await _save_export_with_file(
        test_database_engine, storage_adapter, other_user_id
    )

    # Act
    response = await access_level_client.delete(
        f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
    )

    # Assert
    assert response.status_code == 204
    async with create_session_factory(test_database_engine)() as session:
        rows = await session.execute(select(DataExport.id, DataExport.export_status))
        statuses = {row.id: row.export_status for row in rows}
    assert statuses == {own_export_id: "expired", other_export_id: "ready"}
    assert set(storage_adapter.files) == {(StorageBucket.EXPORTS, other_path)}


async def test_delete_letter_gives_the_same_404_for_every_missing_letter(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(OWNERSHIP_STORY)

    # Arrange: a foreign letter, an unknown one and one that is deleted already.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    other_user_id, _ = await save_letter_user(test_database_engine, signing_key)
    foreign_letter_id, _ = await save_letter(test_database_engine, other_user_id)
    deleted_letter_id, _ = await save_letter(test_database_engine, user_id)
    first_response = await access_level_client.delete(
        f"{LETTERS_ROUTE_PATH}/{deleted_letter_id}", headers=header
    )
    assert first_response.status_code == 204
    pending_files = await read_pending_files(test_database_engine)
    task_sender.sent_tasks.clear()

    # Act
    responses = [
        await access_level_client.delete(
            f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
        )
        for letter_id in (foreign_letter_id, uuid4(), deleted_letter_id)
    ]

    # Assert: the foreign letter stays, and no work was started.
    for response in responses:
        assert_problem(response, 404, "not_found", "Letter not found")
    assert await _list_letter_ids(test_database_engine) == {foreign_letter_id}
    assert await read_pending_files(test_database_engine) == pending_files
    assert task_sender.sent_tasks == []


async def test_delete_letter_is_allowed_with_an_incomplete_profile(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    # Arrange: such an account after a reactivation can still have letters.
    user_id = await save_user(test_database_engine, AccountStatus.VERIFIED)
    letter_id, _ = await save_letter(test_database_engine, user_id)
    header = build_bearer_header(sign_access_token(build_claims(user_id), signing_key))

    # Act
    response = await access_level_client.delete(
        f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
    )

    # Assert
    assert response.status_code == 204
    assert await _list_letter_ids(test_database_engine) == set()


async def test_delete_letter_returns_401_without_a_login(
    access_level_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    response = await access_level_client.delete(f"{LETTERS_ROUTE_PATH}/{uuid4()}")

    assert response.status_code == 401


async def test_delete_letter_works_when_the_queue_and_the_storage_are_down(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(OUTAGE_STORY)

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id, _ = await save_letter(test_database_engine, user_id)
    page_paths = await _read_page_paths(test_database_engine, letter_id)
    await _save_export_with_file(test_database_engine, storage_adapter, user_id)
    storage_adapter.is_delete_failing = True
    task_sender.is_unavailable = True

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        response = await access_level_client.delete(
            f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
        )

    # Assert: the row keeps the place of the file for the hourly job.
    assert response.status_code == 204
    assert await _list_letter_ids(test_database_engine) == set()
    assert await read_pending_files(test_database_engine) == {
        ("letters", path) for path in page_paths
    }
    # A path holds the id of the user, so no line may have one (SECURITY §15).
    logged_values = "".join(str(vars(record)) for record in caplog.records)
    assert "after-commit callback failed" in logged_values
    assert not any(path in logged_values for path in page_paths)
    assert str(user_id) not in logged_values


async def test_delete_letter_waits_for_a_change_of_the_same_letter(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("MEMORY D-228")

    # Arrange: another connection saves a result for the letter.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id, _ = await save_letter(test_database_engine, user_id)
    async with create_session_factory(test_database_engine)() as session:
        await session.execute(
            update(Letter).values(processing_status=LetterProcessingStatus.PROCESSING)
        )

        # Act
        request = asyncio.create_task(
            access_level_client.delete(
                f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
            )
        )
        await wait_until_a_statement_waits(test_database_engine)
        await session.commit()
    response = await request

    # Assert
    assert response.status_code == 204
    assert await _list_letter_ids(test_database_engine) == set()


async def test_delete_letter_twice_at_once_deletes_it_only_once(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story("MEMORY D-228")

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id, _ = await save_letter(test_database_engine, user_id)

    # Act
    responses = await asyncio.gather(
        *(
            access_level_client.delete(
                f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
            )
            for _ in range(2)
        )
    )

    # Assert
    assert sorted(response.status_code for response in responses) == [204, 404]
    assert len(await read_pending_files(test_database_engine)) == 1
    assert len(task_sender.sent_tasks) == 1
