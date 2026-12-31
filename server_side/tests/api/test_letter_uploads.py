"""API tests: a user uploads a letter (API_DESIGN §4.5, PRD U-01).

What happens after a failure in the middle is tested in
`test_letter_upload_failures.py`.
"""

import logging
from dataclasses import replace
from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.core.encryption import DecryptionFailedError, EncryptionKeys
from app.core.file_storage import read_encrypted_file
from app.core.rate_limit import RateLimit
from app.features.billing.constants import LimitScope
from app.features.transactions.models import Transaction
from app.features.users.constants import AccountStatus
from app.integrations.storage.base import StorageBucket
from tests.support.access_tokens import sign_access_token
from tests.support.authenticated_requests import (
    NOW,
    assert_problem,
    build_bearer_header,
    build_claims,
    save_user,
)
from tests.support.disk_writes import refuse_disk_writes
from tests.support.form_requests import (
    FORM_CONTENT_TYPE,
    build_form,
    build_form_part,
    build_strangely_framed_forms,
)
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    NOTHING_SAVED,
    ObservedBody,
    UploadState,
    build_page_files,
    list_saved_pages,
    read_upload_state,
    save_letter_user,
    with_upload_key,
)
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.pdf_samples import build_pdf, build_pdf_objects, write_pdf
from tests.support.pdf_source_requests import build_pdf_with_exact_size
from tests.support.problem_details import read_field_errors
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.uploaded_file_samples import HEIC_START, JPEG_START, PNG_START

pytestmark = [allure.feature("letters")]

UPLOAD_STORY = "PRD U-01"
ROUTE_STORY = "API_DESIGN §4.5"
ACCESS_STORY = "API_DESIGN §2.2"
UPLOAD_CHECK_STORY = "SECURITY §8"
ENCRYPTION_STORY = "SECURITY §5.2"
LIMIT_STORY = "PRD B-07"

MEGABYTE = 1024 * 1024
TEN_MEGABYTES = 10 * MEGABYTE
PROCESS_LETTER_TASK_NAME = "app.features.letters.tasks.process_letter"

# A complete form, for requests whose body must never be read.
GOOD_FORM = build_form(build_form_part(JPEG_START))
FORM_HEADER = {"Content-Type": FORM_CONTENT_TYPE}


async def test_upload_letter_saves_the_letter_and_returns_it(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    # Arrange: every allowed type; the PDF has 3 pages, but it is one file.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    contents = [JPEG_START, build_pdf(page_count=3), PNG_START, HEIC_START]

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH,
        files=build_page_files(*contents),
        headers=with_upload_key(header),
    )

    # Assert: the exact answer, so an internal value can never be added to it.
    assert response.status_code == 202
    answer = response.json()
    saved_pages = await list_saved_pages(test_database_engine)
    created_at = answer.pop("created_at", "")
    transaction_number = answer.pop("transaction_number", "")
    assert answer == {
        "id": str(saved_pages[0].letter_id),
        "authority": None,
        "processing_status": "queued",
        "processing_step": None,
        "error_code": None,
        "is_retryable": False,
        "authority_recognition_confidence": None,
        "authority_changed_by_user_at": None,
        "letter_kind": "uploaded",
        "letter_date": None,
        "is_header_confirmed": False,
        "deadline": {
            "extracted_deadline": None,
            "user_deadline": None,
            "effective_deadline": None,
        },
        "pages": [
            {
                "id": str(saved_page.id),
                "page_number": saved_page.page_number,
                "content_type": saved_page.content_type,
            }
            for saved_page in saved_pages
        ],
        "explanation_chat": None,
    }
    assert created_at.endswith("Z")
    assert transaction_number.startswith("TX-")

    # Assert: the pages have the order of the upload and the real types.
    assert [(page.page_number, page.content_type) for page in saved_pages] == [
        (1, "image/jpeg"),
        (2, "application/pdf"),
        (3, "image/png"),
        (4, "image/heic"),
    ]
    assert await read_upload_state(test_database_engine, user_id) == UploadState(
        ["queued"], ["started"], 4, 1
    )
    assert task_sender.sent_tasks == [(PROCESS_LETTER_TASK_NAME, UUID(answer["id"]))]
    assert storage_adapter.deleted_paths == []


async def test_upload_letter_stores_every_file_encrypted_for_its_own_path(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    contents = [JPEG_START + b"one", JPEG_START + b"two"]

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH,
        files=build_page_files(*contents),
        headers=with_upload_key(header),
    )

    # Assert: the paths of the rows, in the folder of the user and the letter.
    assert response.status_code == 202
    saved_pages = await list_saved_pages(test_database_engine)
    paths = [saved_page.storage_path for saved_page in saved_pages]
    assert set(storage_adapter.files) == {
        (StorageBucket.LETTERS, path) for path in paths
    }
    folder = f"{user_id}/{response.json().get('id')}/"
    assert [path.startswith(folder) for path in paths] == [True, True]

    # Assert: nobody can read the stored bytes, and each page opens only under
    # its own path.
    for stored_bytes in storage_adapter.files.values():
        assert b"invented picture" not in stored_bytes
    keys = access_level_application.state.encryption_keys
    for path, content in zip(paths, contents, strict=True):
        assert content == await read_encrypted_file(
            StorageBucket.LETTERS,
            path,
            storage_adapter=storage_adapter,
            encryption_keys=keys,
        )
    first_key, second_key = [(StorageBucket.LETTERS, path) for path in paths]
    storage_adapter.files[second_key] = storage_adapter.files[first_key]
    with pytest.raises(DecryptionFailedError):
        await read_encrypted_file(
            StorageBucket.LETTERS,
            paths[1],
            storage_adapter=storage_adapter,
            encryption_keys=keys,
        )


async def test_upload_letter_saves_the_key_version_of_every_file(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("SECURITY §5.3")

    # Arrange: a second key is current now.
    _user_id, header = await save_letter_user(test_database_engine, signing_key)
    old_keys = access_level_application.state.encryption_keys
    access_level_application.state.encryption_keys = EncryptionKeys(
        keys_by_version={**old_keys.keys_by_version, 7: bytes(range(50, 82))},
        current_version=7,
    )

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH,
        files=build_page_files(JPEG_START + b"one", JPEG_START + b"two"),
        headers=with_upload_key(header),
    )

    # Assert
    assert response.status_code == 202
    saved_pages = await list_saved_pages(test_database_engine)
    assert [saved_page.file_key_version for saved_page in saved_pages] == [7, 7]
    assert {stored_bytes[0] for stored_bytes in storage_adapter.files.values()} == {7}


async def test_upload_letter_never_writes_to_the_disk(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: the first request loads everything that Python loads only once.
    _, header = await save_letter_user(test_database_engine, signing_key)
    await server_error_client.post(
        LETTERS_ROUTE_PATH,
        files=build_page_files(JPEG_START),
        headers=with_upload_key(header),
    )
    big_page = JPEG_START + bytes(3 * MEGABYTE)

    # Act: one good upload, and one that is refused after it was read.
    with refuse_disk_writes() as refused_paths:
        response = await server_error_client.post(
            LETTERS_ROUTE_PATH,
            files=build_page_files(*[big_page] * 3),
            headers=with_upload_key(header),
        )
        refused_response = await server_error_client.post(
            LETTERS_ROUTE_PATH,
            files=build_page_files(big_page, b"x" * MEGABYTE * 2),
            headers=with_upload_key(header),
        )

    # Assert
    assert refused_paths == []
    assert response.status_code == 202
    assert refused_response.status_code == 415
    assert storage_adapter.upload_count == 4


async def test_upload_letter_sends_the_task_only_after_the_commit(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("RULES §4.2")

    # Arrange: look at the rows and files when the task is sent.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    seen: list[tuple[UploadState, int]] = []

    async def _look() -> None:
        state = await read_upload_state(test_database_engine, user_id)
        seen.append((state, storage_adapter.upload_count))

    task_sender.before_send = _look

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH,
        files=build_page_files(JPEG_START, PNG_START),
        headers=with_upload_key(header),
    )

    # Assert: the worker would find the letter and all of its files.
    assert response.status_code == 202
    assert seen == [(UploadState(["queued"], ["started"], 2, 1), 2)]


async def _send_unread_body(
    client: httpx.AsyncClient, header: dict[str, str]
) -> tuple[httpx.Response, ObservedBody]:
    body = ObservedBody([GOOD_FORM])
    response = await client.post(
        LETTERS_ROUTE_PATH, content=body, headers=with_upload_key(header) | FORM_HEADER
    )
    return response, body


async def test_upload_letter_reads_no_byte_of_a_stranger(
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Act
    response, body = await _send_unread_body(server_error_client, {})

    # Assert
    assert_problem(response, 401, "authentication_required", "Authentication required")
    assert body.read_count == 0


async def test_upload_letter_reads_no_byte_when_the_profile_is_incomplete(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.VERIFIED)
    token = sign_access_token(build_claims(user_id), signing_key)

    # Act
    response, body = await _send_unread_body(
        server_error_client, build_bearer_header(token)
    )

    # Assert
    assert response.status_code == 403
    assert response.json().get("code") == "profile_incomplete"
    assert body.read_count == 0


async def test_upload_letter_reads_no_byte_of_a_read_only_account(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD B-09")

    # Arrange
    user_id, header = await save_letter_user(
        test_database_engine, signing_key, is_read_only=True
    )

    # Act
    response, body = await _send_unread_body(server_error_client, header)

    # Assert
    assert response.status_code == 403
    assert response.json().get("code") == "account_read_only"
    assert body.read_count == 0
    assert await read_upload_state(test_database_engine, user_id) == NOTHING_SAVED


async def test_upload_letter_reads_no_byte_over_the_rate_limit(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange: one upload per hour, and the user has used it.
    access_level_application.state.rate_limit_groups = replace(
        access_level_application.state.rate_limit_groups,
        upload=RateLimit(
            name="upload",
            limit=1,
            window_seconds=3600,
            allow_requests_when_store_unavailable=False,
        ),
    )
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    first_response, _ = await _send_unread_body(server_error_client, header)

    # Act
    response, body = await _send_unread_body(server_error_client, header)

    # Assert
    assert first_response.status_code == 202
    assert response.status_code == 429
    assert response.json().get("code") == "rate_limited"
    assert body.read_count == 0
    state = await read_upload_state(test_database_engine, user_id)
    assert state.used_count == 1


async def test_upload_letter_reads_no_byte_when_the_limit_store_is_down(
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange
    _, header = await save_letter_user(test_database_engine, signing_key)
    rate_limit_counter_store.is_unavailable = True

    # Act
    response, body = await _send_unread_body(server_error_client, header)

    # Assert
    assert response.status_code == 503
    assert response.json().get("code") == "service_unavailable"
    assert body.read_count == 0


@pytest.mark.parametrize(
    ("contents", "status", "code", "file_position"),
    [
        pytest.param([b""], 415, "unsupported_file_type", 0, id="0-bytes"),
        pytest.param([b"\xff"], 415, "unsupported_file_type", 0, id="1-byte"),
        pytest.param(
            [JPEG_START, PNG_START, b"Ein erfundener Text."],
            415,
            "unsupported_file_type",
            2,
            id="third-file-is-a-text",
        ),
        pytest.param([JPEG_START] * 11, 422, "too_many_pages", 10, id="11-files"),
        pytest.param([JPEG_START] * 50, 422, "too_many_pages", 10, id="50-files"),
        pytest.param(
            [build_pdf(page_count=9), JPEG_START, JPEG_START],
            422,
            "too_many_pages",
            2,
            id="11-pages-in-3-files",
        ),
        pytest.param(
            [
                JPEG_START,
                write_pdf(
                    build_pdf_objects(catalog_entries=b"/OpenAction<</S/JavaScript>>")
                ),
            ],
            422,
            "invalid_pdf",
            1,
            id="pdf-with-javascript",
        ),
    ],
)
async def test_upload_letter_refuses_wrong_files_and_names_the_position(
    contents: list[bytes],
    status: int,
    code: str,
    file_position: int,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(UPLOAD_CHECK_STORY)

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH,
        files=build_page_files(*contents),
        headers=with_upload_key(header),
    )

    # Assert
    assert response.status_code == status
    assert response.json().get("code") == code
    assert response.json().get("file_position") == file_position
    assert await read_upload_state(test_database_engine, user_id) == NOTHING_SAVED
    assert storage_adapter.upload_count == 0
    assert task_sender.sent_tasks == []


async def test_upload_letter_accepts_ten_files(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(UPLOAD_CHECK_STORY)

    # Arrange
    _, header = await save_letter_user(test_database_engine, signing_key)

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH,
        files=build_page_files(*[JPEG_START] * 10),
        headers=with_upload_key(header),
    )

    # Assert
    assert response.status_code == 202
    page_numbers = [page.get("page_number") for page in response.json().get("pages")]
    assert page_numbers == list(range(1, 11))


async def test_upload_letter_accepts_exactly_10_megabytes_and_no_byte_more(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(UPLOAD_CHECK_STORY)

    # Arrange
    _, header = await save_letter_user(test_database_engine, signing_key)

    # Act
    largest_response = await server_error_client.post(
        LETTERS_ROUTE_PATH,
        files=build_page_files(build_pdf_with_exact_size(TEN_MEGABYTES)),
        headers=with_upload_key(header),
    )
    too_large_response = await server_error_client.post(
        LETTERS_ROUTE_PATH,
        files=build_page_files(
            JPEG_START, build_pdf_with_exact_size(TEN_MEGABYTES + 1)
        ),
        headers=with_upload_key(header),
    )

    # Assert
    assert largest_response.status_code == 202
    assert_problem(
        too_large_response, 413, "file_too_large", "File is larger than 10 MB"
    )
    assert too_large_response.json().get("file_position") == 1
    assert storage_adapter.upload_count == 1


async def test_upload_letter_stops_a_long_request_without_a_length(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §1.8")

    # Arrange: 45 MB in pieces of 1 MB, and no header says how much comes.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    form = build_form(*[build_form_part(JPEG_START + bytes(9 * MEGABYTE))] * 5)
    body = ObservedBody(
        [form[start : start + MEGABYTE] for start in range(0, len(form), MEGABYTE)]
    )

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH, content=body, headers=with_upload_key(header) | FORM_HEADER
    )

    # Assert: reading stopped directly after 30 MB.
    assert response.status_code == 413
    assert response.json().get("code") == "request_too_large"
    assert "content-length" not in response.request.headers
    assert body.read_count == 31
    assert await read_upload_state(test_database_engine, user_id) == NOTHING_SAVED


@pytest.mark.parametrize(
    ("body", "pointer", "code"),
    [
        pytest.param(build_form(), "/pages", "required", id="no-file"),
        pytest.param(
            build_form(build_form_part(b"Text", file_name=None)),
            "/pages",
            "invalid_format",
            id="text-instead-of-a-file",
        ),
        pytest.param(
            build_form(
                build_form_part(JPEG_START),
                build_form_part(b"tk", field_name="authority_id", file_name=None),
            ),
            "/authority_id",
            "invalid_format",
            id="unknown-field",
        ),
    ],
)
async def test_upload_letter_returns_422_with_a_pointer_for_a_wrong_form(
    body: bytes,
    pointer: str,
    code: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH, content=body, headers=with_upload_key(header) | FORM_HEADER
    )

    # Assert
    assert response.status_code == 422
    assert response.json().get("code") == "validation_failed"
    assert read_field_errors(response) == [(pointer, code)]
    assert await read_upload_state(test_database_engine, user_id) == NOTHING_SAVED


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"kein Formular", id="no-form"),
        # The first page is complete, so only the missing end shows the loss.
        pytest.param(build_form_part(JPEG_START) * 2, id="cut-off"),
        *[
            pytest.param(body, id=name)
            for name, body in build_strangely_framed_forms(
                build_form(build_form_part(JPEG_START))
            ).items()
        ],
    ],
)
async def test_upload_letter_returns_400_for_a_broken_form(
    body: bytes,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §3.3")

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH, content=body, headers=with_upload_key(header) | FORM_HEADER
    )

    # Assert
    assert response.status_code == 400
    assert response.json().get("code") == "malformed_request"
    assert await read_upload_state(test_database_engine, user_id) == NOTHING_SAVED


async def test_upload_letter_returns_403_when_the_monthly_limit_is_used_up(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange
    user_id, header = await save_letter_user(
        test_database_engine, signing_key, transaction_limit=1
    )
    files = build_page_files(JPEG_START)

    # Act: a wrong file is named first, also when the limit is used up.
    first_response = await server_error_client.post(
        LETTERS_ROUTE_PATH, files=files, headers=with_upload_key(header)
    )
    second_response = await server_error_client.post(
        LETTERS_ROUTE_PATH, files=files, headers=with_upload_key(header)
    )
    wrong_file_response = await server_error_client.post(
        LETTERS_ROUTE_PATH,
        files=build_page_files(b"Text"),
        headers=with_upload_key(header),
    )

    # Assert
    assert first_response.status_code == 202
    assert second_response.status_code == 403
    assert second_response.json().get("code") == "transaction_limit_reached"
    assert wrong_file_response.status_code == 415
    assert await read_upload_state(test_database_engine, user_id) == UploadState(
        ["queued"], ["started"], 1, 1
    )
    assert storage_adapter.upload_count == 1
    assert len(task_sender.sent_tasks) == 1


async def test_upload_letter_passes_a_limit_per_authority(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange: nobody knows the authority yet, so the worker checks it later.
    _, header = await save_letter_user(
        test_database_engine,
        signing_key,
        transaction_limit=1,
        limit_scope=LimitScope.PER_AUTHORITY,
    )

    # Act
    responses = [
        await server_error_client.post(
            LETTERS_ROUTE_PATH,
            files=build_page_files(JPEG_START),
            headers=with_upload_key(header),
        )
        for _ in range(2)
    ]

    # Assert
    assert [response.status_code for response in responses] == [202, 202]


async def test_upload_letter_never_uses_name_type_and_content_of_a_file(
    caplog: pytest.LogCaptureFixture,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("SECURITY §7")

    # Arrange: a name that wants to leave its folder, with Bengali letters.
    _, header = await save_letter_user(test_database_engine, signing_key)
    name_and_type = ("../../geheim/চিঠি-Muster.pdf", "text/x-erfunden")

    async def _send(content: bytes) -> httpx.Response:
        file_part = (name_and_type[0], content, name_and_type[1])
        return await server_error_client.post(
            LETTERS_ROUTE_PATH,
            files=[("pages", file_part)],
            headers=with_upload_key(header),
        )

    # Act: a good file, a refused one, and one that cannot be stored.
    with caplog.at_level(logging.DEBUG, logger="app"):
        good_response = await _send(JPEG_START)
        refused_response = await _send(b"invented picture without a type")
        storage_adapter.is_unavailable = True
        failed_response = await _send(JPEG_START)

    # Assert: no part of the client's texts and no path is anywhere.
    responses = [good_response, refused_response, failed_response]
    assert [response.status_code for response in responses] == [202, 415, 503]
    [saved_page, *_] = await list_saved_pages(test_database_engine)
    visible_texts = [
        *[response.text for response in responses],
        *[str(vars(record)) for record in caplog.records],
    ]
    client_texts = ["geheim", "চিঠি", "Muster", "x-erfunden", "invented picture"]
    internal_texts = ["storage_path", saved_page.storage_path]
    for visible_text in visible_texts:
        for hidden_text in client_texts + internal_texts:
            assert hidden_text not in visible_text
    for client_text in client_texts:
        assert client_text not in str(list(storage_adapter.files))


async def test_upload_letter_uses_the_app_clock_for_the_month(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    _, header = await save_letter_user(test_database_engine, signing_key)

    # Act
    await server_error_client.post(
        LETTERS_ROUTE_PATH,
        files=build_page_files(JPEG_START),
        headers=with_upload_key(header),
    )

    # Assert: the start has the time of the limit check, which used the clock.
    async with create_session_factory(test_database_engine)() as session:
        started_at = await session.scalar(select(Transaction.started_at))
    assert started_at == NOW
