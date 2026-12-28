"""Unit tests: the connection to the AI models on Google Cloud (T-149).

No test uses the network. All values are invented.
"""

import ast
import asyncio
import json
import logging
from pathlib import Path

import allure
import httpx
import pytest
from google.auth import exceptions as google_auth_exceptions
from google.genai import types
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

import app
from app.core.config import InvalidSettingsError, Settings, load_settings
from app.core.logging import configure_logging
from app.integrations import google_cloud
from app.integrations.google_cloud import (
    GoogleCloudAccess,
    GoogleCloudClient,
    build_base_url,
    close_google_cloud_clients,
    describe_failure,
    get_google_cloud_client,
    is_free_failure,
    is_temporary_failure,
    read_google_cloud_access,
)
from app.worker.task_base import run_async, start_worker_runtime, stop_worker_runtime
from tests.support.fake_google_cloud import (
    ACCESS_TOKEN,
    LETTER_TEXT,
    PROJECT_ID,
    SECRET_MARKER,
    FakeTransport,
    build_access,
    build_credentials_text,
    build_error_response,
    create_fake_client,
    read_everything_of,
)
from tests.support.logging_state import keep_logging_state

pytestmark = [allure.feature("server")]

LOCATION_STORY = "SECURITY §9.2"
SETTINGS_STORY = "ARCHITECTURE §11"
PRIVACY_STORY = "RULES §8"
CONNECTION_STORY = "ARCHITECTURE §8"

ANSWER = {
    "candidates": [{"content": {"parts": [{"text": "Ja."}]}, "finishReason": "STOP"}]
}


def _build_settings(**changed_values: object) -> Settings:
    values: dict[str, object] = {
        "google_cloud_project": SecretStr(PROJECT_ID),
        "google_cloud_location": "eu",
        "google_cloud_credentials_json": SecretStr(build_credentials_text()),
    }
    return load_settings(environment_file=None).model_copy(
        update=values | changed_values
    )


# The settings.


def test_read_google_cloud_access_takes_the_values_of_the_settings() -> None:
    allure.dynamic.story(SETTINGS_STORY)

    access = read_google_cloud_access(_build_settings(), "europe-west4")

    assert access == build_access("europe-west4")
    assert SECRET_MARKER not in repr(access)


@pytest.mark.parametrize(
    ("missing_fields", "expected_names"),
    [
        (["google_cloud_project"], "GOOGLE_CLOUD_PROJECT"),
        (["google_cloud_location"], "GOOGLE_CLOUD_LOCATION"),
        (["google_cloud_credentials_json"], "GOOGLE_CLOUD_CREDENTIALS_JSON"),
        (
            [
                "google_cloud_project",
                "google_cloud_location",
                "google_cloud_credentials_json",
            ],
            "GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION, "
            "GOOGLE_CLOUD_CREDENTIALS_JSON",
        ),
    ],
)
def test_read_google_cloud_access_names_only_the_missing_settings(
    missing_fields: list[str], expected_names: str
) -> None:
    allure.dynamic.story(SETTINGS_STORY)
    settings = _build_settings(**dict.fromkeys(missing_fields))

    with pytest.raises(InvalidSettingsError) as raised:
        read_google_cloud_access(settings, settings.google_cloud_location)

    assert str(raised.value) == f"Missing settings: {expected_names}."


def test_read_google_cloud_access_refuses_a_broken_key_without_showing_it() -> None:
    allure.dynamic.story(PRIVACY_STORY)
    credentials = json.loads(build_credentials_text()) | {"private_key": SECRET_MARKER}
    settings = _build_settings(
        google_cloud_credentials_json=SecretStr(json.dumps(credentials))
    )

    with pytest.raises(InvalidSettingsError, match="private key") as raised:
        read_google_cloud_access(settings, "eu")

    assert SECRET_MARKER not in read_everything_of(raised.value)


# The address.


@pytest.mark.parametrize(
    ("location", "expected_host"),
    [
        ("eu", "aiplatform.eu.rep.googleapis.com"),
        ("europe-west4", "europe-west4-aiplatform.googleapis.com"),
    ],
)
async def test_client_sends_a_request_only_to_the_address_of_its_location(
    location: str, expected_host: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(LOCATION_STORY)

    # Arrange: the package of Google also reads these variables by itself.
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")
    monkeypatch.setenv("GOOGLE_VERTEX_BASE_URL", "https://us.example.test/")
    monkeypatch.setenv("GOOGLE_API_KEY", "invented")
    transport = FakeTransport([httpx.Response(200, json=ANSWER)])
    client = create_fake_client(transport, location)

    # Act
    await client.sdk_client.aio.models.generate_content(model="m", contents="Hallo")

    # Assert
    (request,) = transport.requests
    assert request.url.host == expected_host
    assert request.url.host in build_base_url(location)
    assert request.url.path.startswith(
        f"/v1/projects/{PROJECT_ID}/locations/{location}/"
    )
    assert request.headers["authorization"] == f"Bearer {ACCESS_TOKEN}"
    assert "x-goog-api-key" not in request.headers


async def test_client_does_not_follow_a_redirect() -> None:
    allure.dynamic.story(LOCATION_STORY)

    # With 307 the whole letter would go to the new address.
    redirect = httpx.Response(307, headers={"location": "https://us.example.test/"})
    transport = FakeTransport([redirect])
    client = create_fake_client(transport)

    with pytest.raises(Exception) as raised:  # noqa: PT011
        await client.sdk_client.aio.models.generate_content(model="m", contents="Hallo")

    assert len(transport.requests) == 1
    assert not is_temporary_failure(raised.value)
    assert not is_free_failure(raised.value)


# The errors.


@pytest.mark.parametrize(
    ("status_code", "is_temporary", "is_free"),
    [
        (400, False, True),
        (401, False, True),
        (403, False, True),
        (404, False, True),
        # Too slow, or ended by us: Google can charge for a long answer.
        (408, True, False),
        (429, True, True),
        (499, False, False),
        (500, True, True),
        (502, True, True),
        (503, True, True),
        (504, True, False),
    ],
)
async def test_client_makes_one_try_and_the_status_has_a_fixed_meaning(
    status_code: int, is_temporary: bool, is_free: bool
) -> None:
    allure.dynamic.story(CONNECTION_STORY)

    # Arrange: a second try would get a good answer.
    good_answer = httpx.Response(200, json=ANSWER)
    transport = FakeTransport([build_error_response(status_code), good_answer])
    client = create_fake_client(transport)

    # Act
    with pytest.raises(Exception) as raised:  # noqa: PT011
        await client.sdk_client.aio.models.generate_content(model="m", contents="Hallo")

    # Assert
    assert len(transport.requests) == 1
    assert is_temporary_failure(raised.value) == is_temporary
    assert is_free_failure(raised.value) == is_free
    assert describe_failure(raised.value) == f"HTTP status {status_code}"


@pytest.mark.parametrize(
    ("error", "is_temporary"),
    [
        (TimeoutError(), True),
        (httpx.ConnectError(SECRET_MARKER), True),
        (httpx.ReadTimeout(SECRET_MARKER), True),
        (httpx.RemoteProtocolError(SECRET_MARKER), True),
        (json.JSONDecodeError("wrong", SECRET_MARKER, 0), True),
        (google_auth_exceptions.TransportError(SECRET_MARKER), True),  # type: ignore[no-untyped-call]
        (google_auth_exceptions.RefreshError(SECRET_MARKER, retryable=True), True),  # type: ignore[no-untyped-call]
        # A wrong key is still wrong a moment later.
        (google_auth_exceptions.RefreshError(SECRET_MARKER), False),  # type: ignore[no-untyped-call]
        (ValueError(SECRET_MARKER), False),
    ],
    ids=lambda value: type(value).__name__ if isinstance(value, Exception) else None,
)
def test_other_errors_have_a_fixed_meaning_and_show_only_their_class(
    error: Exception, is_temporary: bool
) -> None:
    allure.dynamic.story(CONNECTION_STORY)

    assert is_temporary_failure(error) == is_temporary
    # Without an answer of Google, nobody knows whether the model has worked.
    assert is_free_failure(error) is False
    assert describe_failure(error) == type(error).__name__


@pytest.mark.parametrize("level_name", ["DEBUG", "INFO", "WARNING", "ERROR"])
async def test_no_log_line_shows_the_project_or_a_text_of_the_request(
    level_name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(PRIVACY_STORY)

    with keep_logging_state():
        # Arrange: our real log setup.
        settings = _build_settings(log_level=level_name, app_env="development")
        configure_logging(settings)
        answers = [
            httpx.Response(200, json=ANSWER | {"inventedField": LETTER_TEXT}),
            build_error_response(500),
        ]
        client = create_fake_client(FakeTransport(answers))
        models = client.sdk_client.aio.models

        # Act: one good and one failed call. Then each logger writes a line
        # that would show a secret, at the highest level that they use.
        await models.generate_content(
            model="m",
            contents=LETTER_TEXT,
            config=types.GenerateContentConfig(system_instruction=LETTER_TEXT),
        )
        with pytest.raises(Exception):  # noqa: B017, PT011
            await models.generate_content(model="m", contents=LETTER_TEXT)
        for logger_name in (
            "google.auth.transport.requests",
            "google.oauth2._client",
            "google_genai._api_client",
            "google_genai.models",
            "httpx2",
            "httpcore2.http11",
            "urllib3.connectionpool",
        ):
            logging.getLogger(logger_name).error("POST %s", PROJECT_ID)
        # `httpx` writes the address of every request at INFO.
        logging.getLogger("httpx").info("POST %s", PROJECT_ID)
        logging.getLogger("tests.own_line").error("our own line")

    # Assert: the output is not empty, but nothing secret is in it.
    output = capsys.readouterr().out
    assert "our own line" in output
    assert SECRET_MARKER not in output


# One client for each event loop.


@pytest.fixture
def created_transports(monkeypatch: pytest.MonkeyPatch) -> list[FakeTransport]:
    """Give every new client of the app a fake transport and record it."""
    transports: list[FakeTransport] = []

    def create_client(access: GoogleCloudAccess) -> GoogleCloudClient:
        answers = [httpx.Response(200, json=ANSWER) for _ in range(9)]
        transports.append(FakeTransport(answers))
        return create_fake_client(transports[-1], access.location)

    monkeypatch.setattr(google_cloud, "create_google_cloud_client", create_client)
    return transports


async def _ask_once(location: str = "eu") -> str | None:
    client = get_google_cloud_client(build_access(location))
    response = await client.aio.models.generate_content(model="m", contents="Hallo")
    return response.text


async def test_one_loop_uses_one_client_for_each_access(
    created_transports: list[FakeTransport],
) -> None:
    allure.dynamic.story(CONNECTION_STORY)

    # The text models and the embedding model run in two places.
    for location in ("eu", "eu", "europe-west4", "eu"):
        assert await _ask_once(location) == "Ja."
    await close_google_cloud_clients()

    assert [len(transport.requests) for transport in created_transports] == [3, 1]
    assert all(transport.is_closed for transport in created_transports)


async def test_closing_without_a_client_or_twice_changes_nothing(
    created_transports: list[FakeTransport],
) -> None:
    allure.dynamic.story(CONNECTION_STORY)

    await close_google_cloud_clients()
    await _ask_once()
    await close_google_cloud_clients()
    await close_google_cloud_clients()

    # After the closing, the next call gets a new client.
    assert await _ask_once() == "Ja."
    assert len(created_transports) == 2
    await close_google_cloud_clients()


def test_two_loops_after_each_other_both_work(
    created_transports: list[FakeTransport],
) -> None:
    allure.dynamic.story(CONNECTION_STORY)

    async def work() -> str | None:
        try:
            return await _ask_once()
        finally:
            await close_google_cloud_clients()

    assert [asyncio.run(work()), asyncio.run(work())] == ["Ja.", "Ja."]

    # The second loop never gets the closed client of the first one.
    assert len(created_transports) == 2
    assert all(transport.is_closed for transport in created_transports)


def test_two_worker_tasks_use_one_client_that_the_worker_closes(
    created_transports: list[FakeTransport],
) -> None:
    allure.dynamic.story("ARCHITECTURE §1")

    async def work(_session: AsyncSession) -> str | None:
        return await _ask_once()

    # Arrange: the real runtime of a worker process. Nothing asks the
    # database, so the address is never used.
    start_worker_runtime(SecretStr("postgresql+asyncpg://user@127.0.0.1:9/none"))
    try:
        # Act
        answers = [run_async(work, timeout_seconds=10) for _ in range(2)]
        was_closed_too_early = created_transports[0].is_closed
    finally:
        stop_worker_runtime()

    # Assert
    assert answers == ["Ja.", "Ja."]
    assert [len(transport.requests) for transport in created_transports] == [2]
    assert not was_closed_too_early
    assert created_transports[0].is_closed


# The package of Google stays behind our interfaces.


def _imports_google(file: Path) -> bool:
    imported_names: list[str] = []
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            imported_names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            imported_names.append(node.module or "")
    return any(name.split(".")[0] == "google" for name in imported_names)


def test_only_three_modules_import_the_package_of_google() -> None:
    allure.dynamic.story("RULES §7")
    app_folder = Path(app.__file__).parent

    importing_files = {
        file.relative_to(app_folder).as_posix()
        for file in app_folder.rglob("*.py")
        if _imports_google(file)
    }

    assert importing_files == {
        "integrations/google_cloud.py",
        "integrations/llm/providers/vertex_gemini.py",
        "integrations/embeddings/vertex_gemini.py",
    }
