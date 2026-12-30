"""Unit tests for the options and the client in `app/core/sentry.py`.

Most of them use the real HTTP transport of the Sentry package and replace only
its last step, so they check what would really leave the process.
"""

import gzip
import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

import allure
import pytest
import sentry_sdk
import urllib3
from sentry_sdk import tracing_utils
from sentry_sdk.consts import DEFAULT_OPTIONS
from sentry_sdk.transport import HttpTransport, Transport

from app.core.error_report_event import ErrorReport, ReportPlace
from app.core.sentry import SENTRY_INTEGRATIONS, SentrySender
from tests.support.error_reports import (
    REPORT_TIME,
    TEST_SENTRY_DSN,
    CollectingTransport,
    list_thread_names,
)

pytestmark = [allure.feature("server")]

ERROR_REPORT_STORY = "SECURITY §15"

SERVER_SIDE_DIRECTORY = Path(__file__).resolve().parents[3]

# All options of the installed version. When an update adds one, this list and
# `SENTRY_OPTIONS` are checked again, before it can send something new.
KNOWN_OPTIONS = {
    "_experiments",
    "add_full_stack",
    "attach_stacktrace",
    "auto_enabling_integrations",
    "auto_session_tracking",
    "before_breadcrumb",
    "before_send",
    "before_send_check_in",
    "before_send_log",
    "before_send_metric",
    "before_send_span",
    "ca_certs",
    "cert_file",
    "custom_repr",
    "data_collection",
    "db_query_source_threshold_ms",
    "debug",
    "default_integrations",
    "disabled_integrations",
    "dist",
    "dsn",
    "enable_backpressure_handling",
    "enable_db_query_source",
    "enable_http_request_source",
    "environment",
    "error_sampler",
    "functions_to_trace",
    "http_proxy",
    "http_request_source_threshold_ms",
    "https_proxy",
    "ignore_errors",
    "ignore_spans",
    "in_app_exclude",
    "in_app_include",
    "integrations",
    "keep_alive",
    "key_file",
    "max_breadcrumbs",
    "max_request_body_size",
    "max_stack_frames",
    "max_value_length",
    "org_id",
    "profile_lifecycle",
    "profile_session_sample_rate",
    "profiler_mode",
    "project_root",
    "proxy_headers",
    "release",
    "sample_rate",
    "send_client_reports",
    "server_name",
    "shutdown_timeout",
    "socket_options",
    "spotlight",
    "strict_trace_continuation",
    "trace_lifecycle",
    "trace_propagation_targets",
    "traces_sample_rate",
    "traces_sampler",
    "transport",
    "transport_queue_size",
}


def _build_sender(transport: Transport | None = None) -> SentrySender:
    return SentrySender(
        TEST_SENTRY_DSN, environment="test", release="", transport=transport
    )


def _build_report() -> ErrorReport:
    return ErrorReport(
        happened_at=REPORT_TIME, level="error", place=ReportPlace(part="api")
    )


@pytest.fixture
def requests_to_sentry(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Keep every request of the HTTP transport instead of sending it.

    Args:
        monkeypatch: Replaces the last step of the transport.

    Returns:
        The requests, with their address, headers and unpacked body.
    """
    requests: list[dict[str, Any]] = []

    def keep_request(
        transport: HttpTransport,
        method: str,
        endpoint_type: object,
        body: bytes,
        headers: dict[str, str],
    ) -> urllib3.HTTPResponse:
        requests.append({"headers": dict(headers), "body": gzip.decompress(body)})
        return urllib3.HTTPResponse(status=200)

    monkeypatch.setattr(HttpTransport, "_request", keep_request)
    return requests


def test_client_has_no_integration() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act
    client = _build_sender().client

    # Assert
    assert SENTRY_INTEGRATIONS == ()
    assert client.integrations == {}


def test_package_has_only_known_options() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    assert set(DEFAULT_OPTIONS) == KNOWN_OPTIONS


def test_client_collects_no_data_by_itself() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act: the result after the package has read our table. It ignores a wrong
    # name without a message, and then this result has another value.
    data_collection = _build_sender().client.options["data_collection"]

    # Assert
    assert data_collection == {
        "user_info": False,
        "cookies": {"mode": "off"},
        "http_headers": {"request": {"mode": "off"}},
        "http_bodies": [],
        "url_query_params": {"mode": "off"},
        "graphql": {"document": False, "variables": False},
        "gen_ai": {"inputs": False, "outputs": False},
        "mcp": {"inputs": False, "outputs": False},
        "database_query_data": False,
        "queues": False,
        "stack_frame_variables": False,
        "frame_context_lines": 0,
    }


def test_client_ignores_environment_when_it_is_built(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange: each of these variables would change the client.
    for name, value in {
        "SENTRY_DSN": "https://marker@marker.example.test/1",
        "SENTRY_ENVIRONMENT": "marker",
        "SENTRY_RELEASE": "marker",
        "SENTRY_DEBUG": "1",
        "SENTRY_SPOTLIGHT": "1",
        "SENTRY_KEEP_ALIVE": "1",
        "SENTRY_TRACES_SAMPLE_RATE": "1",
        "HTTPS_PROXY": "http://marker.example.test:1",
        "HTTP_PROXY": "http://marker.example.test:1",
    }.items():
        monkeypatch.setenv(name, value)

    # Act
    client = _build_sender().client

    # Assert
    assert "marker" not in str(client.options)
    assert client.options["debug"] is False
    assert client.options["keep_alive"] is False
    assert client.options["server_name"] == ""
    assert client.spotlight is None
    assert tracing_utils.has_tracing_enabled(client.options) is False
    assert isinstance(client.transport, HttpTransport)
    assert type(client.transport._pool) is urllib3.PoolManager


def test_client_starts_no_thread_before_first_report() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    threads_before = list_thread_names()

    # Act
    client = _build_sender().client

    # Assert: `monitor` would be the thread of the backpressure handling.
    assert client.monitor is None
    assert list_thread_names() == threads_before


def test_one_request_with_one_item_leaves_for_one_report(
    requests_to_sentry: list[dict[str, Any]],
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    sender = _build_sender()

    # Act: the second event has no report of ours, so it is dropped. A report
    # about the lost event would be a second request.
    sender.send(_build_report())
    sender.client.capture_event({"message": "marker"})
    sender.close(timeout_seconds=1.5)

    # Assert: a second item in the envelope would make more than three lines.
    assert len(requests_to_sentry) == 1
    request = requests_to_sentry[0]
    lines = request["body"].strip().split(b"\n")
    assert len(lines) == 3
    envelope_header, item_header, event = [json.loads(line) for line in lines]
    assert envelope_header.keys() == {"event_id", "sent_at"}
    assert item_header["type"] == "event"
    assert event["platform"] == "python"
    assert b"marker" not in request["body"]
    assert request["headers"].keys() == {
        "User-Agent",
        "X-Sentry-Auth",
        "Content-Type",
        "Content-Encoding",
    }


def test_nothing_of_global_scope_is_in_report() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange: what other code in the process could add.
    transport = CollectingTransport()
    sender = _build_sender(transport)
    with sentry_sdk.new_scope() as scope:
        scope.set_user({"email": "marker@example.test"})
        scope.set_tag("marker", "marker")
        scope.set_context("marker", {"marker": "marker"})
        scope.add_breadcrumb({"message": "marker"})
        scope.add_attachment(bytes=b"marker", filename="marker.txt")

        # Act
        sender.send(_build_report())

    # Assert
    [sent_bytes] = transport.sent_bytes
    assert b"marker" not in sent_bytes


def test_unknown_field_of_package_is_not_passed_on() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange: an event as a later version of the package could build it.
    transport = CollectingTransport()
    sender = _build_sender(transport)
    event: Any = {
        "field_of_next_version": "marker",
        "request": {"data": "marker", "headers": {"authorization": "marker"}},
        "contexts": {"trace": {"dynamic_sampling_context": {"marker": "marker"}}},
        "modules": {"marker": "1"},
        "breadcrumbs": {"values": [{"message": "marker"}]},
        "exception": {"values": [{"type": "marker", "value": "marker"}]},
        "user": {"email": "marker@example.test"},
        "server_name": "marker",
    }

    # Act
    sender.client.capture_event(event, hint={"error_report": _build_report()})

    # Assert
    [event_sent] = transport.read_events()
    assert event_sent.keys() == {
        "event_id",
        "timestamp",
        "platform",
        "level",
        "environment",
        "release",
        "tags",
    }
    assert b"marker" not in transport.sent_bytes[0]


def test_nothing_is_sent_when_event_cannot_be_built(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    def fail(*arguments: object, **options: object) -> None:
        raise ValueError("marker-text")

    monkeypatch.setattr("app.core.sentry.build_event", fail)
    transport = CollectingTransport()

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        _build_sender(transport).send(_build_report())

    # Assert: one line with the type, and nowhere the text of the error.
    assert transport.sent_bytes == []
    [record] = caplog.records
    assert record.levelno == logging.WARNING
    assert vars(record)["error_type"] == "ValueError"
    assert "marker" not in str(vars(record))


def test_package_is_not_loaded_when_app_has_no_dsn() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange: a new process, because this one has loaded the package already.
    code = (
        "import sys, threading, tests.conftest\n"
        "import app.main, app.worker.celery_app\n"
        "from app.core.config import get_settings\n"
        "from app.core.date_and_time import SystemClock\n"
        "from app.core.error_reports import start_error_reports\n"
        "start_error_reports(get_settings(), part='api', clock=SystemClock())\n"
        "assert not [name for name in sys.modules if name.startswith('sentry')]\n"
        "assert threading.active_count() == 1, threading.enumerate()\n"
    )

    # Act
    result = subprocess.run(  # noqa: S603  (fixed code of this test)
        [sys.executable, "-c", code],
        cwd=SERVER_SIDE_DIRECTORY,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    # Assert
    assert result.returncode == 0, result.stderr[-1000:]
