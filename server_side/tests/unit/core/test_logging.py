"""Unit tests for the log formats and setup in `app/core/logging.py`."""

import io
import json
import logging
import sys
from collections.abc import Iterator
from datetime import UTC, datetime

import allure
import asyncpg  # type: ignore[import-untyped]  # the package has no types
import httpx
import pytest
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import MultipartParser
from starlette.types import Message, Receive, Scope, Send

from app.core.config import Settings
from app.core.download_path import MASKED_DOWNLOAD_TOKEN
from app.core.logging import (
    APP_LOG_HANDLER_NAME,
    UVICORN_LOGGER_NAMES,
    AccessLogMaskingFilter,
    CeleryContextLogFilter,
    JsonLogFormatter,
    RequestIdLogFilter,
    RequestIdMiddleware,
    TaskIdLogFilter,
    TextLogFormatter,
    configure_logging,
    current_request_id,
    current_task_id,
)
from app.core.pdf_checks import count_pages_of_allowed_pdf
from tests.support.logging_state import keep_logging_state
from tests.support.pdf_samples import (
    build_object_stream,
    build_pdf_objects,
    write_pdf_with_object_streams,
)

# An invented download token. Tests check that it never reaches a log line.
EXAMPLE_DOWNLOAD_TOKEN = "invented-download-token-123"  # noqa: S105  (test value)

# Allure groups the results by feature. Logging belongs to no single feature.
pytestmark = [allure.feature("server")]


@pytest.fixture(autouse=True)
def restore_logging_state() -> Iterator[None]:
    """Put the global logging state back after each test.

    Yields:
        Nothing. The test runs between the setup and the clean-up.
    """
    with keep_logging_state():
        yield


def _make_log_record(
    message: str = "Letter is ready", **extra_fields: object
) -> logging.LogRecord:
    # A record like `logging.getLogger("app.test").info(message, extra=...)`.
    return logging.makeLogRecord(
        {
            "name": "app.test",
            "levelname": "INFO",
            "levelno": logging.INFO,
            "msg": message,
            **extra_fields,
        }
    )


def _make_log_record_with_exception() -> logging.LogRecord:
    # Raise and catch a real error, so the record has a real traceback.
    try:
        raise ValueError("Example error")
    except ValueError:
        return logging.makeLogRecord(
            {
                "name": "app.test",
                "levelname": "ERROR",
                "msg": "Failed",
                "exc_info": sys.exc_info(),
            }
        )


def _make_access_log_record(path: str) -> logging.LogRecord:
    # A record like the access line that Uvicorn writes for each request.
    return logging.makeLogRecord(
        {
            "name": "uvicorn.access",
            "levelname": "INFO",
            "levelno": logging.INFO,
            "msg": '%s - "%s %s HTTP/%s" %d',
            "args": ("127.0.0.1:50000", "GET", path, "1.1", 200),
        }
    )


async def _receive_nothing() -> Message:
    return {"type": "lifespan.startup"}


async def _send_nothing(message: Message) -> None:
    return None


def _get_app_handlers() -> list[logging.Handler]:
    return [
        handler
        for handler in logging.getLogger().handlers
        if handler.get_name() == APP_LOG_HANDLER_NAME
    ]


def test_json_log_formatter_returns_main_fields_when_record_is_given() -> None:
    # Arrange
    record = _make_log_record()

    # Act
    line = JsonLogFormatter().format(record)

    # Assert
    assert "\n" not in line
    log_entry = json.loads(line)
    assert log_entry["level"] == "INFO"
    assert log_entry["logger"] == "app.test"
    assert log_entry["message"] == "Letter is ready"
    assert "time" in log_entry


def test_json_log_formatter_writes_time_in_utc_when_record_is_given() -> None:
    # Arrange
    record = _make_log_record()

    # Act
    log_entry = json.loads(JsonLogFormatter().format(record))

    # Assert
    log_time = datetime.fromisoformat(log_entry["time"])
    assert log_time.utcoffset() == UTC.utcoffset(None)


def test_json_log_formatter_adds_extra_fields_when_record_has_extra_fields() -> None:
    # Arrange
    record = _make_log_record(message="Behördenbrief ready", letter_id=42)

    # Act
    line = JsonLogFormatter().format(record)

    # Assert: the extra field is there, and "ü" is not turned into "ü".
    assert json.loads(line)["letter_id"] == 42
    assert "Behördenbrief" in line


def test_json_log_formatter_keeps_main_fields_when_extra_field_has_same_name() -> None:
    # Arrange
    record = _make_log_record(level="not a real level")

    # Act
    log_entry = json.loads(JsonLogFormatter().format(record))

    # Assert
    assert log_entry["level"] == "INFO"


def test_json_log_formatter_skips_color_message_when_record_is_from_uvicorn() -> None:
    # Arrange
    record = _make_log_record(color_message="\x1b[32mStarted\x1b[0m")

    # Act
    log_entry = json.loads(JsonLogFormatter().format(record))

    # Assert
    assert "color_message" not in log_entry


def test_json_log_formatter_adds_exception_when_record_has_exception() -> None:
    # Arrange
    record = _make_log_record_with_exception()

    # Act
    log_entry = json.loads(JsonLogFormatter().format(record))

    # Assert
    assert "ValueError: Example error" in log_entry["exception"]


def test_text_log_formatter_writes_one_line_when_record_has_extra_fields() -> None:
    # Arrange
    record = _make_log_record(letter_id=42)

    # Act
    line = TextLogFormatter().format(record)

    # Assert
    assert line.endswith("INFO     app.test: Letter is ready  letter_id=42")
    assert " UTC " in line


def test_text_log_formatter_keeps_fields_on_line_when_message_ends_with_newline() -> (
    None
):
    # Arrange: like Uvicorn's "Exception in ASGI application\n".
    record = _make_log_record(
        message="Exception in ASGI application\n", request_id="example-request-id"
    )

    # Act
    line = TextLogFormatter().format(record)

    # Assert
    assert line.endswith(
        "app.test: Exception in ASGI application  request_id=example-request-id"
    )


def test_json_log_formatter_removes_end_newline_when_message_ends_with_newline() -> (
    None
):
    # Arrange
    record = _make_log_record(message="Exception in ASGI application\n")

    # Act
    log_entry = json.loads(JsonLogFormatter().format(record))

    # Assert
    assert log_entry["message"] == "Exception in ASGI application"


def test_text_log_formatter_adds_exception_when_record_has_exception() -> None:
    # Arrange
    record = _make_log_record_with_exception()

    # Act
    line = TextLogFormatter().format(record)

    # Assert
    assert "ValueError: Example error" in line


def _make_log_record_with_database_error(*, in_group: bool) -> logging.LogRecord:
    # The database repeats the value of the row, here one with an empty line.
    database_error = asyncpg.UniqueViolationError("duplicate key value")
    database_error.detail = "Key (street)=(Example\n\nStreet) already exists."
    error = ExceptionGroup("Two errors", [database_error]) if in_group else None
    try:
        raise error or database_error
    except Exception:
        return logging.makeLogRecord({"msg": "Failed", "exc_info": sys.exc_info()})


@pytest.mark.parametrize("in_group", [False, True])
def test_text_log_formatter_hides_database_detail_when_value_has_empty_line(
    in_group: bool,
) -> None:
    # Arrange
    record = _make_log_record_with_database_error(in_group=in_group)

    # Act
    line = TextLogFormatter().format(record)

    # Assert
    assert "Street" not in line
    assert "UniqueViolationError: duplicate key value" in line


def test_configure_logging_uses_json_formatter_when_app_env_is_production() -> None:
    # Arrange
    settings = Settings(app_env="production", log_level="INFO")

    # Act
    configure_logging(settings)

    # Assert
    assert isinstance(_get_app_handlers()[0].formatter, JsonLogFormatter)


def test_configure_logging_uses_text_formatter_when_app_env_is_development() -> None:
    # Arrange
    settings = Settings(app_env="development", log_level="INFO")

    # Act
    configure_logging(settings)

    # Assert
    assert isinstance(_get_app_handlers()[0].formatter, TextLogFormatter)


def test_configure_logging_sets_level_when_log_level_is_given() -> None:
    # Arrange
    settings = Settings(app_env="development", log_level="WARNING")

    # Act
    configure_logging(settings)

    # Assert: both the root logger and our handler use the level.
    assert logging.getLogger().level == logging.WARNING
    assert _get_app_handlers()[0].level == logging.WARNING


def test_configure_logging_keeps_one_app_handler_when_called_twice() -> None:
    # Arrange
    settings = Settings(app_env="development", log_level="INFO")

    # Act
    configure_logging(settings)
    configure_logging(settings)

    # Assert
    assert len(_get_app_handlers()) == 1


def test_configure_logging_keeps_other_handlers_when_called() -> None:
    # Arrange: a handler of another tool, like pytest's log capture.
    other_handler = logging.NullHandler()
    logging.getLogger().addHandler(other_handler)

    # Act
    configure_logging(Settings(app_env="development", log_level="INFO"))

    # Assert
    assert other_handler in logging.getLogger().handlers


def test_configure_logging_sends_uvicorn_lines_to_app_handler_when_called() -> None:
    # Arrange: Uvicorn starts with its own handler.
    logging.getLogger("uvicorn.access").addHandler(logging.NullHandler())
    logging.getLogger("uvicorn.access").propagate = False

    # Act
    configure_logging(Settings(app_env="development", log_level="INFO"))

    # Assert
    for name in UVICORN_LOGGER_NAMES:
        assert logging.getLogger(name).handlers == []
        assert logging.getLogger(name).propagate is True


def test_configure_logging_writes_json_line_to_stdout_when_app_env_is_production(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange
    configure_logging(Settings(app_env="production", log_level="INFO"))

    # Act
    logging.getLogger("app.test").info("Letter is ready", extra={"letter_id": 42})

    # Assert
    log_entry = json.loads(capsys.readouterr().out.strip())
    assert log_entry["message"] == "Letter is ready"
    assert log_entry["letter_id"] == 42


def test_configure_logging_hides_download_token_when_uvicorn_writes_access_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange
    configure_logging(Settings(app_env="production", log_level="INFO"))

    # Act: the same call that Uvicorn makes for each request.
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d',
        "127.0.0.1:50000",
        "GET",
        f"/api/v1/downloads/{EXAMPLE_DOWNLOAD_TOKEN}",
        "1.1",
        200,
    )

    # Assert
    output = capsys.readouterr().out
    assert EXAMPLE_DOWNLOAD_TOKEN not in output
    assert f"/api/v1/downloads/{MASKED_DOWNLOAD_TOKEN}" in output


@pytest.mark.parametrize("log_level", ["DEBUG", "INFO"])
def test_configure_logging_hides_address_when_httpx_sends_a_request(
    capsys: pytest.CaptureFixture[str], log_level: str
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange
    configure_logging(Settings(app_env="production", log_level=log_level))
    transport = httpx.MockTransport(lambda request: httpx.Response(200))

    # Act: a storage path holds the id of a user.
    with httpx.Client(transport=transport) as http_client:
        http_client.get("https://supabase.example.test/invented-user-id/file")
    logging.getLogger("app.test").info("The request is done")

    # Assert
    output = capsys.readouterr().out
    assert "The request is done" in output
    assert "invented-user-id" not in output


@pytest.mark.parametrize("logger_name", ["httpcore.connection", "httpcore.http11"])
def test_configure_logging_hides_ip_address_when_httpcore_writes_debug_lines(
    capsys: pytest.CaptureFixture[str], logger_name: str
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange
    configure_logging(Settings(app_env="production", log_level="DEBUG"))

    # Act: the layer under httpx writes the address of each connection.
    logging.getLogger(logger_name).debug("connect_tcp.started host='203.0.113.7'")
    logging.getLogger("app.test").debug("The request is done")

    # Assert
    output = capsys.readouterr().out
    assert "The request is done" in output
    assert "203.0.113.7" not in output


def test_configure_logging_hides_values_when_pypdf_warns_about_a_file(
    capsys: pytest.CaptureFixture[str],
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange: pypdf repeats this wrong entry of a stream in its warning.
    configure_logging(Settings(app_env="production", log_level="DEBUG"))
    object_stream = build_object_stream(
        {100: b"(a)"}, entries=b"/DecodeParms(Invented text of a letter)"
    )
    file_content = write_pdf_with_object_streams(
        {**build_pdf_objects(), 101: object_stream}, {100: 101}
    )

    # Act
    page_count = count_pages_of_allowed_pdf(file_content)
    logging.getLogger("app.test").info("The check is done")

    # Assert
    output = capsys.readouterr().out
    assert page_count == 1
    assert "The check is done" in output
    assert "Invented text" not in output


def test_configure_logging_hides_errors_of_the_mcp_library(
    capsys: pytest.CaptureFixture[str],
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange: the library repeats broken messages and logs whole tracebacks.
    configure_logging(Settings(app_env="production", log_level="DEBUG"))

    # Act
    logging.getLogger("mcp.server.lowlevel.server").error("Invented input")
    logging.getLogger("app.test").info("The call is done")

    # Assert
    output = capsys.readouterr().out
    assert "The call is done" in output
    assert "Invented input" not in output


def test_configure_logging_keeps_stripe_lines_out_of_the_log(
    capsys: pytest.CaptureFixture[str],
) -> None:
    allure.dynamic.story("SECURITY §14")

    # Arrange: the package writes error texts at INFO and answers at DEBUG.
    configure_logging(Settings(app_env="production", log_level="DEBUG"))

    # Act
    logging.getLogger("stripe").info("Invented answer")
    logging.getLogger("app.test").info("The call is done")

    # Assert
    output = capsys.readouterr().out
    assert "The call is done" in output
    assert "Invented answer" not in output


def test_configure_logging_writes_only_to_the_given_stream(
    capsys: pytest.CaptureFixture[str],
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.12")

    # Arrange
    log_stream = io.StringIO()
    configure_logging(
        Settings(app_env="development", log_level="INFO"), log_stream=log_stream
    )

    # Act
    logging.getLogger("app.test").info("Invented line")

    # Assert
    assert "Invented line" in log_stream.getvalue()
    assert capsys.readouterr().out == ""


def test_configure_logging_hides_bytes_when_the_form_parser_warns(
    capsys: pytest.CaptureFixture[str],
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange: the parser repeats the first wrong byte of a broken form.
    configure_logging(Settings(app_env="production", log_level="DEBUG"))
    parser = MultipartParser(b"grenze")

    # Act
    with pytest.raises(MultipartParseError):
        parser.write(b"--grenzeQ")
    logging.getLogger("app.test").info("The form is read")

    # Assert: the line of our own code is there, the one of the parser is not.
    output = capsys.readouterr().out
    assert "The form is read" in output
    assert "python_multipart" not in output


def test_request_id_log_filter_adds_request_id_when_request_is_running() -> None:
    # Arrange
    record = _make_log_record()
    reset_token = current_request_id.set("example-request-id")

    # Act
    try:
        is_written = RequestIdLogFilter().filter(record)
    finally:
        current_request_id.reset(reset_token)

    # Assert
    assert is_written is True
    assert record.__dict__["request_id"] == "example-request-id"


def test_request_id_log_filter_adds_no_request_id_when_no_request_is_running() -> None:
    # Arrange: no request id is set.
    record = _make_log_record()

    # Act
    is_written = RequestIdLogFilter().filter(record)

    # Assert
    assert is_written is True
    assert "request_id" not in record.__dict__


def test_task_id_log_filter_adds_task_id_when_task_is_running() -> None:
    # Arrange
    record = _make_log_record()
    reset_token = current_task_id.set("example-task-id")

    # Act
    try:
        is_written = TaskIdLogFilter().filter(record)
    finally:
        current_task_id.reset(reset_token)

    # Assert
    assert is_written is True
    assert record.__dict__.get("task_id") == "example-task-id"


def test_task_id_log_filter_adds_no_task_id_when_no_task_is_running() -> None:
    # Arrange: no task id is set.
    record = _make_log_record()

    # Act
    is_written = TaskIdLogFilter().filter(record)

    # Assert
    assert is_written is True
    assert "task_id" not in record.__dict__


def test_celery_context_log_filter_removes_data_when_logger_is_celery() -> None:
    # Arrange: Celery adds the arguments and the return value as `data`.
    record = _make_log_record(name="celery.app.trace", data={"args": "('x',)"})

    # Act
    is_written = CeleryContextLogFilter().filter(record)

    # Assert
    assert is_written is True
    assert "data" not in record.__dict__


def test_celery_context_log_filter_keeps_data_when_logger_is_our_own() -> None:
    # Arrange
    record = _make_log_record(data="example")

    # Act
    is_written = CeleryContextLogFilter().filter(record)

    # Assert
    assert is_written is True
    assert record.__dict__.get("data") == "example"


@pytest.mark.parametrize(
    ("path", "expected_path"),
    [
        (
            f"/api/v1/downloads/{EXAMPLE_DOWNLOAD_TOKEN}",
            f"/api/v1/downloads/{MASKED_DOWNLOAD_TOKEN}",
        ),
        (
            f"/api/v1/downloads/{EXAMPLE_DOWNLOAD_TOKEN}?inline=1",
            f"/api/v1/downloads/{MASKED_DOWNLOAD_TOKEN}?inline=1",
        ),
    ],
)
def test_access_log_masking_filter_hides_token_when_path_is_download(
    path: str, expected_path: str
) -> None:
    # Arrange
    record = _make_access_log_record(path)

    # Act
    is_written = AccessLogMaskingFilter().filter(record)

    # Assert
    assert is_written is True
    assert EXAMPLE_DOWNLOAD_TOKEN not in record.getMessage()
    assert expected_path in record.getMessage()


@pytest.mark.parametrize(
    ("query", "expected_query"),
    [
        ("?upload_key=example-key", "?upload_key=***"),
        ("?page=1&upload_key=example-key&page_size=1", "?page=1&upload_key=***&"),
        ("?upload_key=example-key&upload_key=example-key", "=***&upload_key=***"),
    ],
)
def test_access_log_masking_filter_hides_the_upload_key(
    query: str, expected_query: str
) -> None:
    # Arrange
    record = _make_access_log_record(f"/api/v1/letters{query}")

    # Act
    AccessLogMaskingFilter().filter(record)

    # Assert
    assert "example-key" not in record.getMessage()
    assert expected_query in record.getMessage()


@pytest.mark.parametrize(
    ("path", "expected_path"),
    [
        ("/mcp?token=example-key&page=1", "/mcp?***"),
        ("/mcp?example-key", "/mcp?***"),
        ("/mcp/?token=example-key", "/mcp/?***"),
        ("/mcp", "/mcp"),
        ("/api/v1/admin/mcp-access-tokens?page=2", "/mcp-access-tokens?page=2"),
    ],
)
def test_access_log_masking_filter_hides_every_query_of_the_mcp_server(
    path: str, expected_path: str
) -> None:
    allure.dynamic.story("SECURITY §15")
    record = _make_access_log_record(path)

    AccessLogMaskingFilter().filter(record)

    assert "example-key" not in record.getMessage()
    assert expected_path in record.getMessage()


@pytest.mark.parametrize(
    ("query", "expected_query"),
    [
        ("search=anna@example.test", "search=***"),
        ("search=anna%40example.test", "search=***"),
        ("page=2&search=anna&page_size=5", "page=2&search=***&page_size=5"),
        ("search=anna&search=anna%40example.test", "search=***&search=***"),
        # A second `=` belongs to the value.
        ("search=a=anna&page=1", "search=***&page=1"),
        # The route decodes the name too, so this is the same parameter.
        ("sear%63h=anna", "sear%63h=***"),
        ("upload%5Fkey=anna", "upload%5Fkey=***"),
        # The route ignores this name, but a person can still type an email.
        ("Search=anna", "Search=***"),
        ("search=", "search=***"),
        ("search", "search"),
        ("research=1&searches=2", "research=1&searches=2"),
    ],
)
def test_access_log_masking_filter_hides_only_the_values_of_a_search(
    query: str, expected_query: str
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange
    record = _make_access_log_record(f"/api/v1/admin/users?{query}")

    # Act
    AccessLogMaskingFilter().filter(record)

    # Assert
    assert "anna" not in record.getMessage()
    assert f'"GET /api/v1/admin/users?{expected_query} HTTP/1.1"' in (
        record.getMessage()
    )


def test_access_log_masking_filter_keeps_path_without_a_secret() -> None:
    # Arrange
    record = _make_access_log_record("/health")

    # Act
    AccessLogMaskingFilter().filter(record)

    # Assert
    assert record.getMessage() == '127.0.0.1:50000 - "GET /health HTTP/1.1" 200'


def test_access_log_masking_filter_keeps_record_of_another_logger() -> None:
    # Arrange: an app line, not an access line, with values in `args`.
    record = _make_log_record(message="Path %s")
    record.args = ("/api/v1/downloads/x",)

    # Act
    AccessLogMaskingFilter().filter(record)

    # Assert
    assert record.args == ("/api/v1/downloads/x",)


async def test_request_id_middleware_sets_no_request_id_when_scope_is_lifespan() -> (
    None
):
    # Arrange: an inner app that remembers the request id it sees.
    seen_request_ids: list[str | None] = []

    async def inner_app(scope: Scope, receive: Receive, send: Send) -> None:
        seen_request_ids.append(current_request_id.get())

    middleware = RequestIdMiddleware(inner_app)

    # Act
    await middleware({"type": "lifespan"}, _receive_nothing, _send_nothing)

    # Assert
    assert seen_request_ids == [None]


async def test_request_id_middleware_keeps_request_id_when_request_fails() -> None:
    # Arrange: an inner app that remembers its id and then fails.
    seen_request_ids: list[str | None] = []

    async def failing_app(scope: Scope, receive: Receive, send: Send) -> None:
        seen_request_ids.append(current_request_id.get())
        raise RuntimeError("Example error")

    middleware = RequestIdMiddleware(failing_app)

    # Act
    with pytest.raises(RuntimeError):
        await middleware({"type": "http"}, _receive_nothing, _send_nothing)

    # Assert: the error layer and Uvicorn's traceback line still see the id.
    assert current_request_id.get() is not None
    assert current_request_id.get() == seen_request_ids[0]


async def test_request_id_middleware_removes_request_id_when_request_ends() -> None:
    # Arrange: an inner app that ends normally.
    async def working_app(scope: Scope, receive: Receive, send: Send) -> None:
        return None

    middleware = RequestIdMiddleware(working_app)

    # Act
    await middleware({"type": "http"}, _receive_nothing, _send_nothing)

    # Assert
    assert current_request_id.get() is None
