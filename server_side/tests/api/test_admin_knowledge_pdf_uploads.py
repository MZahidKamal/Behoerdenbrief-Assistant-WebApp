"""API tests: an admin uploads a PDF source (API_DESIGN §5.3, PRD AD-02).

What happens to the files of a replaced or deleted source is tested in
`test_admin_knowledge_pdf_files.py`.
"""

import hashlib
import logging
from datetime import timedelta
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.users.constants import UserRole
from app.integrations.storage.base import StorageBucket
from tests.support.admin_requests import (
    FRESH_SESSION_START,
    read_audit_rows,
    save_account_and_build_header,
)
from tests.support.authenticated_requests import (
    NOW,
    assert_problem,
    build_bearer_header,
    save_user_and_sign_admin_token,
)
from tests.support.form_requests import (
    FORM_CONTENT_TYPE,
    build_form,
    build_form_part,
    build_strangely_framed_forms,
)
from tests.support.knowledge_requests import (
    PDF_UPLOADS_ROUTE_PATH,
    read_source,
    save_authority,
)
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.pdf_samples import build_pdf, build_pdf_objects, write_pdf
from tests.support.pdf_source_requests import (
    CREATE_ROUTE,
    NEW_PDF,
    PDF_ROUTES,
    REPLACE_ROUTE,
    build_pdf_with_exact_size,
    count_sources,
    prepare_pdf_request,
    read_storage_paths,
)
from tests.support.problem_details import read_field_errors
from tests.support.uploaded_file_samples import HEIC_START, JPEG_START, PNG_START

pytestmark = [allure.feature("knowledge")]

CREATE_STORY = "PRD AD-02"
SOURCES_STORY = "API_DESIGN §5.3"
FIELD_LIMITS_STORY = "API_DESIGN §1.12"
ACCESS_STORY = "API_DESIGN §2.2"
AUDIT_STORY = "PRD AD-13"
UPLOAD_CHECK_STORY = "SECURITY §8"

TEN_MEGABYTES = 10 * 1024 * 1024
THIRTY_MEGABYTES = 30 * 1024 * 1024

# What httpx sends as one file: name, content and content type.
type FilePart = tuple[str | None, bytes, str] | tuple[None, bytes]
GOOD_FILE: FilePart = ("merkblatt.pdf", NEW_PDF, "application/pdf")


async def test_create_pdf_source_saves_the_file_and_a_pending_source(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CREATE_STORY)

    # Arrange: an admin prepares the sources before the authority is active.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine, is_active=False)

    # Act
    response = await server_error_client.post(
        PDF_UPLOADS_ROUTE_PATH,
        data={"authority_id": str(authority_id), "title": " Merkblatt für Über-18 "},
        files={"file": GOOD_FILE},
        headers=admin_header,
    )

    # Assert: the exact answer, so an internal value can never be added to it.
    assert response.status_code == 202
    answer = response.json()
    source = await read_source(test_database_engine, UUID(answer.get("id")))
    assert source is not None
    assert answer == {
        "id": str(source.id),
        "authority_id": str(authority_id),
        "source_type": "pdf",
        "title": "Merkblatt für Über-18",
        "source_url": None,
        "text_content": None,
        "indexing_status": "pending",
        "error_code": None,
        "chunk_count": 0,
        "page_count": None,
        "empty_page_count": None,
        "skipped_document_count": None,
        "last_indexed_at": None,
        "next_crawl_at": None,
        "searchable_until": None,
        "created_at": source.created_at.isoformat().replace("+00:00", "Z"),
        "updated_at": source.updated_at.isoformat().replace("+00:00", "Z"),
    }
    # Assert: the file is stored as it is, in the folder of the authority.
    assert source.storage_path is not None
    assert source.storage_path.startswith(f"{authority_id}/")
    assert storage_adapter.files == {
        (StorageBucket.SOURCES, source.storage_path): NEW_PDF
    }


async def test_create_pdf_source_logs_only_size_and_hash_of_the_file(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)

    # Act
    response = await server_error_client.post(
        PDF_UPLOADS_ROUTE_PATH,
        data={"authority_id": str(authority_id), "title": "Merkblatt"},
        files={"file": GOOD_FILE},
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 202
    assert await read_audit_rows(test_database_engine, admin_user_id) == [
        {
            "action_type": "create",
            "target_table": "knowledge_sources",
            "target_id": response.json().get("id"),
            "change_details": {
                "authority_id": {"old": None, "new": str(authority_id)},
                "source_type": {"old": None, "new": "pdf"},
                "title": {"old": None, "new": "Merkblatt"},
                "file": {
                    "old": None,
                    "new": {
                        "byte_count": len(NEW_PDF),
                        "sha256": hashlib.sha256(NEW_PDF).hexdigest(),
                    },
                },
            },
        }
    ]


async def test_create_pdf_source_returns_422_for_unknown_authority(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )

    # Act
    response = await server_error_client.post(
        PDF_UPLOADS_ROUTE_PATH,
        data={"authority_id": str(uuid4()), "title": "Merkblatt"},
        files={"file": GOOD_FILE},
        headers=admin_header,
    )

    # Assert: the authority is checked before the upload.
    assert response.status_code == 422
    assert response.json().get("code") == "authority_not_found"
    assert storage_adapter.upload_count == 0
    assert await count_sources(test_database_engine) == 0


@pytest.mark.parametrize("route_name", PDF_ROUTES)
@pytest.mark.parametrize(
    ("file_content", "status", "code", "title"),
    [
        pytest.param(
            file_content, 415, "unsupported_file_type", "File is not a PDF", id=name
        )
        for name, file_content in {
            "empty": b"",
            "jpeg": JPEG_START,
            "png": PNG_START,
            "heic": HEIC_START,
            "text": b"Ein erfundener Text.",
            "pdf-after-one-byte": b"\n" + NEW_PDF,
        }.items()
    ]
    + [
        pytest.param(
            write_pdf(build_pdf_objects(catalog_entries=catalog_entries)),
            422,
            "invalid_pdf",
            "PDF is encrypted, damaged or has parts that are not allowed",
            id=name,
        )
        for name, catalog_entries in {
            "javascript": b"/OpenAction<</S/JavaScript>>",
            "attachment": b"/Names<</EmbeddedFiles<<>>>>",
        }.items()
    ]
    + [
        pytest.param(
            NEW_PDF[: len(NEW_PDF) // 2],
            422,
            "invalid_pdf",
            "PDF is encrypted, damaged or has parts that are not allowed",
            id="damaged",
        ),
        pytest.param(
            build_pdf(page_count=501),
            422,
            "knowledge_source_pdf_too_long",
            "Knowledge source PDF too long",
            id="501-pages",
        ),
    ],
)
async def test_pdf_route_refuses_a_file_that_is_not_allowed(
    route_name: str,
    file_content: bytes,
    status: int,
    code: str,
    title: str,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(UPLOAD_CHECK_STORY)

    # Arrange: the client says that it is a PDF in every case.
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, route_name
    )

    # Act
    response = await server_error_client.post(
        pdf_request.path,
        data=pdf_request.form_fields,
        files={"file": ("merkblatt.pdf", file_content, "application/pdf")},
        headers=admin_header,
    )

    # Assert
    assert_problem(response, status, code, title)
    assert storage_adapter.upload_count == 0
    assert await read_storage_paths(test_database_engine) == pdf_request.old_paths
    assert await read_audit_rows(test_database_engine, admin_user_id) == []


@pytest.mark.parametrize("route_name", PDF_ROUTES)
@pytest.mark.parametrize(
    ("byte_count", "status"), [(TEN_MEGABYTES, 202), (TEN_MEGABYTES + 1, 413)]
)
async def test_pdf_route_accepts_exactly_10_megabytes(
    route_name: str,
    byte_count: int,
    status: int,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(UPLOAD_CHECK_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, route_name
    )
    file_content = build_pdf_with_exact_size(byte_count)
    assert len(file_content) == byte_count

    # Act
    response = await server_error_client.post(
        pdf_request.path,
        data=pdf_request.form_fields,
        files={"file": ("merkblatt.pdf", file_content, "application/pdf")},
        headers=admin_header,
    )

    # Assert
    assert response.status_code == status
    if status == 413:
        assert_problem(response, 413, "file_too_large", "File is larger than 10 MB")
        assert storage_adapter.upload_count == 0
    else:
        assert file_content in storage_adapter.files.values()


@pytest.mark.parametrize("route_name", PDF_ROUTES)
async def test_pdf_route_accepts_500_pages(
    route_name: str,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(UPLOAD_CHECK_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, route_name
    )

    # Act
    response = await server_error_client.post(
        pdf_request.path,
        data=pdf_request.form_fields,
        files={"file": ("merkblatt.pdf", build_pdf(page_count=500))},
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 202
    assert storage_adapter.upload_count == 1


@pytest.mark.parametrize("route_name", PDF_ROUTES)
async def test_pdf_route_stops_a_request_of_more_than_30_megabytes(
    route_name: str,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §1.8")

    # Arrange: the client says how much it wants to send.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, route_name
    )
    length_header = {"Content-Length": str(THIRTY_MEGABYTES + 1)}

    # Act
    response = await server_error_client.post(
        pdf_request.path,
        data=pdf_request.form_fields,
        files={"file": GOOD_FILE},
        headers=admin_header | length_header,
    )

    # Assert
    assert response.status_code == 413
    assert response.json().get("code") == "request_too_large"


REQUIRED_FIELDS_ERRORS = [
    ("/authority_id", "required"),
    ("/title", "required"),
    ("/file", "required"),
]


@pytest.mark.parametrize(
    ("changed_fields", "field_errors"),
    [
        ({"title": " "}, [("/title", "too_short")]),
        # A form cannot tell an empty text from a missing one.
        ({"title": ""}, [("/title", "required")]),
        ({"title": "A" * 301}, [("/title", "too_long")]),
        ({"title": "A\x00B"}, [("/title", "invalid_format")]),
        ({"title": ["A", "B"]}, [("/title", "invalid_format")]),
        ({"authority_id": "keine-id"}, [("/authority_id", "invalid_format")]),
        (
            {"authority_id": [str(uuid4()), str(uuid4())]},
            [("/authority_id", "invalid_format")],
        ),
        ({"source_type": "pdf"}, [("/source_type", "invalid_format")]),
        ({"storage_path": "x"}, [("/storage_path", "invalid_format")]),
        ({"source_url": ["a", "b"]}, [("/source_url", "invalid_format")]),
    ],
)
async def test_create_pdf_source_returns_422_for_wrong_text_field(
    changed_fields: dict[str, str | list[str]],
    field_errors: list[tuple[str, str]],
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, CREATE_ROUTE
    )

    # Act
    response = await server_error_client.post(
        pdf_request.path,
        data=pdf_request.form_fields | changed_fields,
        files={"file": GOOD_FILE},
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 422
    assert response.json().get("code") == "validation_failed"
    assert read_field_errors(response) == field_errors
    assert storage_adapter.upload_count == 0


async def test_create_pdf_source_returns_422_when_every_field_is_missing(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )

    # Act: a body that is no form has no form fields.
    empty_response = await server_error_client.post(
        PDF_UPLOADS_ROUTE_PATH, headers=admin_header
    )
    json_response = await server_error_client.post(
        PDF_UPLOADS_ROUTE_PATH, json={"title": "Merkblatt"}, headers=admin_header
    )

    # Assert
    assert empty_response.status_code == 422
    assert read_field_errors(empty_response) == REQUIRED_FIELDS_ERRORS
    assert json_response.status_code == 422
    assert read_field_errors(json_response) == REQUIRED_FIELDS_ERRORS


@pytest.mark.parametrize("route_name", PDF_ROUTES)
@pytest.mark.parametrize(
    ("file_parts", "field_errors"),
    [
        pytest.param([], [("/file", "required")], id="missing"),
        pytest.param(
            [("file", ("", b"", "application/octet-stream"))],
            [("/file", "required")],
            id="no-file-chosen-in-a-browser",
        ),
        pytest.param(
            [("file", (None, b"Ein Text."))],
            [("/file", "invalid_format")],
            id="text-instead-of-a-file",
        ),
        pytest.param(
            [("file", GOOD_FILE), ("file", GOOD_FILE)],
            [("/file", "invalid_format")],
            id="two-files",
        ),
        pytest.param(
            [("file", ("a.pdf", b"kein PDF")), ("file", GOOD_FILE)],
            [("/file", "invalid_format")],
            id="only-the-last-file-is-good",
        ),
        pytest.param(
            [("file", (None, b"Ein Text.")), ("file", GOOD_FILE)],
            [("/file", "invalid_format")],
            id="text-and-file",
        ),
        pytest.param(
            [("file", GOOD_FILE), ("second_file", GOOD_FILE)],
            [("/second_file", "invalid_format")],
            id="unknown-file-field",
        ),
    ],
)
async def test_pdf_route_returns_422_when_it_does_not_get_one_file(
    route_name: str,
    file_parts: list[tuple[str, FilePart]],
    field_errors: list[tuple[str, str]],
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, route_name
    )

    # Act
    response = await server_error_client.post(
        pdf_request.path,
        data=pdf_request.form_fields,
        files=file_parts,
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == field_errors
    assert storage_adapter.upload_count == 0


async def test_replace_pdf_file_returns_422_for_an_unknown_field(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange: the title is changed with `PATCH`, never here.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, REPLACE_ROUTE
    )

    # Act
    response = await server_error_client.post(
        pdf_request.path,
        data={"title": "Neu"},
        files={"file": GOOD_FILE},
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [("/title", "invalid_format")]


async def test_create_pdf_source_returns_422_for_half_of_a_surrogate_pair(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange: the client chooses the charset of the texts, and this one can
    # build a character that Postgres cannot store.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)
    body = (
        "--grenze\r\n"
        'Content-Disposition: form-data; name="authority_id"\r\n\r\n'
        f"{authority_id}\r\n"
        "--grenze\r\n"
        'Content-Disposition: form-data; name="title"\r\n\r\n'
        "A\\ud800B\r\n"
        "--grenze\r\n"
        'Content-Disposition: form-data; name="file"; filename="a.pdf"\r\n\r\n'
    ).encode() + NEW_PDF
    content_type = "multipart/form-data; boundary=grenze; charset=unicode_escape"

    # Act
    response = await server_error_client.post(
        PDF_UPLOADS_ROUTE_PATH,
        content=body + b"\r\n--grenze--\r\n",
        headers=admin_header | {"Content-Type": content_type},
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [("/title", "invalid_format")]


@pytest.mark.parametrize("route_name", PDF_ROUTES)
@pytest.mark.parametrize(
    ("content_type", "body"),
    [
        pytest.param("multipart/form-data", b"--grenze\r\n", id="no-boundary"),
        pytest.param(
            "multipart/form-data; boundary=grenze", b"kein Formular", id="no-form"
        ),
        pytest.param(
            "multipart/form-data; boundary=grenze",
            b"--grenze\r\nContent-Disposition: form-data\r\n\r\nx\r\n--grenze--\r\n",
            id="part-without-a-name",
        ),
        *[
            pytest.param(FORM_CONTENT_TYPE, body, id=name)
            for name, body in build_strangely_framed_forms(
                build_form(build_form_part(NEW_PDF, field_name="file"))
            ).items()
        ],
    ],
)
async def test_pdf_route_returns_400_for_a_broken_form(
    route_name: str,
    content_type: str,
    body: bytes,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §3.3")

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, route_name
    )

    # Act
    response = await server_error_client.post(
        pdf_request.path,
        content=body,
        headers=admin_header | {"Content-Type": content_type},
    )

    # Assert
    assert response.status_code == 400
    assert response.json().get("code") == "malformed_request"


async def test_pdf_route_refuses_a_file_that_was_cut_off(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange: the end of the form is missing, so nobody knows whether the
    # file is complete.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, REPLACE_ROUTE
    )
    body = (
        b"--grenze\r\n"
        b'Content-Disposition: form-data; name="file"; filename="a.pdf"\r\n\r\n'
    ) + NEW_PDF

    # Act
    response = await server_error_client.post(
        pdf_request.path,
        content=body,
        headers=admin_header | {"Content-Type": "multipart/form-data; boundary=grenze"},
    )

    # Assert
    assert response.status_code in (400, 422)
    assert storage_adapter.upload_count == 0


@pytest.mark.parametrize("route_name", PDF_ROUTES)
async def test_pdf_route_never_uses_name_and_type_of_the_client(
    route_name: str,
    caplog: pytest.LogCaptureFixture,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("SECURITY §7")

    # Arrange: a name that wants to leave its folder, with Bengali letters.
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, route_name
    )
    file_part = ("../../geheim/চিঠি-Muster.pdf", NEW_PDF, "text/x-erfunden")

    # Act: once a good file, and once a file that is refused.
    with caplog.at_level(logging.DEBUG, logger="app"):
        response = await server_error_client.post(
            pdf_request.path,
            data=pdf_request.form_fields,
            files={"file": file_part},
            headers=admin_header,
        )
        refused_response = await server_error_client.post(
            pdf_request.path,
            data=pdf_request.form_fields,
            files={"file": (file_part[0], b"kein PDF", file_part[2])},
            headers=admin_header,
        )

    # Assert: no part of both texts is in any place where it could stay.
    assert response.status_code == 202
    assert refused_response.status_code == 415
    source = await read_source(test_database_engine, UUID(response.json().get("id")))
    assert source is not None
    visible_texts = [
        response.text,
        refused_response.text,
        str(await read_audit_rows(test_database_engine, admin_user_id)),
        str(list(storage_adapter.files)),
        str(vars(source)),
        *[str(vars(record)) for record in caplog.records],
    ]
    for visible_text in visible_texts:
        for client_text in ("geheim", "চিঠি", "Muster", "x-erfunden"):
            assert client_text not in visible_text
    # Assert: the path is internal too.
    assert source.storage_path is not None
    assert source.storage_path not in response.text
    assert "storage_path" not in response.text


@pytest.mark.parametrize("route_name", PDF_ROUTES)
@pytest.mark.parametrize(
    ("role", "mfa_level", "session_age", "code", "title"),
    [
        (UserRole.USER, "aal2", None, "forbidden", "Forbidden"),
        (
            UserRole.ADMIN,
            "aal1",
            None,
            "mfa_required",
            "Two-factor authentication required",
        ),
        (
            UserRole.ADMIN,
            "aal2",
            timedelta(hours=8),
            "admin_session_expired",
            "Admin session expired",
        ),
    ],
    ids=["normal-user", "admin-without-second-factor", "old-admin-session"],
)
async def test_pdf_route_returns_403_and_stores_nothing_when_no_full_admin(
    role: UserRole,
    mfa_level: str,
    session_age: timedelta | None,
    code: str,
    title: str,
    route_name: str,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Arrange: a request that works for a full admin.
    session_start = FRESH_SESSION_START if session_age is None else NOW - session_age
    user_id, access_token = await save_user_and_sign_admin_token(
        test_database_engine, signing_key, role, mfa_level, session_start
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, route_name
    )

    # Act
    response = await server_error_client.post(
        pdf_request.path,
        data=pdf_request.form_fields,
        files={"file": GOOD_FILE},
        headers=build_bearer_header(access_token),
    )

    # Assert
    assert_problem(response, 403, code, title)
    assert storage_adapter.upload_count == 0
    assert await read_storage_paths(test_database_engine) == pdf_request.old_paths
    assert await read_audit_rows(test_database_engine, user_id) == []


@pytest.mark.parametrize("route_name", PDF_ROUTES)
@pytest.mark.parametrize(
    "file_parts",
    [[("file", GOOD_FILE)], [("file", GOOD_FILE), ("file", GOOD_FILE)], []],
    ids=["good-form", "repeated-field", "missing-file"],
)
async def test_pdf_route_returns_401_first_when_not_logged_in(
    file_parts: list[tuple[str, FilePart]],
    route_name: str,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Arrange
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, route_name
    )

    # Act
    response = await server_error_client.post(
        pdf_request.path, data=pdf_request.form_fields, files=file_parts
    )

    # Assert: a stranger learns nothing about the form.
    assert_problem(response, 401, "authentication_required", "Authentication required")
    assert storage_adapter.upload_count == 0
    assert await read_storage_paths(test_database_engine) == pdf_request.old_paths
