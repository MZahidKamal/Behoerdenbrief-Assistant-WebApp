"""Unit tests for the Celery app in `app/worker/celery_app.py`."""

import allure
import pytest
from celery import Celery

from app.core.config import InvalidSettingsError, load_settings
from app.worker.celery_app import create_celery_app, ping

# Allure groups the results by feature. The worker belongs to no single feature.
pytestmark = [allure.feature("server")]

# The rule the Celery app tests check (the settings table).
CELERY_APP_STORY = "ARCHITECTURE §11"

# Invented addresses with another host and database each, so a mixed-up
# setting is seen at once.
EXAMPLE_TASK_QUEUE_REDIS_URL = "redis://broker.example.test:6379/1"
EXAMPLE_TASK_RESULT_REDIS_URL = "redis://results.example.test:6379/2"

# The variables Celery reads itself before our URLs (Celery 5.7.0,
# `celery/app/utils.py`). This test file keeps its own list, so a name missing
# from the app's list is seen.
CELERY_URL_VARIABLE_NAMES = [
    "CELERY_BROKER_URL",
    "CELERY_BROKER_READ_URL",
    "CELERY_BROKER_WRITE_URL",
    "CELERY_RESULT_BACKEND",
]

# An invented password in the value of such a variable. The error must never
# show it.
EXAMPLE_CELERY_VARIABLE_PASSWORD = "example_celery_password"  # noqa: S105  (invented)


def _create_example_celery_app(monkeypatch: pytest.MonkeyPatch) -> Celery:
    # The other required settings come from `tests/conftest.py`. None of
    # Celery's own variables is set, so broker and backend come only from us.
    for variable_name in CELERY_URL_VARIABLE_NAMES:
        monkeypatch.delenv(variable_name, raising=False)
    monkeypatch.setenv("TASK_QUEUE_REDIS_URL", EXAMPLE_TASK_QUEUE_REDIS_URL)
    monkeypatch.setenv("TASK_RESULT_REDIS_URL", EXAMPLE_TASK_RESULT_REDIS_URL)
    return create_celery_app(load_settings(environment_file=None))


def test_create_celery_app_takes_broker_url_from_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(CELERY_APP_STORY)

    # Act
    celery_app = _create_example_celery_app(monkeypatch)

    # Assert
    assert celery_app.conf.broker_url == EXAMPLE_TASK_QUEUE_REDIS_URL


def test_create_celery_app_takes_result_backend_from_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(CELERY_APP_STORY)

    # Act
    celery_app = _create_example_celery_app(monkeypatch)

    # Assert
    assert celery_app.conf.result_backend == EXAMPLE_TASK_RESULT_REDIS_URL


def test_create_celery_app_accepts_only_json_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(CELERY_APP_STORY)

    # Act
    celery_app = _create_example_celery_app(monkeypatch)

    # Assert: pickle could run code from Redis, so no other format is read.
    assert celery_app.conf.accept_content == ["json"]
    assert celery_app.conf.result_accept_content == ["json"]


def test_create_celery_app_serializes_tasks_and_results_as_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(CELERY_APP_STORY)

    # Act
    celery_app = _create_example_celery_app(monkeypatch)

    # Assert
    assert celery_app.conf.task_serializer == "json"
    assert celery_app.conf.result_serializer == "json"


@pytest.mark.parametrize("variable_name", CELERY_URL_VARIABLE_NAMES)
def test_create_celery_app_refuses_when_celery_url_variable_is_set(
    monkeypatch: pytest.MonkeyPatch, variable_name: str
) -> None:
    allure.dynamic.story(CELERY_APP_STORY)

    # Arrange: our settings are fine, but Celery's own variable would win.
    settings = load_settings(environment_file=None)
    for other_variable_name in CELERY_URL_VARIABLE_NAMES:
        monkeypatch.delenv(other_variable_name, raising=False)
    variable_value = (
        f"redis://:{EXAMPLE_CELERY_VARIABLE_PASSWORD}@other.example.test:6379/7"
    )
    monkeypatch.setenv(variable_name, variable_value)

    # Act: the error is caught here, so a missing error fails the assert below.
    error_message = ""
    try:
        create_celery_app(settings)
    except InvalidSettingsError as error:
        error_message = str(error)

    # Assert: the message names the variable, but never shows its value.
    assert variable_name in error_message
    assert EXAMPLE_CELERY_VARIABLE_PASSWORD not in error_message
    assert "other.example.test" not in error_message


def test_ping_returns_pong() -> None:
    allure.dynamic.story(CELERY_APP_STORY)

    # Act: calling a task directly runs it here, without a worker or Redis.
    answer = ping()

    # Assert
    assert answer == "pong"
