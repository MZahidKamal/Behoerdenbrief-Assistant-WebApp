"""API tests: an admin adds a text or URL source (API_DESIGN §5.3, PRD AD-02)."""

import asyncio
import hashlib
import json
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.admin import repository as admin_repository
from app.features.knowledge.models import KnowledgeSource
from tests.factories.knowledge import build_knowledge_source
from tests.support.admin_requests import (
    read_audit_rows,
    save_account_and_build_header,
)
from tests.support.authenticated_requests import assert_problem
from tests.support.database_rows import count_rows
from tests.support.knowledge_requests import (
    KNOWLEDGE_SOURCES_ROUTE_PATH,
    read_source,
    save_authority,
    save_source,
    wait_until_a_statement_waits,
)
from tests.support.problem_details import read_field_errors

pytestmark = [allure.feature("knowledge")]

CREATION_STORY = "PRD AD-02"
FIELD_LIMITS_STORY = "API_DESIGN §1.12"
SOURCES_STORY = "API_DESIGN §5.3"
AUDIT_STORY = "PRD AD-13"
UNIQUE_ADDRESS_STORY = "DATA_MODEL §5"


async def test_create_url_source_returns_202_with_fixed_address(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CREATION_STORY)

    # Arrange: an admin prepares sources before the authority is activated.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine, is_active=False)

    # Act
    response = await server_error_client.post(
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        json={
            "authority_id": str(authority_id),
            "source_type": "url",
            "title": "  Übersicht  ",
            "source_url": " https://BÜCHER.example:443/Übersicht?q=%c3%bc#teil ",
        },
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 202
    response_body = response.json()
    source_id = UUID(response_body.pop("id"))
    assert response_body.pop("created_at") is not None
    assert response_body.pop("updated_at") is not None
    fixed_address = "https://xn--bcher-kva.example/%C3%9Cbersicht?q=%C3%BC"
    assert response_body == {
        "authority_id": str(authority_id),
        "source_type": "url",
        "title": "Übersicht",
        "source_url": fixed_address,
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
    }
    source = await read_source(test_database_engine, source_id)
    assert source is not None
    assert source.source_url == fixed_address
    assert source.indexing_status == "pending"
    assert source.next_crawl_at is None


async def test_create_text_source_saves_trimmed_text(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CREATION_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)

    # Act
    response = await server_error_client.post(
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        json=_build_text_body(authority_id, text_content="\n Ein Text. \n"),
        headers=admin_header,
    )

    # Assert: only the route for one source returns the text.
    assert response.status_code == 202
    assert response.json().get("text_content") is None
    assert response.json().get("source_url") is None
    source = await read_source(test_database_engine, UUID(response.json().get("id")))
    assert source is not None
    assert source.source_type == "text"
    assert source.text_content == "Ein Text."


async def test_create_url_source_writes_audit_entry_with_its_values(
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
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        json=_build_url_body(
            authority_id, title="Seite", source_url="https://amt.example/seite"
        ),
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
                "source_type": {"old": None, "new": "url"},
                "title": {"old": None, "new": "Seite"},
                "source_url": {"old": None, "new": "https://amt.example/seite"},
            },
        }
    ]


async def test_create_text_source_never_copies_the_text_into_the_audit_log(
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
    text_content = "Größe: ein erfundener Text."

    # Act
    response = await server_error_client.post(
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        json=_build_text_body(authority_id, title="Text", text_content=text_content),
        headers=admin_header,
    )

    # Assert: the length counts characters, and the hash proves the content.
    assert response.status_code == 202
    [audit_row] = await read_audit_rows(test_database_engine, admin_user_id)
    assert audit_row.get("change_details") == {
        "authority_id": {"old": None, "new": str(authority_id)},
        "source_type": {"old": None, "new": "text"},
        "title": {"old": None, "new": "Text"},
        "text_content": {
            "old": None,
            "new": {
                "character_count": 27,
                "sha256": hashlib.sha256(text_content.encode("utf-8")).hexdigest(),
            },
        },
    }


async def test_create_source_saves_nothing_when_the_audit_entry_fails(
    monkeypatch: pytest.MonkeyPatch,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)

    async def fail_to_write(*_arguments: object) -> None:
        raise RuntimeError("The audit entry cannot be written.")

    monkeypatch.setattr(admin_repository, "add_admin_audit_log", fail_to_write)

    # Act
    response = await server_error_client.post(
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        json=_build_url_body(authority_id),
        headers=admin_header,
    )

    # Assert: no admin change without its entry.
    assert response.status_code == 500
    assert await _count_sources(test_database_engine) == 0


async def test_create_source_returns_422_for_unknown_authority(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )

    # Act
    response = await server_error_client.post(
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        json=_build_url_body(uuid4()),
        headers=admin_header,
    )

    # Assert
    assert_problem(response, 422, "authority_not_found", "Authority not found")
    assert await read_audit_rows(test_database_engine, admin_user_id) == []


@pytest.mark.parametrize("source_type", ["url", "text"])
async def test_create_source_returns_422_for_field_of_other_type(
    source_type: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange: both contents are sent, and only one fits the type.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)
    request_body = _build_url_body(
        authority_id, source_type=source_type, text_content="Ein Text."
    )

    # Act
    response = await server_error_client.post(
        KNOWLEDGE_SOURCES_ROUTE_PATH, json=request_body, headers=admin_header
    )

    # Assert
    assert_problem(
        response,
        422,
        "field_not_allowed_for_source_type",
        "Field not allowed for source type",
    )
    assert await _count_sources(test_database_engine) == 0


@pytest.mark.parametrize(
    ("changed_values", "removed_field", "pointer", "code"),
    [
        ({}, "authority_id", "/authority_id", "required"),
        ({}, "source_type", "/source_type", "required"),
        ({}, "title", "/title", "required"),
        ({}, "source_url", "/source_url", "required"),
        ({"source_url": None}, None, "/source_url", "required"),
        ({"source_type": "text"}, "source_url", "/text_content", "required"),
        ({"source_type": "pdf"}, None, "/source_type", "invalid_format"),
        ({"source_type": "video"}, None, "/source_type", "invalid_format"),
        ({"storage_path": "a.pdf"}, None, "/storage_path", "invalid_format"),
        ({"authority_id": "no-uuid"}, None, "/authority_id", "invalid_format"),
        ({"title": "   "}, None, "/title", "too_short"),
        ({"title": "A" * 301}, None, "/title", "too_long"),
        ({"title": "A\x00B"}, None, "/title", "invalid_format"),
        ({"title": "A\nB"}, None, "/title", "invalid_format"),
        ({"title": "A\u200bB"}, None, "/title", "invalid_format"),
        ({"source_url": "http://amt.example/"}, None, "/source_url", "invalid_format"),
        ({"source_url": "https://10.0.0.1/"}, None, "/source_url", "invalid_format"),
        ({"source_url": "https://a.de/\x00b"}, None, "/source_url", "invalid_format"),
        (
            {"source_url": "https://amt.example/" + "ü" * 400},
            None,
            "/source_url",
            "too_long",
        ),
    ],
)
async def test_create_url_source_returns_422_for_wrong_field(
    changed_values: dict[str, object],
    removed_field: str | None,
    pointer: str,
    code: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)
    request_body = _build_url_body(authority_id) | changed_values
    if removed_field is not None:
        del request_body[removed_field]

    # Act
    response = await server_error_client.post(
        KNOWLEDGE_SOURCES_ROUTE_PATH, json=request_body, headers=admin_header
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [(pointer, code)]
    assert await _count_sources(test_database_engine) == 0


@pytest.mark.parametrize(
    ("text_content", "code"),
    [
        ("   ", "too_short"),
        ("A" * 200_001, "too_long"),
        ("A\x00B", "invalid_format"),
    ],
    ids=["only-spaces", "too-long", "nul-character"],
)
async def test_create_text_source_returns_422_for_wrong_text(
    text_content: str,
    code: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)

    # Act
    response = await server_error_client.post(
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        json=_build_text_body(authority_id, text_content=text_content),
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [("/text_content", code)]


@pytest.mark.parametrize("field_name", ["title", "text_content"])
async def test_create_source_returns_422_for_half_of_a_surrogate_pair(
    field_name: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange: raw JSON text, so the escape is sent exactly as written here.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)
    request_body = _build_text_body(authority_id, **{field_name: "PLACEHOLDER"})
    raw_body = json.dumps(request_body).replace("PLACEHOLDER", r"A\ud800B")

    # Act
    response = await server_error_client.post(
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        content=raw_body,
        headers=admin_header | {"Content-Type": "application/json"},
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [(f"/{field_name}", "invalid_format")]
    assert await _count_sources(test_database_engine) == 0


async def test_create_source_accepts_values_at_the_limits(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)
    longest_address = "https://amt.example/".ljust(2000, "a")

    # Act
    url_response = await server_error_client.post(
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        json=_build_url_body(authority_id, title="Ü" * 300, source_url=longest_address),
        headers=admin_header,
    )
    text_response = await server_error_client.post(
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        json=_build_text_body(authority_id, text_content="ü" * 200_000),
        headers=admin_header,
    )

    # Assert
    assert url_response.status_code == 202
    assert url_response.json().get("source_url") == longest_address
    assert text_response.status_code == 202


async def test_create_source_returns_409_for_address_in_other_spelling(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(UNIQUE_ADDRESS_STORY)

    # Arrange
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)
    await save_source(
        test_database_engine,
        authority_id=authority_id,
        source_url="https://amt.example/%C3%9Cbersicht",
    )

    # Act
    response = await server_error_client.post(
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        json=_build_url_body(
            authority_id, source_url="https://AMT.example/Übersicht#oben"
        ),
        headers=admin_header,
    )

    # Assert
    assert_problem(
        response, 409, "knowledge_source_url_exists", "Knowledge source URL exists"
    )
    assert await _count_sources(test_database_engine) == 1
    assert await read_audit_rows(test_database_engine, admin_user_id) == []


async def test_create_source_accepts_address_of_another_authority(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(UNIQUE_ADDRESS_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    await save_source(test_database_engine, source_url="https://amt.example/seite")
    other_authority_id = await save_authority(test_database_engine)

    # Act
    response = await server_error_client.post(
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        json=_build_url_body(
            other_authority_id, source_url="https://amt.example/seite"
        ),
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 202


async def test_create_source_returns_409_when_other_request_commits_first(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(UNIQUE_ADDRESS_STORY)

    # Arrange: another transaction has saved the address, but not committed it.
    # A SELECT before the INSERT could not see this row.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)
    source_url = "https://amt.example/seite"
    async with create_session_factory(test_database_engine)() as other_session:
        other_session.add(build_knowledge_source(authority_id, source_url=source_url))
        await other_session.flush()

        # Act: the request waits for the other transaction, which then commits.
        waiting_request = asyncio.create_task(
            server_error_client.post(
                KNOWLEDGE_SOURCES_ROUTE_PATH,
                json=_build_url_body(authority_id, source_url=source_url),
                headers=admin_header,
            )
        )
        await wait_until_a_statement_waits(test_database_engine)
        await other_session.commit()
    response = await waiting_request

    # Assert
    assert_problem(
        response, 409, "knowledge_source_url_exists", "Knowledge source URL exists"
    )
    assert await _count_sources(test_database_engine) == 1


async def test_create_source_saves_one_of_two_requests_at_the_same_time(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(UNIQUE_ADDRESS_STORY)

    # Arrange
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)
    request_body = _build_url_body(authority_id)

    # Act
    responses = await asyncio.gather(
        *(
            server_error_client.post(
                KNOWLEDGE_SOURCES_ROUTE_PATH, json=request_body, headers=admin_header
            )
            for _ in range(2)
        )
    )

    # Assert
    assert sorted(response.status_code for response in responses) == [202, 409]
    assert await _count_sources(test_database_engine) == 1
    assert len(await read_audit_rows(test_database_engine, admin_user_id)) == 1


def _build_url_body(authority_id: UUID, **changed_values: object) -> dict[str, object]:
    # A valid body for a web page; the arguments replace or add single values.
    return {
        "authority_id": str(authority_id),
        "source_type": "url",
        "title": "Seite",
        "source_url": "https://amt.example/seite",
    } | changed_values


def _build_text_body(authority_id: UUID, **changed_values: object) -> dict[str, object]:
    # A valid body for a text; the arguments replace single values.
    return {
        "authority_id": str(authority_id),
        "source_type": "text",
        "title": "Text",
        "text_content": "Ein erfundener Text.",
    } | changed_values


async def _count_sources(engine: AsyncEngine) -> int:
    async with create_session_factory(engine)() as session:
        return await count_rows(session, KnowledgeSource)
