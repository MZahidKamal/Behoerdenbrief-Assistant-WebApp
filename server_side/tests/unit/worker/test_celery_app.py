"""Unit tests for the Celery app in `app/worker/celery_app.py`."""

import copy
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

import allure
import pytest
from celery import Celery
from celery.schedules import crontab

from app.core.config import InvalidSettingsError, load_settings
from app.worker import beat_sign_of_life
from app.worker.beat_scheduler import SignOfLifeScheduler
from app.worker.celery_app import TASK_MODULES, celery_app, create_celery_app

# Allure groups the results by feature. The worker belongs to no single feature.
pytestmark = [allure.feature("server")]

# The rule the Celery app tests check (the settings table).
CELERY_APP_STORY = "ARCHITECTURE §11"

# The rules for results and for a second delivery of a task.
TASK_RESULT_STORY = "RULES §7"
TASK_DELIVERY_STORY = "RULES §4.4"

# The rules the tests of the Beat schedule check.
BEAT_SCHEDULE_STORY = "ARCHITECTURE §4"
BEAT_TIME_ZONE_STORY = "RULES §4.5"

# The task that Beat sends every 5 minutes.
RESTART_TASK_NAME = "app.worker.maintenance_tasks.restart_stuck_background_work"

# The first line of the program is what `celery -A app.worker.celery_app` does,
# the second one is what a worker does at its start.
WORKER_START_PROGRAM = """
from app.worker.celery_app import celery_app
celery_app.loader.init_worker()
print("\\n".join(celery_app.tasks))
"""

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


def test_create_celery_app_stores_no_results_and_no_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(TASK_RESULT_STORY)

    # Act
    celery_app = _create_example_celery_app(monkeypatch)

    # Assert: an error text can hold personal data, so it never goes to Redis.
    assert celery_app.conf.task_ignore_result is True
    assert celery_app.conf.task_store_errors_even_if_ignored is False
    assert celery_app.conf.task_track_started is False


def test_all_tasks_of_the_app_ignore_their_results() -> None:
    allure.dynamic.story(TASK_RESULT_STORY)

    # Arrange: load all tasks, like a worker at its start.
    celery_app.loader.import_default_modules()

    # Act: a task can have its own option, which wins over the app's setting.
    storing_task_names = [
        name
        for name, task in celery_app.tasks.items()
        if not name.startswith("celery.")
        and (not task.ignore_result or task.store_errors_even_if_ignored)
    ]

    # Assert
    assert RESTART_TASK_NAME in celery_app.tasks
    assert storing_task_names == []


def test_create_celery_app_never_sends_running_task_a_second_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(TASK_DELIVERY_STORY)

    # Act
    celery_app = _create_example_celery_app(monkeypatch)

    # Assert: Redis gives a message out again after this time. It counts from
    # the moment the worker took the message, so a worker takes no message that
    # must wait. The longest task has 30 minutes.
    assert celery_app.conf.broker_transport_options == {"visibility_timeout": 3600}
    assert celery_app.conf.worker_prefetch_multiplier == 1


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


def test_new_worker_process_knows_the_task_of_the_maintenance_job() -> None:
    allure.dynamic.story(TASK_DELIVERY_STORY)

    # Act: a new process, because in this one another test may have imported
    # the task already.
    result = subprocess.run(  # noqa: S603  (a fixed program of this file)
        [sys.executable, "-c", WORKER_START_PROGRAM],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    # Assert
    assert result.returncode == 0, result.stderr
    assert RESTART_TASK_NAME in result.stdout.splitlines()


def test_worker_loads_the_tasks_module_of_every_feature() -> None:
    allure.dynamic.story(TASK_DELIVERY_STORY)

    # Act: a worker refuses the messages of a task that it did not load.
    app_folder = Path(__file__).parents[3] / "app"
    assert app_folder.is_dir()
    module_names = {
        ".".join(("app", *path.relative_to(app_folder).with_suffix("").parts))
        for path in app_folder.glob("features/*/tasks.py")
    }

    # Assert
    assert module_names <= set(TASK_MODULES)


@pytest.fixture
def no_sign_of_life(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Let the scheduler save its sign of life in an empty folder.

    Returns:
        The folder.
    """
    sign_file = tmp_path / "beat-sign-of-life"
    monkeypatch.setattr(beat_sign_of_life, "SIGN_OF_LIFE_FILE", sign_file)
    return tmp_path


@pytest.mark.usefixtures("no_sign_of_life")
def test_beat_schedule_has_exactly_the_planned_entries() -> None:
    allure.dynamic.story(BEAT_SCHEDULE_STORY)

    # Act: Beat's own scheduler reads the schedule and may add entries, for
    # example a clean-up of old results.
    scheduler = SignOfLifeScheduler(app=celery_app)
    planned_entries = {
        name: (entry.task, entry.schedule, entry.args, entry.kwargs, entry.options)
        for name, entry in scheduler.schedule.items()
    }

    # Assert
    assert planned_entries == {
        "restart-stuck-background-work-every-5-minutes": (
            RESTART_TASK_NAME,
            crontab(minute="*/5"),
            (),
            {},
            {"expires": 240},
        ),
        "disable-logins-of-deleted-accounts-every-10-minutes": (
            "app.features.users.tasks.disable_logins_of_deleted_accounts",
            crontab(minute="2-59/10"),
            (),
            {},
            {"expires": 540},
        ),
        "end-payments-of-deleted-accounts-every-10-minutes": (
            "app.features.billing.tasks.end_payments_of_deleted_accounts",
            crontab(minute="7-59/10"),
            (),
            {},
            {"expires": 540},
        ),
        "expire-trials-every-hour": (
            "app.features.billing.tasks.expire_trials",
            crontab(minute=1),
            (),
            {},
            {"expires": 3000},
        ),
        "send-trial-ending-emails-every-hour-from-08-00-to-20-00": (
            "app.features.billing.tasks.send_trial_ending_emails",
            crontab(hour="8-20", minute=8),
            (),
            {},
            {"expires": 3000},
        ),
        "create-missing-stripe-prices-every-hour": (
            "app.features.billing.tasks.create_missing_stripe_prices",
            crontab(minute=14),
            (),
            {},
            {"expires": 3000},
        ),
        "repair-payments-every-hour": (
            "app.features.billing.tasks.repair_payments",
            crontab(minute=19),
            (),
            {},
            {"expires": 3000},
        ),
        "delete-pending-files-every-hour": (
            "app.features.file_deletion.tasks.delete_pending_files",
            crontab(minute=41),
            (),
            {},
            {"expires": 3000},
        ),
        "delete-expired-data-exports-every-hour": (
            "app.features.users.tasks.delete_expired_data_exports",
            crontab(minute=46),
            (),
            {},
            {"expires": 3000},
        ),
        "delete-unused-source-files-every-hour": (
            "app.features.knowledge.tasks.delete_unused_source_files",
            crontab(minute=51),
            (),
            {},
            {"expires": 3000},
        ),
        "recrawl-due-sources-every-hour": (
            "app.features.knowledge.tasks.recrawl_due_sources",
            crontab(minute=56),
            (),
            {},
            {"expires": 3000},
        ),
    }


def test_every_job_runs_at_least_every_hour_of_its_day() -> None:
    allure.dynamic.story(BEAT_SCHEDULE_STORY)

    # Act: one fixed hour would be lost when the host is off at this hour.
    hours_of_jobs = {
        name: entry["schedule"].hour
        for name, entry in celery_app.conf.beat_schedule.items()
    }

    # Assert: only the emails stop at night.
    night_free_job = "send-trial-ending-emails-every-hour-from-08-00-to-20-00"
    assert hours_of_jobs.pop(night_free_job) == set(range(8, 21))
    assert hours_of_jobs
    assert all(hours == set(range(24)) for hours in hours_of_jobs.values())


def test_no_two_jobs_start_at_the_same_minute() -> None:
    allure.dynamic.story(BEAT_SCHEDULE_STORY)

    # Act
    minutes = [
        minute
        for entry in celery_app.conf.beat_schedule.values()
        for minute in entry["schedule"].minute
    ]

    # Assert: the worker has only two processes.
    assert minutes
    assert len(minutes) == len(set(minutes))


def test_start_of_beat_makes_up_no_missed_run_and_keeps_the_plan(
    no_sign_of_life: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("MEMORY D-284")

    # Arrange: the same plan with a clock that this test moves. Beat starts half a
    # minute after a planned time, at 12:20:30 in Berlin.
    now = datetime(2026, 1, 15, 11, 20, 30, tzinfo=UTC)
    planned_jobs = {}
    for name, entry in celery_app.conf.beat_schedule.items():
        schedule = copy.copy(entry["schedule"])
        schedule.nowfun = lambda: now
        planned_jobs[name] = {**entry, "schedule": schedule}
    monkeypatch.setitem(celery_app.conf, "beat_schedule", planned_jobs)
    sent_names: list[str] = []
    monkeypatch.setattr(
        SignOfLifeScheduler,
        "apply_async",
        lambda _scheduler, entry, **_options: sent_names.append(entry.name),
    )
    monkeypatch.setattr(SignOfLifeScheduler, "producer", None)
    scheduler = SignOfLifeScheduler(app=celery_app)

    def send_due_jobs() -> None:
        while scheduler.tick() == 0:
            pass

    # Act and assert: nothing at the start, whatever was missed before.
    send_due_jobs()
    assert sent_names == []

    # One hour later, each job was sent at each of its times, and never twice.
    for _ in range(60):
        now += timedelta(minutes=1)
        send_due_jobs()
    assert Counter(sent_names) == {
        name: len(entry["schedule"].minute) for name, entry in planned_jobs.items()
    }
    # Beat leaves only its sign of life on the disk.
    assert [path.name for path in no_sign_of_life.iterdir()] == ["beat-sign-of-life"]


def test_no_daily_job_is_planned_in_the_hour_of_the_clock_change() -> None:
    allure.dynamic.story(BEAT_TIME_ZONE_STORY)

    # Act: a job that runs in every hour has no such problem.
    planned_hours = {
        name: entry["schedule"].hour
        for name, entry in celery_app.conf.beat_schedule.items()
        if len(entry["schedule"].hour) < 24
    }

    # Assert: from 02:00 to 03:00 the hour is missing once and comes twice once
    # a year.
    assert planned_hours
    assert all(2 not in hours for hours in planned_hours.values()), planned_hours


def test_beat_schedule_names_only_registered_tasks() -> None:
    allure.dynamic.story(BEAT_SCHEDULE_STORY)

    # Arrange: load all tasks, like a worker at its start.
    celery_app.loader.import_default_modules()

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
        # Arrange: a copy with a fixed clock, which stands at the first planned run
        # after noon.
        noon = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
        schedule = copy.copy(entry["schedule"])
        schedule.app = celery_app
        schedule.nowfun = partial(_return_moment, noon)
        run_time = noon + schedule.remaining_estimate(noon)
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
