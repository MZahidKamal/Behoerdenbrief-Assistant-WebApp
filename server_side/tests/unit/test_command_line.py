"""Unit tests for the developer command entry point in `app/command_line.py`."""

import argparse
import json
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import allure
import pytest
from pydantic import SecretStr

import app.command_line
import app.core.config
import app.main
from app.command_line import (
    DEFAULT_OPENAPI_OUTPUT_PATH,
    DEFAULT_SEED_FILE_PATH,
    DEVELOPER_COMMANDS,
    DeveloperCommand,
    main,
)
from app.core.config import InvalidSettingsError
from app.core.identity_data_retention import IdentityDataRetention
from app.features.billing.constants import Currency, LimitScope
from app.initial_data_seed import (
    InitialAuthority,
    InitialData,
    InitialPaidPlan,
    InitialTrialPlan,
    load_initial_data,
)
from app.worker.task_sender import CeleryTaskSender
from tests.support.seed_content import INVENTED_TEXT, write_seed_text

# Allure groups the results by feature. The commands belong to no feature.
pytestmark = [allure.feature("server")]

# The command never connects in these tests, so the address is never used.
FAKE_DATABASE_URL = SecretStr("postgresql://localhost/never_used")
TYPED_EMAIL = "someone@example.test"


def _return_fake_settings() -> SimpleNamespace:
    return SimpleNamespace(database_url=FAKE_DATABASE_URL)


def _add_greeting_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--name", required=True)


def _make_greeting_command(received_names: list[str]) -> DeveloperCommand:
    # An invented command that remembers the `--name` it got.
    def run_greeting(parsed_arguments: argparse.Namespace) -> int:
        received_names.append(parsed_arguments.name)
        return 0

    return DeveloperCommand(
        name="say_example_greeting",
        description="Say an example greeting.",
        add_arguments=_add_greeting_arguments,
        run=run_greeting,
    )


def _make_failing_command() -> DeveloperCommand:
    # An invented command that reports a failure with exit code 1.
    return DeveloperCommand(
        name="fail_on_purpose",
        description="Fail on purpose.",
        add_arguments=lambda parser: None,
        run=lambda parsed_arguments: 1,
    )


def test_main_lists_commands_and_returns_0_when_no_command_is_given(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange
    commands = [_make_greeting_command([]), _make_failing_command()]

    # Act
    exit_code = main([], commands)

    # Assert: every command with its description is in the list.
    output = capsys.readouterr().out
    assert exit_code == 0
    assert "say_example_greeting" in output
    assert "Say an example greeting." in output
    assert "fail_on_purpose" in output


def test_main_runs_command_with_its_option_when_name_is_given() -> None:
    # Arrange
    received_names: list[str] = []
    commands = [_make_greeting_command(received_names)]

    # Act
    exit_code = main(["say_example_greeting", "--name", "Example"], commands)

    # Assert
    assert exit_code == 0
    assert received_names == ["Example"]


def test_main_returns_command_exit_code_when_command_fails() -> None:
    # Arrange
    commands = [_make_failing_command()]

    # Act
    exit_code = main(["fail_on_purpose"], commands)

    # Assert
    assert exit_code == 1


def test_main_stops_with_exit_code_2_when_command_is_unknown(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange
    commands = [_make_greeting_command([])]

    # Act
    with pytest.raises(SystemExit) as system_exit:
        main(["does_not_exist"], commands)

    # Assert: argparse names the valid commands.
    assert system_exit.value.code == 2
    assert "say_example_greeting" in capsys.readouterr().err


def test_main_stops_with_exit_code_2_when_required_option_is_missing() -> None:
    # Arrange
    commands = [_make_greeting_command([])]

    # Act
    with pytest.raises(SystemExit) as system_exit:
        main(["say_example_greeting"], commands)

    # Assert
    assert system_exit.value.code == 2


def test_main_says_no_commands_yet_when_list_is_empty(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange: no commands at all.

    # Act
    exit_code = main([], [])

    # Assert
    assert exit_code == 0
    assert "No commands yet." in capsys.readouterr().out


def test_developer_commands_have_unique_snake_case_names_when_list_is_read() -> None:
    # Arrange
    names = [command.name for command in DEVELOPER_COMMANDS]

    # Act and assert: names are unique and in snake_case (ARCHITECTURE §12.2).
    assert len(names) == len(set(names))
    assert all(name == name.lower() and " " not in name for name in names)


def test_module_lists_commands_when_started_with_python_m(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Arrange: the same as `python -m app.command_line` without a command.
    # This file has already imported the module; `runpy` must load it fresh,
    # so it is removed for this test only (monkeypatch puts it back).
    monkeypatch.setattr(sys, "argv", ["app.command_line"])
    monkeypatch.delitem(sys.modules, "app.command_line")

    # Act: run the module as the main program, inside this test.
    with pytest.raises(SystemExit) as system_exit:
        runpy.run_module("app.command_line", run_name="__main__")

    # Assert
    assert system_exit.value.code == 0
    assert "python -m app.command_line" in capsys.readouterr().out


def test_main_lists_export_openapi_schema_when_no_command_is_given(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange: the real list of commands.

    # Act
    exit_code = main([])

    # Assert
    assert exit_code == 0
    assert "export_openapi_schema" in capsys.readouterr().out


def test_export_openapi_schema_writes_openapi_document_when_output_is_given(
    tmp_path: Path,
) -> None:
    # Arrange: a file in a new folder, so the folder is created too.
    output_path = tmp_path / "api" / "openapi.json"

    # Act
    exit_code = main(["export_openapi_schema", "--output", str(output_path)])

    # Assert: a valid OpenAPI document of our app.
    openapi_document = json.loads(output_path.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert openapi_document["openapi"].startswith("3.")
    assert openapi_document["info"]["title"] == "Behördenbrief Assistant API"
    assert "/health" in openapi_document["paths"]


def test_export_openapi_schema_writes_only_newline_endings_when_file_is_written(
    tmp_path: Path,
) -> None:
    # Arrange
    output_path = tmp_path / "openapi.json"

    # Act
    main(["export_openapi_schema", "--output", str(output_path)])

    # Assert: "\n" only, also on Windows, and one at the end; "ö" stays as is.
    file_bytes = output_path.read_bytes()
    assert b"\r\n" not in file_bytes
    assert file_bytes.endswith(b"}\n")
    assert "Behördenbrief".encode() in file_bytes


def test_export_openapi_schema_uses_client_side_path_when_output_is_missing() -> None:
    # Arrange and act: the default value of the option.
    default_path_parts = DEFAULT_OPENAPI_OUTPUT_PATH.parts[-4:]

    # Assert (RULES §5).
    assert default_path_parts == ("client_side", "lib", "api", "openapi.json")


def test_export_openapi_schema_returns_1_with_message_when_settings_are_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange: the app cannot read its settings.
    def raise_invalid_settings_error() -> None:
        raise InvalidSettingsError("Missing or invalid settings: APP_ENV (required).")

    monkeypatch.setattr(app.main, "get_settings", raise_invalid_settings_error)
    output_path = tmp_path / "openapi.json"

    # Act
    exit_code = main(["export_openapi_schema", "--output", str(output_path)])

    # Assert: a short message, no file.
    assert exit_code == 1
    assert "APP_ENV" in capsys.readouterr().err
    assert not output_path.exists()


def test_main_lists_promote_user_to_admin_when_no_command_is_given(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange: the real list of commands.

    # Act
    exit_code = main([])

    # Assert
    assert exit_code == 0
    assert "promote_user_to_admin" in capsys.readouterr().out


def test_promote_user_to_admin_returns_1_with_message_when_settings_are_missing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange: the command cannot read its settings.
    def raise_invalid_settings_error() -> None:
        raise InvalidSettingsError(
            "Missing or invalid settings: DATABASE_URL (required)."
        )

    monkeypatch.setattr(app.core.config, "get_settings", raise_invalid_settings_error)

    # Act
    exit_code = main(["promote_user_to_admin", "--email", TYPED_EMAIL])

    # Assert: a short message.
    assert exit_code == 1
    assert capsys.readouterr().err == (
        "Cannot read the settings: "
        "Missing or invalid settings: DATABASE_URL (required).\n"
    )


def test_promote_user_to_admin_passes_database_url_and_email_to_runner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange: fake settings and a runner that records what it gets.
    received_arguments: list[object] = []

    async def record_runner_arguments(database_url: SecretStr, email: str) -> int:
        received_arguments.extend([database_url, email])
        return 7

    monkeypatch.setattr(app.core.config, "get_settings", _return_fake_settings)
    monkeypatch.setattr(
        app.command_line,
        "_promote_user_to_admin_with_new_engine",
        record_runner_arguments,
    )

    # Act
    exit_code = main(["promote_user_to_admin", "--email", TYPED_EMAIL])

    # Assert: the runner's exit code is passed through.
    assert exit_code == 7
    assert received_arguments == [FAKE_DATABASE_URL, TYPED_EMAIL]


def test_promote_user_to_admin_stops_with_exit_code_2_when_email_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange: fake settings and a runner, so a missing check would return 0.
    async def return_success_exit_code(database_url: SecretStr, email: str) -> int:
        return 0

    monkeypatch.setattr(app.core.config, "get_settings", _return_fake_settings)
    monkeypatch.setattr(
        app.command_line,
        "_promote_user_to_admin_with_new_engine",
        return_success_exit_code,
    )

    # Act and assert: argparse stops before the command runs.
    with pytest.raises(SystemExit) as exit_information:
        main(["promote_user_to_admin"])

    assert exit_information.value.code == 2


def test_main_lists_allow_shared_identity(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert "allow_shared_identity" in capsys.readouterr().out


def test_allow_shared_identity_returns_1_when_settings_are_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def raise_invalid_settings_error() -> None:
        raise InvalidSettingsError("DATABASE_URL (required).")

    monkeypatch.setattr(app.core.config, "get_settings", raise_invalid_settings_error)

    exit_code = main(["allow_shared_identity", "--email", TYPED_EMAIL])

    captured_output = capsys.readouterr()
    assert exit_code == 1
    assert captured_output.err == (
        "Cannot read the settings: DATABASE_URL (required).\n"
    )
    assert captured_output.out == ""


def test_allow_shared_identity_passes_database_url_and_email_to_runner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    received_arguments: list[object] = []

    async def record_runner_arguments(database_url: SecretStr, email: str) -> int:
        received_arguments.extend([database_url, email])
        return 7

    monkeypatch.setattr(app.core.config, "get_settings", _return_fake_settings)
    monkeypatch.setattr(
        app.command_line,
        "_allow_shared_identity_with_new_engine",
        record_runner_arguments,
    )

    exit_code = main(["allow_shared_identity", "--email", TYPED_EMAIL])

    assert exit_code == 7
    assert received_arguments == [FAKE_DATABASE_URL, TYPED_EMAIL]


# The commands without options that change rows of the database.
DATABASE_COMMAND_NAMES = ["start_missing_trials", "reindex_all_sources"]


@pytest.mark.parametrize("command_name", DATABASE_COMMAND_NAMES)
def test_database_command_passes_database_url_to_runner(
    monkeypatch: pytest.MonkeyPatch, command_name: str
) -> None:
    # Arrange: fake settings and a runner that records what it gets.
    received_arguments: list[object] = []

    async def record_runner_arguments(database_url: SecretStr) -> int:
        received_arguments.append(database_url)
        return 7

    monkeypatch.setattr(app.core.config, "get_settings", _return_fake_settings)
    monkeypatch.setattr(
        app.command_line, f"_{command_name}_with_new_engine", record_runner_arguments
    )

    # Act
    exit_code = main([command_name])

    # Assert: the runner's exit code is passed through.
    assert exit_code == 7
    assert received_arguments == [FAKE_DATABASE_URL]


def test_set_missing_identity_data_periods_passes_the_settings_to_runner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    received_arguments: list[object] = []

    async def record_runner_arguments(
        database_url: SecretStr, retention: IdentityDataRetention
    ) -> int:
        received_arguments.extend([database_url, retention])
        return 7

    fake_settings = SimpleNamespace(
        database_url=FAKE_DATABASE_URL,
        identity_data_retention_years_after_invoice=9,
        identity_data_retention_days_after_deletion=30,
    )
    monkeypatch.setattr(app.core.config, "get_settings", lambda: fake_settings)
    monkeypatch.setattr(
        app.command_line,
        "_set_missing_identity_data_periods_with_new_engine",
        record_runner_arguments,
    )

    # Act
    exit_code = main(["set_missing_identity_data_periods"])

    # Assert
    assert exit_code == 7
    assert received_arguments == [
        FAKE_DATABASE_URL,
        IdentityDataRetention(years_after_invoice=9, days_after_deletion=30),
    ]


def test_reindex_all_sources_help_warns_about_costs_and_waiting_letters(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Act: argparse prints the help and stops.
    with pytest.raises(SystemExit) as exit_information:
        main(["reindex_all_sources", "--help"])

    # Assert: line breaks depend on the width of the window.
    help_text = " ".join(capsys.readouterr().out.split())
    assert exit_information.value.code == 0
    assert "This costs money: every source is embedded again." in help_text
    assert (
        "Do not use it on a live system before letters have their own worker or "
        "queue: up to 100 sources stand in the queue before the next letter."
    ) in help_text


@pytest.mark.parametrize(
    "command_name", [*DATABASE_COMMAND_NAMES, "set_missing_identity_data_periods"]
)
def test_database_command_returns_1_when_settings_are_invalid(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command_name: str,
) -> None:
    # Arrange
    def raise_invalid_settings_error() -> None:
        raise InvalidSettingsError(
            "Missing or invalid settings: DATABASE_URL (required)."
        )

    monkeypatch.setattr(app.core.config, "get_settings", raise_invalid_settings_error)

    # Act
    exit_code = main([command_name])

    # Assert
    assert exit_code == 1
    assert capsys.readouterr().err == (
        "Cannot read the settings: "
        "Missing or invalid settings: DATABASE_URL (required).\n"
    )


def test_start_reencryption_sends_one_task_without_arguments(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Arrange
    sent_tasks: list[tuple[str, object]] = []

    async def remember_task(
        _sender: CeleryTaskSender, task_name: str, work_id: object = None
    ) -> None:
        sent_tasks.append((task_name, work_id))

    monkeypatch.setattr(CeleryTaskSender, "send_task", remember_task)

    # Act
    exit_code = main(["start_reencryption"])

    # Assert
    assert exit_code == 0
    assert sent_tasks == [
        ("app.worker.maintenance_tasks.reencrypt_with_current_key", None)
    ]
    assert capsys.readouterr().out == (
        "The re-encryption is in the queue. The worker logs the result.\n"
    )


def test_start_reencryption_returns_1_with_message_when_redis_is_down(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Act: the test settings name a port where nothing listens.
    exit_code = main(["start_reencryption"])

    # Assert: no address and no traceback.
    output = capsys.readouterr()
    assert exit_code == 1
    assert output.out == ""
    assert output.err == "Redis cannot be reached. Nothing was started.\n"


def test_start_reencryption_returns_1_when_settings_are_invalid(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Arrange: the module of the worker reads the settings when it is imported.
    def raise_invalid_settings_error() -> None:
        raise InvalidSettingsError("Missing or invalid settings: REDIS_URL (required).")

    monkeypatch.setattr(app.core.config, "get_settings", raise_invalid_settings_error)
    monkeypatch.delitem(sys.modules, "app.worker.celery_app")

    # Act
    exit_code = main(["start_reencryption"])

    # Assert
    assert exit_code == 1
    assert capsys.readouterr().err == (
        "Cannot read the settings: Missing or invalid settings: REDIS_URL (required).\n"
    )


# One valid entry with invented names; tests change one part of it.
VALID_AUTHORITY_ENTRY = (
    "[[authorities]]\n"
    'seed_key = "authority:invented-office"\n'
    'display_name = "Invented Office"\n'
    'alternative_names = ["Invented Office", "Invented"]\n'
    "is_active = true\n"
)
VALID_PLAN_SECTIONS = (
    "[trial_plan]\n"
    'display_name = "Invented trial"\n'
    "trial_duration_days = 14\n"
    "transaction_limit = 3\n"
    'limit_scope = "per_authority"\n'
    "chat_message_limit_per_letter = 4\n"
    "is_active = true\n"
    "[paid_plan]\n"
    'display_name = "Invented plan"\n'
    "transaction_limit = 7\n"
    'limit_scope = "total"\n'
    "chat_message_limit_per_letter = 9\n"
    "is_active = false\n"
    "price_amount_cents = 650\n"
    'currency = "EUR"\n'
)
VALID_SEED_TEXT = VALID_AUTHORITY_ENTRY + VALID_PLAN_SECTIONS
# An exit code that no branch of `seed_initial_data` returns by itself.
RUNNER_EXIT_CODE = 7


def _write_seed_file(tmp_path: Path, seed_text: str) -> Path:
    seed_file_path = tmp_path / "initial_data.toml"
    seed_file_path.write_text(seed_text, encoding="utf-8")
    return seed_file_path


def _install_recording_seed_runner(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    # Fake settings and a runner that records what it gets, so a missing
    # check would reach the runner and return `RUNNER_EXIT_CODE`.
    received_arguments: list[object] = []

    async def record_runner_arguments(
        database_url: SecretStr, initial_data: InitialData
    ) -> int:
        received_arguments.extend([database_url, initial_data])
        return RUNNER_EXIT_CODE

    monkeypatch.setattr(app.core.config, "get_settings", _return_fake_settings)
    monkeypatch.setattr(
        app.command_line, "_seed_initial_data_with_new_engine", record_runner_arguments
    )
    return received_arguments


def test_seed_initial_data_returns_1_when_settings_are_invalid(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Arrange: the default seed file is valid; the settings are not.
    def raise_invalid_settings_error() -> None:
        raise InvalidSettingsError(
            "Missing or invalid settings: DATABASE_URL (required)."
        )

    monkeypatch.setattr(app.core.config, "get_settings", raise_invalid_settings_error)

    # Act
    exit_code = main(["seed_initial_data"])

    # Assert
    assert exit_code == 1
    assert capsys.readouterr().err == (
        "Cannot read the settings: "
        "Missing or invalid settings: DATABASE_URL (required).\n"
    )


def test_seed_initial_data_passes_url_and_seed_file_to_runner(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Arrange
    received_arguments = _install_recording_seed_runner(monkeypatch)
    seed_file_path = _write_seed_file(tmp_path, VALID_SEED_TEXT)

    # Act
    exit_code = main(["seed_initial_data", "--seed-file", str(seed_file_path)])

    # Assert: the runner gets the checked content of the given file.
    assert exit_code == RUNNER_EXIT_CODE
    assert received_arguments == [
        FAKE_DATABASE_URL,
        InitialData(
            authorities=[
                InitialAuthority(
                    seed_key="authority:invented-office",
                    display_name="Invented Office",
                    alternative_names=["Invented Office", "Invented"],
                    is_active=True,
                )
            ],
            trial_plan=InitialTrialPlan(
                display_name="Invented trial",
                trial_duration_days=14,
                transaction_limit=3,
                limit_scope=LimitScope.PER_AUTHORITY,
                chat_message_limit_per_letter=4,
                is_active=True,
            ),
            paid_plan=InitialPaidPlan(
                display_name="Invented plan",
                transaction_limit=7,
                limit_scope=LimitScope.TOTAL,
                chat_message_limit_per_letter=9,
                is_active=False,
                price_amount_cents=650,
                currency=Currency.EUR,
            ),
        ),
    ]


def test_seed_initial_data_returns_1_when_file_has_duplicate_names(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange: two other names that are equal when case is ignored.
    received_arguments = _install_recording_seed_runner(monkeypatch)
    seed_file_path = _write_seed_file(
        tmp_path,
        VALID_SEED_TEXT.replace('"Invented Office", "Invented"', '"A", "a"'),
    )

    # Act
    exit_code = main(["seed_initial_data", "--seed-file", str(seed_file_path)])

    # Assert: the place and the rule, no values; the runner never ran.
    assert exit_code == 1
    assert capsys.readouterr().err == (
        "The seed file breaks a rule: authorities.0.alternative_names: "
        "The other names repeat, case ignored.\n"
    )
    assert received_arguments == []


def test_seed_initial_data_names_the_whole_file_for_a_double_key(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange
    received_arguments = _install_recording_seed_runner(monkeypatch)
    second_entry = VALID_AUTHORITY_ENTRY.replace("Invented Office", "Second Office")
    seed_file_path = _write_seed_file(tmp_path, second_entry + VALID_SEED_TEXT)

    # Act
    exit_code = main(["seed_initial_data", "--seed-file", str(seed_file_path)])

    # Assert
    assert exit_code == 1
    assert capsys.readouterr().err == (
        "The seed file breaks a rule: whole file: Value error, "
        "The seed file has a seed key twice: ['authority:invented-office']\n"
    )
    assert received_arguments == []


def test_seed_initial_data_reads_a_text_next_to_the_seed_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Arrange
    received_arguments = _install_recording_seed_runner(monkeypatch)
    seed_file_path = _write_seed_file(
        tmp_path,
        VALID_SEED_TEXT
        + "[[text_blocks]]\n"
        + 'seed_key = "source:invented-office:text"\n'
        + 'authority = "authority:invented-office"\n'
        + 'title = "Invented text"\n'
        + 'text_file = "texts/invented.txt"\n',
    )
    write_seed_text(tmp_path)

    # Act
    exit_code = main(["seed_initial_data", "--seed-file", str(seed_file_path)])

    # Assert
    assert exit_code == RUNNER_EXIT_CODE
    _, initial_data = received_arguments
    assert isinstance(initial_data, InitialData)
    assert [text.text_content for text in initial_data.text_blocks] == [INVENTED_TEXT]


def test_seed_initial_data_returns_1_when_file_has_syntax_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange: the table header misses its closing brackets.
    received_arguments = _install_recording_seed_runner(monkeypatch)
    seed_file_path = _write_seed_file(tmp_path, "[[authorities\n")

    # Act
    exit_code = main(["seed_initial_data", "--seed-file", str(seed_file_path)])

    # Assert
    assert exit_code == 1
    assert capsys.readouterr().err.startswith("The seed file is not valid TOML: ")
    assert received_arguments == []


def test_seed_initial_data_returns_1_when_file_is_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange: a path without a file.
    received_arguments = _install_recording_seed_runner(monkeypatch)
    missing_file_path = tmp_path / "missing.toml"

    # Act
    exit_code = main(["seed_initial_data", "--seed-file", str(missing_file_path)])

    # Assert
    assert exit_code == 1
    assert capsys.readouterr().err == (
        f"Cannot read the seed file {missing_file_path}.\n"
    )
    assert received_arguments == []


@pytest.mark.parametrize(
    "seed_text",
    [
        pytest.param('unknown_key = "x"\n' + VALID_SEED_TEXT, id="top level"),
        pytest.param(
            VALID_AUTHORITY_ENTRY
            + 'alternative_name = ["Invented"]\n'
            + VALID_PLAN_SECTIONS,
            id="inside an entry",
        ),
        pytest.param(
            VALID_SEED_TEXT.replace("[paid_plan]", "trial_days = 14\n[paid_plan]"),
            id="inside the trial plan",
        ),
        pytest.param(VALID_SEED_TEXT + "price = 650\n", id="inside the paid plan"),
        # The free trial costs nothing, so its section knows no price.
        pytest.param(
            VALID_SEED_TEXT.replace(
                "[paid_plan]", "price_amount_cents = 650\n[paid_plan]"
            ),
            id="trial with a price",
        ),
    ],
)
def test_seed_initial_data_returns_1_when_file_has_unknown_key(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    seed_text: str,
) -> None:
    # Arrange: a typo must not be ignored (MEMORY D-210, Q13).
    received_arguments = _install_recording_seed_runner(monkeypatch)
    seed_file_path = _write_seed_file(tmp_path, seed_text)

    # Act
    exit_code = main(["seed_initial_data", "--seed-file", str(seed_file_path)])

    # Assert
    assert exit_code == 1
    assert "Extra inputs are not permitted" in capsys.readouterr().err
    assert received_arguments == []


def test_default_seed_file_holds_the_six_launch_authorities() -> None:
    # Arrange: the launch authorities of RAG §3.1, typed here as the oracle.
    # "Bürgergeld" is stored without the note in brackets (Q8).
    expected_authorities = [
        (
            "Techniker Krankenkasse (TK)",
            ["Techniker Krankenkasse", "TK", "Die Techniker"],
        ),
        (
            "Jobcenter",
            [
                "Jobcenter",
                "Grundsicherung für Arbeitsuchende",
                "SGB II",
                "Grundsicherungsgeld",
                "Bürgergeld",
            ],
        ),
        (
            "Agentur für Arbeit",
            [
                "Agentur für Arbeit",
                "Bundesagentur für Arbeit",
                "Arbeitsagentur",
                "Arbeitslosengeld",
                "SGB III",
            ],
        ),
        (
            "Wohngeldstelle",
            [
                "Wohngeldstelle",
                "Wohngeldbehörde",
                "Wohngeld",
                "Mietzuschuss",
                "Lastenzuschuss",
            ],
        ),
        (
            "Wohnungsamt",
            ["Wohnungsamt", "Amt für Wohnungswesen", "Wohnberechtigungsschein", "WBS"],
        ),
        (
            "Familienkasse",
            [
                "Familienkasse",
                "Familienkasse der Bundesagentur für Arbeit",
                "Kindergeld",
                "Kinderzuschlag",
            ],
        ),
    ]

    # Act and assert: the file exists first, so a wrong path fails here.
    assert DEFAULT_SEED_FILE_PATH.is_file()
    initial_data = load_initial_data(DEFAULT_SEED_FILE_PATH)
    assert [
        (authority.display_name, authority.alternative_names)
        for authority in initial_data.authorities
    ] == expected_authorities
    assert all(authority.is_active for authority in initial_data.authorities)
    assert all(authority.description is None for authority in initial_data.authorities)


def test_seed_initial_data_returns_1_and_inserts_nothing_for_long_name(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange: a `display_name` of 101 characters breaks the admin API rule.
    received_arguments = _install_recording_seed_runner(monkeypatch)
    seed_file_path = _write_seed_file(
        tmp_path,
        VALID_SEED_TEXT.replace("Invented Office", "A" * 101, 1),
    )

    # Act
    exit_code = main(["seed_initial_data", "--seed-file", str(seed_file_path)])

    # Assert: the runner never ran, so nothing is inserted.
    assert exit_code == 1
    assert capsys.readouterr().err.startswith(
        "The seed file breaks a rule: authorities.0.display_name: "
    )
    assert received_arguments == []
