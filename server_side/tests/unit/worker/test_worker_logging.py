"""Unit tests for the log setup of the worker in `app/worker/worker_logging.py`.

The tests start Celery's own log setup, as a real worker does, and read what
arrives on standard output and standard error.
"""

import json
import logging
from collections.abc import Iterator
from typing import Literal

import allure
import pytest
from billiard.util import get_logger as get_process_pool_logger
from celery import Celery
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings, load_settings
from app.core.download_path import MASKED_DOWNLOAD_TOKEN
from app.worker.celery_app import celery_app, create_celery_app
from app.worker.task_base import run_async, start_worker_runtime, stop_worker_runtime
from tests.support.logging_state import keep_logging_state

# Allure groups the results by feature. The worker belongs to no single feature.
pytestmark = [allure.feature("server")]

LOG_RULES_STORY = "RULES §8"
LOG_SECRETS_STORY = "SECURITY §15"

# Invented values. Tests check that they never reach a log line.
EXAMPLE_DOWNLOAD_TOKEN = "invented-download-token-123"  # noqa: S105  (test value)
EXAMPLE_REDIS_PASSWORD = "invented_redis_password"  # noqa: S105  (test value)
EXAMPLE_TASK_ARGUMENT = "invented-argument"

# Celery writes these variables during its log setup.
CELERY_LOG_VARIABLE_NAMES = [
    "_MP_FORK_LOGLEVEL_",
    "_MP_FORK_LOGFILE_",
    "_MP_FORK_LOGFORMAT_",
]


@pytest.fixture(autouse=True)
def restore_logging_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Put the global logging state and Celery's own state back after each test.

    Args:
        monkeypatch: Puts the changed variables and the flag of Celery back.

    Yields:
        Nothing. The test runs between the setup and the clean-up.
    """
    for variable_name in CELERY_LOG_VARIABLE_NAMES:
        monkeypatch.setenv(variable_name, "")
    # Celery sets up its logs only once per process, so each test starts new.
    monkeypatch.setattr("celery.app.log.Logging._setup", False)
    with keep_logging_state():
        yield


def _start_celery_log_setup(
    monkeypatch: pytest.MonkeyPatch, log_level: Literal["INFO", "WARNING"] = "INFO"
) -> None:
    # JSON lines, so a test can read each field.
    settings = Settings(app_env="production", log_level=log_level)
    monkeypatch.setattr("app.worker.worker_logging.get_settings", lambda: settings)
    celery_app.log.setup_logging_subsystem(loglevel="INFO")


def _read_log_entries(capsys: pytest.CaptureFixture[str]) -> list[dict[str, object]]:
    # Standard error must stay empty: a line there does not have our format.
    captured_output = capsys.readouterr()
    assert captured_output.err == ""
    return [json.loads(line) for line in captured_output.out.splitlines()]


def _create_celery_app_for_test_tasks() -> Celery:
    # An own app, so a test task never stays in the app of the worker.
    return create_celery_app(get_settings())


@pytest.mark.parametrize(
    "logger_name",
    ["celery.worker.strategy", "celery.task", "celery.beat", "app.example"],
)
def test_worker_log_setup_writes_line_once_in_our_format(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    logger_name: str,
) -> None:
    allure.dynamic.story(LOG_RULES_STORY)

    # Arrange
    _start_celery_log_setup(monkeypatch)

    # Act
    logging.getLogger(logger_name).info("Example line")

    # Assert
    log_entries = _read_log_entries(capsys)
    assert len(log_entries) == 1
    assert log_entries[0].get("logger") == logger_name
    assert log_entries[0].get("message") == "Example line"


def test_worker_log_setup_follows_log_level_of_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(LOG_RULES_STORY)

    # Arrange: Celery itself is started with the level INFO.
    _start_celery_log_setup(monkeypatch, log_level="WARNING")

    # Act
    logging.getLogger("celery.beat").info("Information")
    logging.getLogger("celery.beat").warning("Warning")

    # Assert
    messages = [entry.get("message") for entry in _read_log_entries(capsys)]
    assert messages == ["Warning"]


def test_worker_log_setup_writes_process_pool_error_in_our_format(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(LOG_RULES_STORY)

    # Arrange
    _start_celery_log_setup(monkeypatch)

    # Act: the pool writes such a line when a worker process has crashed.
    get_process_pool_logger().error("Process %r exited", "example")

    # Assert
    messages = [entry.get("message") for entry in _read_log_entries(capsys)]
    assert messages == ["Process 'example' exited"]


def test_worker_log_setup_keeps_download_token_masked(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(LOG_SECRETS_STORY)

    # Arrange
    _start_celery_log_setup(monkeypatch)

    # Act
    logging.getLogger("uvicorn.access").info(
        "GET %s", f"/api/v1/downloads/{EXAMPLE_DOWNLOAD_TOKEN}"
    )

    # Assert
    messages = [entry.get("message") for entry in _read_log_entries(capsys)]
    assert messages == [f"GET /api/v1/downloads/{MASKED_DOWNLOAD_TOKEN}"]


def test_successful_task_line_has_task_id_but_no_arguments(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(LOG_SECRETS_STORY)

    # Arrange
    app_for_test_tasks = _create_celery_app_for_test_tasks()

    @app_for_test_tasks.task(name="tests.do_nothing", shared=False)
    def do_nothing(_example_argument: str) -> None:
        return None

    _start_celery_log_setup(monkeypatch)

    # Act
    result = do_nothing.apply(args=(EXAMPLE_TASK_ARGUMENT,))

    # Assert
    log_entries = _read_log_entries(capsys)
    assert len(log_entries) == 1
    assert "succeeded" in str(log_entries[0].get("message"))
    assert log_entries[0].get("task_id") == result.id
    assert EXAMPLE_TASK_ARGUMENT not in str(log_entries[0])


def test_failed_task_line_has_traceback_but_no_arguments(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(LOG_SECRETS_STORY)

    # Arrange
    app_for_test_tasks = _create_celery_app_for_test_tasks()

    @app_for_test_tasks.task(name="tests.fail", shared=False)
    def fail(_example_argument: str) -> None:
        raise ValueError("invented error")

    _start_celery_log_setup(monkeypatch)

    # Act
    result = fail.apply(args=(EXAMPLE_TASK_ARGUMENT,))

    # Assert
    log_entries = _read_log_entries(capsys)
    assert len(log_entries) == 1
    assert log_entries[0].get("level") == "ERROR"
    assert log_entries[0].get("task_id") == result.id
    assert "ValueError: invented error" in str(log_entries[0].get("exception"))
    assert EXAMPLE_TASK_ARGUMENT not in str(log_entries[0])


def test_service_line_has_task_id_when_run_async_runs_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(LOG_RULES_STORY)

    # Arrange: the service runs on the event loop thread, not on the thread of
    # the task. No connection is opened, because it uses no database.
    app_for_test_tasks = _create_celery_app_for_test_tasks()

    async def write_example_line(_session: AsyncSession) -> None:
        logging.getLogger("app.example").info("Service line")

    @app_for_test_tasks.task(name="tests.write_line", shared=False)
    def write_line() -> None:
        run_async(write_example_line, timeout_seconds=10.0)

    _start_celery_log_setup(monkeypatch)

    # Act
    start_worker_runtime(get_settings().database_url)
    try:
        result = write_line.apply()
    finally:
        stop_worker_runtime()

    # Assert
    task_ids_by_message = {
        entry.get("message"): entry.get("task_id")
        for entry in _read_log_entries(capsys)
    }
    assert task_ids_by_message.get("Service line") == result.id


def test_line_after_a_task_has_no_task_id(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(LOG_RULES_STORY)

    # Arrange
    app_for_test_tasks = _create_celery_app_for_test_tasks()

    @app_for_test_tasks.task(name="tests.do_nothing", shared=False)
    def do_nothing() -> None:
        return None

    _start_celery_log_setup(monkeypatch)

    # Act
    do_nothing.apply()
    logging.getLogger("app.example").info("Later line")

    # Assert
    last_log_entry = _read_log_entries(capsys)[-1]
    assert last_log_entry.get("message") == "Later line"
    assert "task_id" not in last_log_entry


def test_celery_addresses_for_logs_hide_the_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(LOG_SECRETS_STORY)

    # Arrange
    redis_address = f"redis://:{EXAMPLE_REDIS_PASSWORD}@redis.example.test:6379"
    monkeypatch.setenv("TASK_QUEUE_REDIS_URL", f"{redis_address}/1")
    monkeypatch.setenv("TASK_RESULT_REDIS_URL", f"{redis_address}/2")
    app_with_passwords = create_celery_app(load_settings(environment_file=None))

    # Act: the start banner and the connection lines use these two texts.
    broker_address = app_with_passwords.connection().as_uri()
    result_address = app_with_passwords.backend.as_uri()

    # Assert
    assert "redis.example.test" in broker_address
    assert "redis.example.test" in result_address
    assert EXAMPLE_REDIS_PASSWORD not in broker_address
    assert EXAMPLE_REDIS_PASSWORD not in result_address
