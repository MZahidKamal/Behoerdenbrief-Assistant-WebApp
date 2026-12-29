"""API tests: view an original page of a letter (API_DESIGN §1.8, §4.5).

Whoever has a token gets the file. So the most important question of every
test is whether a token was created at all.
"""

from itertools import product
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.core.file_storage import (
    build_personal_file_path,
    store_encrypted_file_at_path,
)
from app.features.file_deletion.service import delete_pending_files
from app.features.letters.constants import (
    LetterErrorCode,
    LetterPageContentType,
    LetterProcessingStatus,
    LetterProcessingStep,
)
from app.features.letters.service import is_letter_scanned
from app.integrations.storage.base import StorageBucket
from tests.factories.authorities import build_authority
from tests.factories.letters import build_letter_page
from tests.support.authenticated_requests import assert_problem
from tests.support.database_rows import save_and_commit_rows
from tests.support.in_memory_download_token_store import InMemoryDownloadTokenStore
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    list_saved_pages,
    save_letter,
    save_letter_user,
)
from tests.support.observed_storage_adapter import ObservedStorageAdapter

pytestmark = [allure.feature("letters")]

SCAN_STORY = "SECURITY §8"
OWNERSHIP_STORY = "API_DESIGN §2.3"
VIEW_STORY = "PRD H-02"

# The states that prove a scan, written by hand on purpose. A new status, step
# or error code is not in the list, so it must be refused.
SCANNED_STEPS = {"reading", "translating", "analysing"}
SCANNED_ERROR_CODES = {
    "authority_not_supported",
    "transaction_limit_reached",
    "invalid_llm_output",
    "llm_unavailable",
}


@pytest.fixture
def token_store(access_level_application: FastAPI) -> InMemoryDownloadTokenStore:
    """Give the app an empty token store in memory."""
    token_store = InMemoryDownloadTokenStore()
    access_level_application.state.download_token_store = token_store
    return token_store


def _build_path(letter_id: UUID, letter_page_id: UUID) -> str:
    return f"{LETTERS_ROUTE_PATH}/{letter_id}/pages/{letter_page_id}/download-token"


async def _save_letter_with_page(
    engine: AsyncEngine,
    user_id: UUID,
    processing_status: str = LetterProcessingStatus.READY,
    **column_values: object,
) -> tuple[UUID, UUID]:
    # Return the letter id and the id of its only page. A ready letter always
    # has an authority.
    if processing_status == LetterProcessingStatus.READY:
        authority_id = uuid4()
        await save_and_commit_rows(engine, build_authority(id=authority_id))
        column_values["authority_id"] = authority_id
    letter_id, _ = await save_letter(
        engine, user_id, processing_status, **column_values
    )
    [page_id] = [
        page.id
        for page in await list_saved_pages(engine)
        if page.letter_id == letter_id
    ]
    return letter_id, page_id


def test_is_letter_scanned_is_true_only_for_states_after_the_scan() -> None:
    allure.dynamic.story(SCAN_STORY)

    # Arrange: every combination, also the ones that should never happen.
    combinations = list(
        product(
            LetterProcessingStatus,
            [None, *LetterProcessingStep],
            [None, *LetterErrorCode],
        )
    )

    # Act
    scanned = {
        (str(status), step and str(step), error_code and str(error_code))
        for status, step, error_code in combinations
        if is_letter_scanned(status, step, error_code)
    }

    # Assert: a failed letter keeps its last step, but the step proves nothing.
    steps = [None, "scanning", "reading", "translating", "analysing"]
    error_codes = [None, *[str(error_code) for error_code in LetterErrorCode]]
    assert scanned == {
        *product(["ready"], steps, error_codes),
        *product(["processing"], SCANNED_STEPS, error_codes),
        *product(["failed"], steps, SCANNED_ERROR_CODES),
    }


@pytest.mark.parametrize(
    ("processing_status", "processing_step", "error_code", "is_allowed"),
    [
        ("queued", None, None, False),
        ("processing", None, None, False),
        ("processing", "scanning", None, False),
        ("processing", "reading", None, True),
        ("processing", "translating", None, True),
        ("processing", "analysing", None, True),
        ("ready", None, None, True),
        ("failed", "scanning", "malware_detected", False),
        ("failed", "reading", "letter_unreadable", False),
        ("failed", "analysing", "internal_error", False),
        ("failed", "reading", "authority_not_supported", True),
        ("failed", "reading", "transaction_limit_reached", True),
        ("failed", "translating", "invalid_llm_output", True),
        ("failed", "analysing", "llm_unavailable", True),
    ],
)
async def test_create_page_token_is_refused_before_the_malware_scan(
    processing_status: str,
    processing_step: str | None,
    error_code: str | None,
    is_allowed: bool,
    token_store: InMemoryDownloadTokenStore,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SCAN_STORY)

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id, page_id = await _save_letter_with_page(
        test_database_engine,
        user_id,
        processing_status,
        processing_step=processing_step,
        error_code=error_code,
    )

    # Act
    response = await access_level_client.post(
        _build_path(letter_id, page_id), headers=header
    )

    # Assert
    assert len(token_store.values) == (1 if is_allowed else 0)
    if is_allowed:
        assert response.status_code == 200
    else:
        assert response.status_code == 409
        assert response.json().get("code") == "invalid_state"
        detail = f"The letter is in the state {processing_status}."
        assert response.json().get("detail") == detail


async def test_create_page_token_works_only_for_the_own_page_of_the_letter(
    token_store: InMemoryDownloadTokenStore,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OWNERSHIP_STORY)

    # Arrange: two letters of the user, one of another user, and unknown ids.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    other_user_id, _ = await save_letter_user(test_database_engine, signing_key)
    own = [
        await _save_letter_with_page(test_database_engine, user_id) for _ in range(2)
    ]
    foreign = await _save_letter_with_page(test_database_engine, other_user_id)
    letter_ids, page_ids = zip(*own, foreign, (uuid4(), uuid4()), strict=True)

    # Act: every letter with every page.
    responses = {
        (letter_id, page_id): await access_level_client.post(
            _build_path(letter_id, page_id), headers=header
        )
        for letter_id, page_id in product(letter_ids, page_ids)
    }

    # Assert: only the two real pairs of the user. All others look the same.
    allowed = {pair for pair, answer in responses.items() if answer.status_code == 200}
    assert allowed == set(own)
    assert len(token_store.values) == 2
    for pair, response in responses.items():
        if pair not in own:
            assert_problem(response, 404, "not_found", "Letter not found")


@pytest.mark.parametrize(
    ("content_type", "file_name"),
    [
        (LetterPageContentType.JPEG, "letter_page_2.jpg"),
        (LetterPageContentType.PNG, "letter_page_2.png"),
        (LetterPageContentType.PDF, "letter_page_2.pdf"),
    ],
)
async def test_page_token_opens_the_decrypted_page_only_once(
    content_type: LetterPageContentType,
    file_name: str,
    token_store: InMemoryDownloadTokenStore,
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(VIEW_STORY)

    # Arrange: a read-only user, whose letter has two different pages. Only the
    # second one is asked for.
    user_id, header = await save_letter_user(
        test_database_engine, signing_key, is_read_only=True
    )
    letter_id, first_page_id = await _save_letter_with_page(
        test_database_engine, user_id
    )
    storage_path = build_personal_file_path(
        StorageBucket.LETTERS, user_id=user_id, letter_id=letter_id
    )
    page_id = uuid4()
    await save_and_commit_rows(
        test_database_engine,
        build_letter_page(
            letter_id,
            id=page_id,
            page_number=2,
            storage_path=storage_path,
            content_type=content_type,
        ),
    )
    first_path = next(
        page.storage_path
        for page in await list_saved_pages(test_database_engine)
        if page.id == first_page_id
    )
    for path, content in ((first_path, b"first page"), (storage_path, b"second page")):
        await store_encrypted_file_at_path(
            content,
            StorageBucket.LETTERS,
            path,
            storage_adapter=storage_adapter,
            encryption_keys=access_level_application.state.encryption_keys,
        )

    # Act
    response = await access_level_client.post(
        _build_path(letter_id, page_id), headers=header
    )
    download_url = response.json().get("download_url")
    download = await access_level_client.get(download_url)
    second_download = await access_level_client.get(download_url)

    # Assert: the answer has only these two fields, and the token ends after
    # 15 minutes.
    assert response.status_code == 200
    assert response.json() == {
        "download_url": download_url,
        "expires_at": "2026-12-05T12:15:00Z",
    }
    assert (download.status_code, download.content) == (200, b"second page")
    assert download.headers.get("Content-Type") == content_type
    disposition = download.headers.get("Content-Disposition")
    assert disposition == f'inline; filename="{file_name}"'
    assert second_download.status_code == 404


async def test_old_page_token_gives_nothing_after_the_letter_is_deleted(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    token_store: InMemoryDownloadTokenStore,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD H-04")

    # Arrange: two tokens of the same page.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id, page_id = await _save_letter_with_page(test_database_engine, user_id)
    [page] = await list_saved_pages(test_database_engine)
    await store_encrypted_file_at_path(
        b"the page",
        StorageBucket.LETTERS,
        page.storage_path,
        storage_adapter=storage_adapter,
        encryption_keys=access_level_application.state.encryption_keys,
    )
    first_url, second_url = [
        (
            await access_level_client.post(
                _build_path(letter_id, page_id), headers=header
            )
        )
        .json()
        .get("download_url")
        for _ in range(2)
    ]

    # Act: the task that the deletion sends has not run yet at the first use.
    deletion = await access_level_client.delete(
        f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header
    )
    download_before_the_task = await access_level_client.get(first_url)
    await delete_pending_files(
        create_session_factory(test_database_engine), storage_adapter
    )
    download_after_the_task = await access_level_client.get(second_url)

    # Assert: a token lives until the file is gone, not longer.
    assert deletion.status_code == 204
    assert download_before_the_task.status_code == 200
    assert download_after_the_task.status_code == 404
    assert b"the page" not in download_after_the_task.content


async def test_create_page_token_is_refused_for_a_heic_image(
    token_store: InMemoryDownloadTokenStore,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(VIEW_STORY)

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id, _ = await _save_letter_with_page(test_database_engine, user_id)
    page_id = uuid4()
    await save_and_commit_rows(
        test_database_engine,
        build_letter_page(
            letter_id,
            id=page_id,
            page_number=2,
            content_type=LetterPageContentType.HEIC,
        ),
    )

    # Act
    response = await access_level_client.post(
        _build_path(letter_id, page_id), headers=header
    )

    # Assert
    assert response.status_code == 409
    assert response.json().get("code") == "invalid_state"
    assert token_store.values == {}


async def test_create_page_token_returns_401_without_a_login(
    token_store: InMemoryDownloadTokenStore,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    # Arrange
    user_id, _ = await save_letter_user(test_database_engine, signing_key)
    letter_id, page_id = await _save_letter_with_page(test_database_engine, user_id)

    # Act
    response = await access_level_client.post(_build_path(letter_id, page_id))

    # Assert
    assert response.status_code == 401
    assert token_store.values == {}
