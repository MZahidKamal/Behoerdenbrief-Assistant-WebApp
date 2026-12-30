"""Unit tests for the choice of the errors in `app/core/error_reports.py`."""

import asyncio
import logging
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

import allure
import pytest
import urllib3
from sentry_sdk.transport import HttpTransport

from app.core.config import load_settings
from app.core.error_reports import (
    OWN_LOGGER_NAME,
    ErrorReportMiddleware,
    forget_current_task,
    remember_current_task,
    remember_current_user,
    report_unexpected_error,
    start_error_reports,
    stop_error_reports,
    warn_when_error_reports_are_off,
)
from app.core.security import ForbiddenError
from tests.support.error_reports import (
    REPORT_TIME,
    TEST_SENTRY_KEY,
    CollectingTransport,
    FailingTransport,
    build_settings_with_dsn,
    list_thread_names,
    run_error_reports,
)
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server")]

ERROR_REPORT_STORY = "SECURITY §15"

own_logger = logging.getLogger("app.error_report_test")


@dataclass(frozen=True)
class _FrozenError(Exception):
    """An error whose fields cannot be changed."""

    code: str


@pytest.fixture
def running_task() -> Iterator[None]:
    """Run the test as if a task of the worker was running.

    Yields:
        Nothing.
    """
    remember_current_task("app.invented_task", uuid4().hex)
    try:
        yield
    finally:
        forget_current_task()


def _raise_and_report(line_count: int = 1) -> None:
    for _ in range(line_count):
        try:
            raise LookupError
        except LookupError as error:
            report_unexpected_error(error)


def _read_error_types(transport: CollectingTransport) -> list[str | None]:
    return [
        event["exception"]["values"][-1]["type"] if "exception" in event else None
        for event in transport.read_events()
    ]


def test_log_line_is_reported_without_its_arguments() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act
    with run_error_reports() as transport:
        own_logger.error("A step failed %s", "marker", extra={"tool_name": "search"})
        own_logger.critical("The app is broken")

    # Assert
    error_event, critical_event = transport.read_events()
    assert error_event["logentry"] == {"message": "A step failed %s"}
    assert error_event["extra"] == {"tool_name": "search"}
    assert error_event["level"] == "error"
    assert "exception" not in error_event
    assert critical_event["level"] == "fatal"
    assert b"marker" not in transport.sent_bytes[0]


def test_log_line_has_no_message_when_message_is_an_object() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act
    with run_error_reports() as transport:
        own_logger.error(ValueError("marker"))

    # Assert
    [event] = transport.read_events()
    assert event["logentry"] == {"message": "unknown"}


def test_log_line_is_not_reported_when_level_or_logger_is_other() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act
    with run_error_reports() as transport:
        own_logger.warning("Only a warning")
        logging.getLogger("other_library").error("A line of a library")

    # Assert
    assert transport.sent_bytes == []


def test_error_has_one_report_when_log_line_does_not_name_it() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act: the line has no `exc_info`, but it is about the handled error.
    with run_error_reports() as transport:
        try:
            raise LookupError
        except LookupError as error:
            own_logger.error("A step failed")
            own_logger.exception("The whole work failed")
            report_unexpected_error(error)

    # Assert
    assert _read_error_types(transport) == ["LookupError"]


def test_error_has_one_report_when_new_error_hides_it() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act: `from None` hides the first error, which already has its report.
    with run_error_reports() as transport:
        try:
            try:
                raise LookupError
            except LookupError:
                own_logger.exception("A step failed")
                raise RuntimeError from None
        except RuntimeError as error:
            report_unexpected_error(error)

    # Assert
    assert _read_error_types(transport) == ["LookupError"]


@pytest.mark.usefixtures("running_task")
def test_error_has_one_report_when_log_line_is_directly_before_it() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act: like the check of the 2FA factors in the repository of the users.
    with run_error_reports() as transport:
        try:
            own_logger.error("The rights are wrong")
            raise RuntimeError
        except RuntimeError as error:
            report_unexpected_error(error)

    # Assert
    assert _read_error_types(transport) == [None]


def _raise_lookup_error() -> None:
    raise LookupError


@pytest.mark.usefixtures("running_task")
def test_each_error_of_task_has_one_report_when_saving_fails_too() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act: like the end of a background task. The first error was logged where it
    # was raised. The second one is new, and the first one is behind it.
    with run_error_reports() as transport:
        try:
            own_logger.error("The setting is missing")
            raise RuntimeError
        except RuntimeError as error:
            try:
                _raise_lookup_error()
            except LookupError:
                own_logger.exception("The failure could not be saved")
            own_logger.error("The task failed finally", exc_info=error)

    # Assert
    messages = [event["logentry"]["message"] for event in transport.read_events()]
    assert messages == ["The setting is missing", "The failure could not be saved"]


@pytest.mark.usefixtures("running_task")
def test_error_has_own_report_when_it_is_not_from_log_line() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act: another function raises the error, and later another task does.
    with run_error_reports() as transport:
        own_logger.error("The first problem")
        _raise_and_report()
        remember_current_task("app.next_task", uuid4().hex)
        _raise_and_report()

    # Assert
    assert _read_error_types(transport) == [None, "LookupError", "LookupError"]


def test_error_has_one_report_when_it_cannot_be_changed() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange: an error that was never raised has no place in the code.
    error = _FrozenError(code="marker")

    # Act
    with run_error_reports() as transport:
        report_unexpected_error(error)
        report_unexpected_error(error)

    # Assert
    assert _read_error_types(transport) == ["_FrozenError"]


def test_expected_error_is_not_reported() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act
    with run_error_reports() as transport:
        report_unexpected_error(ForbiddenError())
        report_unexpected_error(asyncio.CancelledError())
        report_unexpected_error(ExceptionGroup("both", [ForbiddenError()]))
        own_logger.error("Refused", exc_info=ForbiddenError())
        report_unexpected_error(ExceptionGroup("one", [ForbiddenError(), OSError()]))

    # Assert: only the group with an unexpected error.
    [event] = transport.read_events()
    assert event["exception"]["values"][-1]["type"] == "ExceptionGroup"


def test_log_line_is_reported_alone_when_handled_error_is_expected() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act: the line says itself what is wrong, and does not name the error.
    with run_error_reports() as transport:
        try:
            raise ForbiddenError
        except ForbiddenError:
            own_logger.error("The clean-up failed")

    # Assert
    assert _read_error_types(transport) == [None]


def test_reports_are_left_out_when_one_kind_reaches_its_limit(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    clock = ManualClock(REPORT_TIME)

    # Act: 8 errors, a minute later one more, then the end of the process.
    with (
        caplog.at_level(logging.WARNING, logger="app"),
        run_error_reports(clock=clock) as transport,
    ):
        _raise_and_report(8)
        clock.move_forward(timedelta(minutes=1))
        _raise_and_report()

    # Assert
    assert len(transport.sent_bytes) == 6
    [record] = caplog.records
    assert record.levelno == logging.WARNING
    assert vars(record)["left_out_count"] == 3


def test_same_log_line_is_left_out_when_it_reaches_its_limit() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act
    with run_error_reports() as transport:
        for _ in range(8):
            own_logger.error("The same line again")

    # Assert
    assert len(transport.sent_bytes) == 5


def test_left_out_count_is_logged_once_after_waiting_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange: a short waiting time, and an event that says when the line came.
    line_was_written = threading.Event()
    monkeypatch.setattr(
        "app.core.error_reports.LEFT_OUT_LOG_INTERVAL", timedelta(seconds=0.2)
    )
    threads_before = threading.active_count()

    left_out_counts: list[object] = []

    class _WaitingHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            left_out_counts.append(vars(record).get("left_out_count"))
            line_was_written.set()

    waiting_handler = _WaitingHandler(level=logging.WARNING)
    logging.getLogger(OWN_LOGGER_NAME).addHandler(waiting_handler)

    # Act
    try:
        with run_error_reports():
            _raise_and_report(8)
            threads_while_waiting = threading.active_count()
            assert line_was_written.wait(timeout=10)
    finally:
        logging.getLogger(OWN_LOGGER_NAME).removeHandler(waiting_handler)

    # Assert: three left-out reports made one thread and one line.
    assert threads_while_waiting == threads_before + 1
    assert left_out_counts == [3]


def test_app_goes_on_when_transport_fails(caplog: pytest.LogCaptureFixture) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act: one error from a request, and one from a log line.
    with (
        caplog.at_level(logging.WARNING, logger="app"),
        run_error_reports(transport=FailingTransport()),
    ):
        _raise_and_report()
        own_logger.error("A step failed")

    # Assert
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert [vars(record)["error_type"] for record in warnings] == [
        "ConnectionError",
        "ConnectionError",
    ]
    for record in caplog.records:
        assert "marker" not in str(vars(record))
        assert TEST_SENTRY_KEY not in str(vars(record))


def test_work_and_stop_are_fast_when_sentry_hangs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange: the real transport with its thread, and a server that never
    # answers.
    request_started, test_is_over = threading.Event(), threading.Event()

    def hang(*arguments: object, **options: object) -> urllib3.HTTPResponse:
        request_started.set()
        test_is_over.wait(timeout=30)
        return urllib3.HTTPResponse(status=200)

    monkeypatch.setattr(HttpTransport, "_request", hang)
    start_error_reports(
        build_settings_with_dsn(), part="api", clock=ManualClock(REPORT_TIME)
    )

    # Act
    try:
        started_at = time.monotonic()
        _raise_and_report(5)
        report_seconds = time.monotonic() - started_at
        assert request_started.wait(timeout=10)

        stopped_at = time.monotonic()
        stop_error_reports()
        stop_seconds = time.monotonic() - stopped_at
    finally:
        test_is_over.set()

    # Assert
    assert report_seconds < 1
    assert stop_seconds < 2


def test_stop_goes_on_when_sender_fails(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    def fail(*arguments: object) -> None:
        raise OSError("marker")

    monkeypatch.setattr("app.core.sentry.SentrySender.close", fail)

    # Act
    with caplog.at_level(logging.WARNING, logger="app"), run_error_reports():
        pass

    # Assert
    [record] = caplog.records
    assert vars(record)["error_type"] == "OSError"
    assert "marker" not in str(vars(record))


def test_nothing_is_started_when_dsn_is_missing() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    handlers_before = list(logging.getLogger(OWN_LOGGER_NAME).handlers)
    threads_before = list_thread_names()

    # Act
    start_error_reports(load_settings(), part="api", clock=ManualClock(REPORT_TIME))
    _raise_and_report()
    stop_error_reports()

    # Assert
    assert logging.getLogger(OWN_LOGGER_NAME).handlers == handlers_before
    assert list_thread_names() == threads_before


def test_second_start_replaces_first_one() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    handlers_before = list(logging.getLogger(OWN_LOGGER_NAME).handlers)

    # Act
    with run_error_reports() as first_transport, run_error_reports() as transport:
        own_logger.error("A step failed")

    # Assert
    assert first_transport.sent_bytes == []
    assert len(transport.sent_bytes) == 1
    assert logging.getLogger(OWN_LOGGER_NAME).handlers == handlers_before


@pytest.mark.parametrize(
    ("app_env", "has_dsn", "line_count"),
    [
        pytest.param("production", False, 1, id="production-without-dsn"),
        pytest.param("production", True, 0, id="production-with-dsn"),
        pytest.param("development", False, 0, id="development-without-dsn"),
    ],
)
def test_warning_is_logged_only_when_production_has_no_dsn(
    caplog: pytest.LogCaptureFixture, app_env: str, has_dsn: bool, line_count: int
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    settings = build_settings_with_dsn(app_env=app_env)
    if not has_dsn:
        settings = settings.model_copy(update={"sentry_dsn": None})

    # Act
    with caplog.at_level(logging.WARNING, logger="app"):
        warn_when_error_reports_are_off(settings)

    # Assert
    assert len(caplog.records) == line_count


async def test_middleware_passes_on_messages_that_are_no_request() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    seen_types = []

    async def inner_app(scope: object, receive: object, send: object) -> None:
        assert isinstance(scope, dict)
        seen_types.append(scope["type"])
        remember_current_user(uuid4())

    async def receive_nothing() -> dict[str, object]:
        return {}

    async def send_nothing(_message: object) -> None:
        return

    # Act: without a request, there is no place for the account id.
    middleware = ErrorReportMiddleware(inner_app)
    await middleware({"type": "lifespan"}, receive_nothing, send_nothing)

    # Assert
    assert seen_types == ["lifespan"]
