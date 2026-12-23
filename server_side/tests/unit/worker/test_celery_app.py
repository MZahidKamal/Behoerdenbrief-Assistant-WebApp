"""Unit tests for the Celery app in `app/worker/celery_app.py`."""

import copy
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

import allure
import pytest
from celery import Celery
from celery.beat import PersistentScheduler
from celery.schedules import crontab

from app.core.config import InvalidSettingsError, load_settings
from app.worker.celery_app import celery_app, create_celery_app, ping

# Allure groups the results by feature. The worker belongs to no single feature.
pytestmark = [allure.feature("server")]

# The rule the Celery app tests check (the settings table).
CELERY_APP_STORY = "ARCHITECTURE §11"

# The rules the tests of the Beat schedule check.
BEAT_SCHEDULE_STORY = "ARCHITECTURE §4"
BEAT_TIME_ZONE_STORY = "RULES §4.5"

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


def _return_moment(moment: datetime) -> datetime:
    # The clock of a schedule, standing still.
    return moment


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


def test_beat_schedule_has_exactly_the_planned_entries(tmp_path: Path) -> None:
    allure.dynamic.story(BEAT_SCHEDULE_STORY)

    # Act: Beat's own scheduler reads the schedule and may add entries, for
    # example a clean-up of old results.
    scheduler = PersistentScheduler(
        app=celery_app, schedule_filename=str(tmp_path / "beat-schedule")
    )
    try:
        planned_entries = {
            name: (entry.task, entry.schedule, entry.args, entry.kwargs, entry.options)
            for name, entry in scheduler.schedule.items()
        }
    finally:
        scheduler.close()

    # Assert
    assert planned_entries == {
        "ping-every-5-minutes": (
            "app.worker.celery_app.ping",
            crontab(minute="*/5"),
            (),
            {},
            {"expires": 240},
        )
    }


def test_beat_schedule_names_only_registered_tasks() -> None:
    allure.dynamic.story(BEAT_SCHEDULE_STORY)

    # Act
    planned_task_names = {
        entry["task"] for entry in celery_app.conf.beat_schedule.values()
    }

    # Assert: a wrong name would fail only later, in the running worker.
    assert planned_task_names
    assert planned_task_names <= set(celery_app.tasks)


def test_beat_schedule_runs_expire_before_the_next_run() -> None:
    allure.dynamic.story(BEAT_SCHEDULE_STORY)

    for entry_name, entry in celery_app.conf.beat_schedule.items():
        # Arrange: a copy with a fixed clock, which stands at a planned run.
        run_time = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
        schedule = copy.copy(entry["schedule"])
        schedule.app = celery_app
        schedule.nowfun = partial(_return_moment, run_time)

        # Act
        time_to_next_run = schedule.remaining_estimate(run_time)

        # Assert: so runs do not pile up while the worker is off.
        expires_after = timedelta(seconds=entry["options"]["expires"])
        assert timedelta(0) < expires_after < time_to_next_run, entry_name


@pytest.mark.parametrize(
    ("moment_before", "planned_moment"),
    [
        # Winter: 08:00 in Berlin is 07:00 UTC.
        (
            datetime(2026, 1, 15, 6, 59, tzinfo=UTC),
            datetime(2026, 1, 15, 7, 0, tzinfo=UTC),
        ),
        # Summer: 08:00 in Berlin is 06:00 UTC.
        (
            datetime(2026, 7, 15, 5, 59, tzinfo=UTC),
            datetime(2026, 7, 15, 6, 0, tzinfo=UTC),
        ),
    ],
    ids=["winter", "summer"],
)
def test_daily_job_keeps_its_berlin_time_in_summer_and_winter(
    moment_before: datetime, planned_moment: datetime
) -> None:
    allure.dynamic.story(BEAT_TIME_ZONE_STORY)

    # Arrange: a job every day at 08:00. It ran the last time one day before.
    last_run_at = planned_moment - timedelta(days=1)
    early_job = crontab(
        hour=8, minute=0, app=celery_app, nowfun=partial(_return_moment, moment_before)
    )
    planned_job = crontab(
        hour=8, minute=0, app=celery_app, nowfun=partial(_return_moment, planned_moment)
    )

    # Act
    is_due_before, _ = early_job.is_due(last_run_at)
    is_due_at_planned_moment, _ = planned_job.is_due(last_run_at)

    # Assert
    assert is_due_before is False
    assert is_due_at_planned_moment is True


def test_celery_app_sends_times_in_utc() -> None:
    allure.dynamic.story(BEAT_TIME_ZONE_STORY)

    # Assert: only the schedule uses Berlin time; messages carry UTC.
    assert str(celery_app.conf.timezone) == "Europe/Berlin"
    assert celery_app.conf.enable_utc is True
