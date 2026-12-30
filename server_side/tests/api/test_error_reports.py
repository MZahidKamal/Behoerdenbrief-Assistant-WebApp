"""API tests for the error reports (T-368): what leaves the server, and what not.

Each test sends a real request through the complete app with all middlewares.
The reports stay in memory: no test connects to Sentry.
"""

import logging
from collections.abc import AsyncIterator, Callable
from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.requests import ClientDisconnect

from app.core.dependencies import CurrentUser
from app.core.general_rate_limit_middleware import GeneralRateLimitMiddleware
from app.core.logging import current_request_id
from app.core.security import ForbiddenError
from app.features.users.constants import AccountStatus
from app.main import create_app
from app.mcp_server.http_endpoint import McpHttpEndpoint
from tests.support.access_tokens import sign_access_token
from tests.support.authenticated_requests import (
    build_bearer_header,
    build_claims,
    save_user,
)
from tests.support.error_reports import (
    TEST_COMMIT,
    TEST_SENTRY_KEY,
    run_error_reports,
)

pytestmark = [allure.feature("server")]

ERROR_REPORT_STORY = "SECURITY §15"

FAILING_PATH = "/api/v1/failing-letters/{letter_id}"

# This word is a part of every value that must stay inside the server. No name
# of a function, a file or a field in this file has it.
SECRET_WORD = "marker"  # noqa: S105  (no password: the word that is searched)

own_logger = logging.getLogger("app.error_report_test")


class LetterInput(BaseModel):
    """An input model, to make a real validation error of Pydantic."""

    page_count: int


@pytest.fixture
def application() -> FastAPI:
    """Give the real app. The test adds its failing route.

    Returns:
        A new app.
    """
    return create_app()


@pytest.fixture
async def client(application: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Give a client that gets the answer 500 instead of the app error.

    Args:
        application: The app of the test.

    Yields:
        A client that talks to the app in memory.
    """
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application, raise_app_exceptions=False),
        base_url="http://test",
    ) as http_client:
        yield http_client


def _add_failing_route(application: FastAPI, error: BaseException) -> None:
    @application.get(FAILING_PATH)
    async def show_failing_letter(letter_id: str) -> None:
        raise error


async def _call_other_server(address: str) -> None:
    # A real call of httpx, but its answer comes from memory.
    answer_from_memory = httpx.MockTransport(lambda _: httpx.Response(200))
    async with httpx.AsyncClient(transport=answer_from_memory) as other_client:
        await other_client.get(address)


def _raise_validation_error() -> None:
    LetterInput.model_validate({"page_count": "marker-validation-input"})


def _raise_database_error() -> None:
    raise IntegrityError(
        "INSERT INTO letters (title) VALUES ('marker-sql-text')",
        {"title": "marker-sql-parameter"},
        ValueError("Key (email)=(marker@example.test) already exists."),
    )


async def test_report_holds_no_private_value_when_every_place_has_one(
    application: FastAPI, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange: private values in every place that the Sentry package can read.
    @application.post(FAILING_PATH)
    async def read_failing_letter(
        letter_id: str, search: str, file: UploadFile, request: Request
    ) -> None:
        local_value = f"marker-local {letter_id} {search} {file.filename}"
        file_content = await file.read()
        await _call_other_server("https://marker-address.example.test/marker?q=marker")
        own_logger.warning("A warning %s", "marker-warning-argument")
        own_logger.error(
            "A letter could not be read %s",
            "marker-log-argument",
            extra={
                "error_type": "marker sentence with user@example.test",
                "tool_name": "search_knowledge",
                "storage_path": "marker-storage-path",
                "marker_field": "marker-value",
            },
        )
        try:
            _raise_database_error()
        except IntegrityError as database_error:
            error = RuntimeError(f"marker-error {local_value} {file_content!r}")
            error.add_note("marker-note")
            raise error from database_error

    # Act
    with run_error_reports(render_git_commit=TEST_COMMIT) as transport:
        response = await client.post(
            "/api/v1/failing-letters/marker-path",
            params={"search": "marker-query"},
            headers={
                "Authorization": "Bearer marker-token",
                "X-Private": "marker-header",
                "Cookie": "session=marker-cookie",
                "User-Agent": "marker-agent",
                "Referer": "https://marker-referer.example.test",
            },
            data={"text": "marker-body"},
            files={"file": ("marker-file-name.pdf", b"marker-file-content")},
        )

    # Assert: both reports arrived, and no byte of them holds a private value.
    assert response.status_code == 500
    assert len(transport.sent_bytes) == 2
    for sent_bytes in transport.sent_bytes:
        assert SECRET_WORD.encode() not in sent_bytes.lower()
        assert b"example.test" not in sent_bytes
        assert TEST_SENTRY_KEY.encode() not in sent_bytes


async def test_report_holds_only_allowed_fields_when_route_fails(
    application: FastAPI, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    request_ids: list[str | None] = []

    @application.get(FAILING_PATH)
    async def show_failing_letter(letter_id: str) -> None:
        request_ids.append(current_request_id.get())
        raise LookupError("marker-error")

    # Act
    with run_error_reports(render_git_commit=TEST_COMMIT) as transport:
        await client.get("/api/v1/failing-letters/42")

    # Assert: the complete event, so a new field makes this test fail.
    [event] = transport.read_events()
    [exception] = event.pop("exception")["values"]
    frames = exception.pop("stacktrace")["frames"]
    event_id = event.pop("event_id")
    request_id = event["tags"].pop("request_id")
    assert event == {
        "timestamp": "2026-12-30T12:00:00+00:00",
        "platform": "python",
        "level": "error",
        "environment": "test",
        "release": "a1b2c3d",
        "transaction": f"GET {FAILING_PATH}",
        "tags": {"part": "api", "http_method": "GET", "route": FAILING_PATH},
    }
    assert exception == {"type": "LookupError", "module": "builtins"}
    assert len(event_id) == 32
    assert [request_id] == request_ids

    # The first frame is our middleware, with its source line. The last one is
    # the test route, which is not a file of the app.
    assert frames[0]["filename"] == "app/core/error_reports.py"
    assert frames[0]["in_app"] is True
    assert frames[0]["context_line"].strip() == (
        "await self._app(scope, receive, send)"
    )
    assert frames[-1] == {
        "filename": "tests",
        "function": (
            "test_report_holds_only_allowed_fields_when_route_fails"
            ".<locals>.show_failing_letter"
        ),
        "lineno": frames[-1]["lineno"],
        "in_app": False,
    }


@pytest.mark.parametrize(
    ("raise_error", "error_type"),
    [
        pytest.param(_raise_validation_error, "ValidationError", id="pydantic"),
        pytest.param(_raise_database_error, "IntegrityError", id="database"),
    ],
)
async def test_report_holds_no_value_of_error_when_error_text_has_one(
    application: FastAPI,
    client: httpx.AsyncClient,
    raise_error: Callable[[], None],
    error_type: str,
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    @application.get(FAILING_PATH)
    async def show_failing_letter(letter_id: str) -> None:
        raise_error()

    # Act
    with run_error_reports() as transport:
        await client.get("/api/v1/failing-letters/42")

    # Assert
    [event] = transport.read_events()
    assert event["exception"]["values"][-1]["type"] == error_type
    assert SECRET_WORD.encode() not in transport.sent_bytes[0].lower()


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(ForbiddenError(), id="app-exception"),
        pytest.param(HTTPException(status_code=404), id="http-exception"),
        pytest.param(RequestValidationError([]), id="request-validation"),
        pytest.param(ClientDisconnect(), id="cancelled-by-client"),
    ],
)
async def test_no_report_is_sent_when_error_is_expected(
    application: FastAPI, client: httpx.AsyncClient, error: Exception
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    _add_failing_route(application, error)

    # Act
    with run_error_reports() as transport:
        response = await client.get("/api/v1/failing-letters/42")

    # Assert
    assert response.status_code >= 400
    assert transport.sent_bytes == []


async def test_one_report_is_sent_when_error_is_logged_and_raised(
    application: FastAPI, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    @application.get(FAILING_PATH)
    async def show_failing_letter(letter_id: str) -> None:
        try:
            raise LookupError
        except LookupError:
            own_logger.exception("A letter could not be shown")
            raise

    # Act
    with run_error_reports() as transport:
        await client.get("/api/v1/failing-letters/42")

    # Assert: the report of the log line has the error too.
    [event] = transport.read_events()
    assert event["logentry"] == {"message": "A letter could not be shown"}
    assert event["exception"]["values"][0]["type"] == "LookupError"
    assert event["transaction"] == f"GET {FAILING_PATH}"


async def test_report_has_only_account_id_when_user_is_logged_in(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("MEMORY D-302")

    # Arrange: the first route needs a login, the second one does not.
    @access_level_application.get(FAILING_PATH)
    async def show_failing_letter(letter_id: str, current_user: CurrentUser) -> None:
        raise LookupError

    @access_level_application.get("/api/v1/failing-page")
    async def show_failing_page() -> None:
        raise LookupError

    user_id: UUID = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = sign_access_token(build_claims(user_id), signing_key)

    # Act
    with run_error_reports() as transport:
        await server_error_client.get(
            "/api/v1/failing-letters/42", headers=build_bearer_header(access_token)
        )
        await server_error_client.get("/api/v1/failing-page")

    # Assert: the next request does not keep the account of the first one.
    first_event, second_event = transport.read_events()
    assert first_event.get("user") == {"id": str(user_id)}
    assert access_token.encode() not in transport.sent_bytes[0]
    assert "user" not in second_event


async def test_report_of_mcp_endpoint_holds_no_text_of_client(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    async def fail(*arguments: object) -> None:
        raise LookupError("marker-authority-id and marker-query")

    monkeypatch.setattr(McpHttpEndpoint, "__call__", fail)

    # Act
    with run_error_reports() as transport:
        await client.post(
            "/mcp?query=marker-query",
            headers={"Authorization": "Bearer marker-token"},
            json={"method": "tools/call", "params": {"query": "marker-query"}},
        )

    # Assert
    [event] = transport.read_events()
    assert event["transaction"] == "POST /mcp"
    assert SECRET_WORD.encode() not in transport.sent_bytes[0].lower()


async def test_report_has_no_path_when_middleware_fails(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange: this middleware runs before the router has found a route.
    async def fail(*arguments: object) -> None:
        raise LookupError

    monkeypatch.setattr(GeneralRateLimitMiddleware, "__call__", fail)

    # Act
    with run_error_reports() as transport:
        await client.get("/api/v1/marker-path")

    # Assert
    [event] = transport.read_events()
    assert event["tags"].keys() == {"part", "http_method", "request_id"}
    assert "transaction" not in event
    assert SECRET_WORD.encode() not in transport.sent_bytes[0]


async def test_app_answers_500_when_reports_are_off(
    application: FastAPI, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    _add_failing_route(application, LookupError())

    # Act
    response = await client.get("/api/v1/failing-letters/42")

    # Assert
    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"
