"""Unit tests for the sign of life of Beat and its health check (MEMORY D-284).

The folder of the processes is a copy in the form of Linux, and nothing is really
ended.
"""

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import allure
import pytest
from celery.beat import Scheduler, Service

from app.worker import beat_sign_of_life
from app.worker.beat_scheduler import SignOfLifeScheduler
from app.worker.beat_sign_of_life import (
    LONGEST_SLEEP_SECONDS,
    MAXIMUM_SILENCE_SECONDS,
    BeatProcess,
    check_beat,
    find_beat_process,
    read_seconds_since_sign,
    save_sign_of_life,
)
from app.worker.celery_app import celery_app

pytestmark = [allure.feature("server"), allure.story("MEMORY D-284")]

# The seconds since the start of the invented computer.
NOW = 50_000.0
BEAT_PROCESS_ID = 7
LONG = 5_000.0


@dataclass
class World:
    """The files that the check reads, and the processes that it has ended."""

    sign_file: Path
    process_folder: Path
    ended_processes: list[tuple[int, int]] = field(default_factory=list)

    def add_process(
        self, process_id: int, *, parent_id: int, age: float, name: str = "celery"
    ) -> None:
        """Add a running process."""
        folder = self.process_folder / str(process_id)
        folder.mkdir()
        start_ticks = int((NOW - age) * 100)
        # The fields 5 to 21 do not matter. Each has another value, so a wrong
        # place is seen.
        other_fields = " ".join(str(number) for number in range(5, 22))
        (folder / "stat").write_text(
            f"{process_id} ({name}) S {parent_id} {other_fields} {start_ticks} 0 0\n",
            encoding="utf-8",
        )

    def set_sign(self, age: float) -> None:
        """Save a sign of this age."""
        self.sign_file.write_text(str(NOW - age), encoding="ascii")


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    """Give an invented container without Beat and without a sign."""
    process_folder = tmp_path / "proc"
    process_folder.mkdir()
    (process_folder / "uptime").write_text(f"{NOW} 99999.5\n", encoding="ascii")
    world = World(tmp_path / "beat-sign-of-life", process_folder)
    # The init process, and the check itself, which Docker starts from outside.
    world.add_process(1, parent_id=0, age=LONG, name="docker-init")
    world.add_process(55, parent_id=0, age=0.1, name="python")
    monkeypatch.setattr(beat_sign_of_life, "SIGN_OF_LIFE_FILE", world.sign_file)
    monkeypatch.setattr(beat_sign_of_life, "PROCESS_FOLDER", process_folder)
    # Only the clock of this module stands still, not the one of pytest.
    still_clock = SimpleNamespace(monotonic=lambda: NOW)
    monkeypatch.setattr(beat_sign_of_life, "time", still_clock)
    monkeypatch.setattr(
        os, "kill", lambda *arguments: world.ended_processes.append(arguments)
    )
    return world


def _add_beat(world: World, *, age: float = LONG) -> None:
    world.add_process(BEAT_PROCESS_ID, parent_id=1, age=age, name="celery (beat) x")


@pytest.mark.parametrize(
    ("sign_age", "is_healthy"),
    [
        (0.0, True),
        (MAXIMUM_SILENCE_SECONDS, True),
        (MAXIMUM_SILENCE_SECONDS + 1, False),
        (LONG, False),
    ],
)
def test_beat_ends_only_when_its_sign_is_too_old(
    world: World, sign_age: float, *, is_healthy: bool
) -> None:
    _add_beat(world)
    world.set_sign(sign_age)

    exit_code = check_beat()

    assert exit_code == (0 if is_healthy else 1)
    assert world.ended_processes == ([] if is_healthy else [(BEAT_PROCESS_ID, 9)])


@pytest.mark.parametrize("content", [None, "", "no number"])
def test_beat_without_a_usable_sign_ends_after_the_same_time(
    world: World, content: str | None
) -> None:
    if content is not None:
        world.sign_file.write_text(content, encoding="ascii")
    _add_beat(world, age=MAXIMUM_SILENCE_SECONDS + 1)

    assert read_seconds_since_sign() is None
    assert check_beat() == 1
    assert world.ended_processes == [(BEAT_PROCESS_ID, 9)]


@pytest.mark.parametrize("old_sign_age", [None, LONG])
def test_beat_that_has_just_started_gets_time_for_its_first_sign(
    world: World, old_sign_age: float | None
) -> None:
    # The sign of the process before can still be there.
    if old_sign_age is not None:
        world.set_sign(old_sign_age)
    _add_beat(world, age=MAXIMUM_SILENCE_SECONDS - 1)

    assert check_beat() == 0
    assert world.ended_processes == []


def test_sign_from_before_the_start_of_the_computer_does_not_count(
    world: World,
) -> None:
    # The clock begins again at 0, so the old sign lies in the future.
    world.set_sign(-LONG)
    _add_beat(world, age=MAXIMUM_SILENCE_SECONDS + 1)

    assert read_seconds_since_sign() is None
    assert check_beat() == 1


def test_container_without_beat_is_not_healthy(world: World) -> None:
    world.set_sign(0)

    assert find_beat_process() is None
    assert check_beat() == 1
    assert world.ended_processes == []


def test_beat_is_the_child_of_the_init_process(world: World) -> None:
    _add_beat(world, age=300)
    world.add_process(99, parent_id=BEAT_PROCESS_ID, age=200)

    beat_process = find_beat_process()

    assert beat_process == BeatProcess(process_id=BEAT_PROCESS_ID, age_seconds=300)


def test_process_that_ends_during_the_search_is_left_out(world: World) -> None:
    # Its folder is still listed, but its file cannot be read any more.
    (world.process_folder / "2" / "stat").mkdir(parents=True)
    assert find_beat_process() is None
    _add_beat(world, age=300)

    beat_process = find_beat_process()

    assert beat_process is not None
    assert beat_process.process_id == BEAT_PROCESS_ID


def test_saved_sign_is_fresh_and_leaves_no_second_file(world: World) -> None:
    world.set_sign(LONG)

    save_sign_of_life()

    assert read_seconds_since_sign() == 0
    assert [path.name for path in world.sign_file.parent.glob("beat*")] == [
        world.sign_file.name
    ]


# The scheduler.


def test_beat_looks_at_its_plan_several_times_before_it_is_too_old() -> None:
    # The way in which the command `celery beat` finds its scheduler.
    service = Service(app=celery_app, scheduler_cls=celery_app.conf.beat_scheduler)
    scheduler = service.get_scheduler(lazy=True)

    assert type(scheduler) is SignOfLifeScheduler
    assert scheduler.max_interval == LONGEST_SLEEP_SECONDS
    assert MAXIMUM_SILENCE_SECONDS >= 4 * LONGEST_SLEEP_SECONDS


def test_each_look_at_the_plan_renews_the_sign_before_its_work(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    sign_ages: list[float | None] = []

    def look(_scheduler: Scheduler) -> float:
        sign_ages.append(read_seconds_since_sign())
        return 12.5

    monkeypatch.setattr(Scheduler, "tick", look)
    scheduler = SignOfLifeScheduler(app=celery_app)
    world.set_sign(LONG)

    assert scheduler.tick() == 12.5
    assert sign_ages == [0]


@pytest.mark.parametrize(
    ("sign_age", "expected_seconds"), [(None, []), (-LONG, []), (90.4, [90])]
)
def test_second_start_in_the_same_container_writes_one_warning(
    world: World,
    caplog: pytest.LogCaptureFixture,
    sign_age: float | None,
    expected_seconds: list[int],
) -> None:
    if sign_age is not None:
        world.set_sign(sign_age)

    with caplog.at_level(logging.INFO, logger="app"):
        SignOfLifeScheduler(app=celery_app)

    assert [
        (record.levelno, vars(record).get("seconds_since_last_sign"))
        for record in caplog.records
    ] == [(logging.WARNING, seconds) for seconds in expected_seconds]
