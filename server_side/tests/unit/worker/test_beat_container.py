"""Unit tests for the service `beat` in the Compose files (MEMORY D-284)."""

import importlib.util

import allure

from tests.support.compose_files import (
    DEVELOPMENT_COMPOSE_FILE,
    FULL_STACK_COMPOSE_FILE,
    read_compose_block,
    read_compose_keys,
    read_compose_lines,
)

pytestmark = [allure.feature("server"), allure.story("MEMORY D-284")]


def test_beat_is_a_service_of_its_own_that_starts_again() -> None:
    beat = read_compose_block("services", "beat")

    # A second container with this name is refused, so there is only one Beat.
    assert "container_name: bbaw_beat_container" in beat
    assert "restart: unless-stopped" in beat
    # Without an init process, the health check could not end Beat.
    assert "init: true" in beat
    assert "ports" not in read_compose_keys(beat)


def test_beat_has_the_image_and_the_settings_of_the_worker() -> None:
    beat = read_compose_block("services", "beat")
    worker = read_compose_block("services", "worker")

    for line in ("build: ./server_side", "env_file: server_side/.env"):
        assert line in beat
        assert line in worker
    for key in ("volumes", "extra_hosts", "depends_on"):
        beat_block = read_compose_block("services", "beat", key)
        assert beat_block == read_compose_block("services", "worker", key)


def test_commands_start_beat_once_and_name_no_schedule_file() -> None:
    beat_command = read_compose_block("services", "beat", "command")
    worker_command = read_compose_block("services", "worker", "command")

    assert beat_command == ["- celery", "- -A", "- app.worker.celery_app", "- beat"]
    assert worker_command == [
        "- celery",
        "- -A",
        "- app.worker.celery_app",
        "- worker",
        "- --concurrency=2",
    ]


def test_health_check_of_beat_runs_a_module_that_exists() -> None:
    module_name = "app.worker.beat_sign_of_life"

    health_check = read_compose_block("services", "beat", "healthcheck")

    assert f'test: ["CMD", "python", "-m", "{module_name}"]' in health_check
    assert "interval: 30s" in health_check
    assert importlib.util.find_spec(module_name) is not None


def test_full_stack_tests_have_no_beat() -> None:
    # Its planned tasks would work on the rows of the developer.
    services = read_compose_block("services", compose_file=FULL_STACK_COMPOSE_FILE)
    lines = read_compose_lines(FULL_STACK_COMPOSE_FILE)

    assert read_compose_keys(services) == {"redis", "server", "worker"}
    assert [line for line in lines if "beat" in line] == []
    # The same search finds Beat in the other file.
    assert [
        line for line in read_compose_lines(DEVELOPMENT_COMPOSE_FILE) if "beat" in line
    ]
