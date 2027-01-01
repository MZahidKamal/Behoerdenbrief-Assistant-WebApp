"""Unit tests for the start and stop in `app/worker/worker_error_reports.py`.

Celery sends these signals in a real worker. Here the tests send them.
"""

import logging
from functools import partial

import allure
import pytest
from celery.signals import worker_process_init, worker_process_shutdown, worker_ready

# Importing the Celery app registers the signal handlers, as in a real worker.
import app.worker.celery_app  # noqa: F401
from app.core.error_reports import OWN_LOGGER_NAME, start_error_reports
from tests.support.error_reports import CollectingTransport, build_settings_with_dsn

pytestmark = [allure.feature("server")]

ERROR_REPORT_STORY = "SECURITY §15"


def _count_log_handlers() -> int:
    return len(logging.getLogger(OWN_LOGGER_NAME).handlers)


def test_reports_run_between_start_and_end_of_worker_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange: the real start, but its reports stay in memory.
    transport = CollectingTransport()
    monkeypatch.setattr(
        "app.worker.worker_error_reports.get_settings", build_settings_with_dsn
    )
    monkeypatch.setattr(
        "app.worker.worker_error_reports.start_error_reports",
        partial(start_error_reports, transport=transport),
    )
    handlers_before = _count_log_handlers()

    # Act
    worker_process_init.send(sender=None)
    handlers_while_running = _count_log_handlers()
    logging.getLogger("app.error_report_test").error("A step failed")
    worker_process_shutdown.send(sender=None, pid=0, exitcode=0)

    # Assert
    assert handlers_while_running == handlers_before + 1
    assert _count_log_handlers() == handlers_before
    [event] = transport.read_events()
    assert event["tags"].get("part") == "worker"


def test_main_process_warns_once_when_production_has_no_dsn(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    settings = build_settings_with_dsn(app_env="production", sentry_dsn=None)
    monkeypatch.setattr(
        "app.worker.worker_error_reports.get_settings", lambda: settings
    )

    # Act: the main process is ready, and one child process starts and ends.
    with caplog.at_level(logging.WARNING, logger="app"):
        worker_ready.send(sender=None)
        worker_process_init.send(sender=None)
        worker_process_shutdown.send(sender=None, pid=0, exitcode=0)

    # Assert
    assert [record.getMessage() for record in caplog.records] == [
        "Error reports are off, because SENTRY_DSN is not set",
        "Email is off, because the Mailjet settings are not set",
        "Payments are off, because STRIPE_SECRET_KEY is not set",
    ]
