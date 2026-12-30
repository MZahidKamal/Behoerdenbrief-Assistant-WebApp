"""Unit tests for the allow list in `app/core/error_report_event.py`."""

import ast
from enum import StrEnum
from types import TracebackType
from typing import Any
from uuid import UUID

import allure
import pytest

from app.core.date_and_time import convert_to_utc
from app.core.error_report_event import (
    APP_DIRECTORY,
    MAXIMUM_EXCEPTIONS,
    MAXIMUM_FRAMES,
    ErrorReport,
    ReportPlace,
    build_event,
)
from tests.support.error_reports import REPORT_TIME

pytestmark = [allure.feature("server")]

ERROR_REPORT_STORY = "SECURITY §15"

TEST_ID = "0123456789abcdef0123456789abcdef"


class _InventedCode(StrEnum):
    TIMEOUT = "timeout"


def _build(
    error: BaseException | None = None,
    *,
    place: ReportPlace | None = None,
    extra_fields: dict[str, object] | None = None,
) -> dict[str, Any]:
    return build_event(
        ErrorReport(
            happened_at=REPORT_TIME,
            level="error",
            place=place or ReportPlace(part="api"),
            error=error,
            extra_fields=extra_fields or {},
        ),
        event_id=TEST_ID,
        environment="test",
        release="",
    )


def _catch(raise_error: Any) -> BaseException:
    try:
        raise_error()
    except BaseException as error:
        return error
    raise AssertionError("no error was raised")


def _read_types(event: dict[str, Any]) -> list[str]:
    return [exception["type"] for exception in event["exception"]["values"]]


def test_event_has_only_fixed_fields_when_place_is_empty() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act
    event = _build()

    # Assert
    assert event == {
        "event_id": TEST_ID,
        "timestamp": "2026-12-30T12:00:00+00:00",
        "platform": "python",
        "level": "error",
        "environment": "test",
        "release": "",
        "tags": {"part": "api"},
    }


def test_event_names_task_and_id_when_error_is_in_worker() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act
    event = _build(
        place=ReportPlace(part="worker", task_name="app.read_letter", task_id=TEST_ID)
    )

    # Assert
    assert event["transaction"] == "app.read_letter"
    assert event["tags"] == {
        "part": "worker",
        "task_name": "app.read_letter",
        "task_id": TEST_ID,
    }


@pytest.mark.parametrize(
    "place",
    [
        pytest.param(ReportPlace(part="api", http_method="marker"), id="method"),
        pytest.param(ReportPlace(part="api", request_id="marker 1"), id="request-id"),
        pytest.param(ReportPlace(part="api", task_id="a@marker.test"), id="task-id"),
        pytest.param(ReportPlace(part="api", task_name="marker x"), id="task-name"),
        pytest.param(ReportPlace(part="api", user_id="a@marker.test"), id="user-id"),
    ],
)
def test_event_leaves_out_value_when_its_form_is_wrong(place: ReportPlace) -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act
    event = _build(place=place)

    # Assert
    assert event["tags"] == {"part": "api"}
    assert "marker" not in str(event)


def test_event_keeps_extra_field_only_when_name_and_form_are_allowed() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act
    event = _build(
        extra_fields={
            "error_type": "TimeoutError",
            "error_code": _InventedCode.TIMEOUT,
            "attempt": 3,
            "token_counts_complete": False,
            # An allowed name, but the value is a text, an object or an address.
            "tool_name": "a sentence of a client",
            "failure": ValueError("marker"),
            "provider_name": "user@example.test",
            # Names that are not on the list.
            "row_id": UUID(TEST_ID),
            "storage_path": "user/letter.pdf",
            "letter_id": "short-name",
        }
    )

    # Assert
    assert event["extra"] == {
        "error_type": "TimeoutError",
        "error_code": "timeout",
        "attempt": 3,
        "token_counts_complete": False,
    }


def test_exceptions_have_no_text_when_error_has_cause() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    def fail() -> None:
        try:
            raise ValueError("marker-cause")
        except ValueError as cause:
            raise LookupError("marker-error") from cause

    # Act
    event = _build(_catch(fail))

    # Assert: the cause is first, as Sentry expects it.
    assert _read_types(event) == ["ValueError", "LookupError"]
    for exception in event["exception"]["values"]:
        assert exception.keys() == {"type", "module", "stacktrace"}
        assert "marker" not in str(exception)


def test_exceptions_include_context_and_group_members() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    def fail() -> None:
        try:
            raise ValueError
        finally:
            raise ExceptionGroup("marker-group", [KeyError("marker"), OSError()])

    # Act
    event = _build(_catch(fail))

    # Assert
    assert _read_types(event) == ["ValueError", "OSError", "KeyError", "ExceptionGroup"]
    assert "marker" not in str(event)


def test_exceptions_leave_out_hidden_context() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    def fail() -> None:
        try:
            raise ValueError
        except ValueError:
            raise LookupError from None

    # Act and assert
    assert _read_types(_build(_catch(fail))) == ["LookupError"]


def test_exceptions_end_when_errors_point_at_each_other() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    first_error, second_error = ValueError(), LookupError()
    first_error.__cause__, second_error.__cause__ = second_error, first_error

    # Act and assert: errors that were never raised have no frames.
    assert _build(first_error)["exception"]["values"] == [
        {"type": "LookupError", "module": "builtins"},
        {"type": "ValueError", "module": "builtins"},
    ]


def test_exceptions_and_frames_are_limited_when_there_are_many() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange
    def call_itself(depth: int) -> None:
        if depth == 0:
            raise ExceptionGroup("many", [ValueError() for _ in range(30)])
        call_itself(depth - 1)

    # Act
    event = _build(_catch(lambda: call_itself(100)))

    # Assert: the last error and the newest frames stay.
    exceptions = event["exception"]["values"]
    assert len(exceptions) == MAXIMUM_EXCEPTIONS
    assert exceptions[-1]["type"] == "ExceptionGroup"
    assert len(exceptions[-1]["stacktrace"]["frames"]) == MAXIMUM_FRAMES


def test_frame_has_source_lines_only_when_code_is_ours() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Act: a function of the app refuses a time without a time zone.
    time_without_zone = REPORT_TIME.replace(tzinfo=None)
    event = _build(_catch(lambda: convert_to_utc(time_without_zone)))

    # Assert
    frames = event["exception"]["values"][0]["stacktrace"]["frames"]
    foreign_frame, own_frame = frames[0], frames[-1]
    assert foreign_frame.keys() == {"filename", "function", "lineno", "in_app"}
    assert foreign_frame["filename"] == "tests"
    assert foreign_frame["in_app"] is False
    assert own_frame["filename"] == "app/core/date_and_time.py"
    assert own_frame["in_app"] is True
    source_text = (APP_DIRECTORY / "core/date_and_time.py").read_text("utf-8")
    source_line = source_text.split("\n")[own_frame["lineno"] - 1]
    assert own_frame["context_line"] == source_line
    assert len(own_frame["pre_context"]) == 3
    assert len(own_frame["post_context"]) <= 3
    assert "vars" not in own_frame


def test_frame_has_no_path_when_module_or_line_is_unknown() -> None:
    allure.dynamic.story(ERROR_REPORT_STORY)

    # Arrange: code without a module name, and a line after the end of a file.
    def run_failing_code(file_path: str) -> None:
        code = compile("1 / 0", file_path, "exec")
        exec(code, {"__name__": None})  # noqa: S102  (fixed text of this test)

    nameless_error = _catch(lambda: run_failing_code("/marker/path.py"))
    own_file = str(APP_DIRECTORY / "core/date_and_time.py")
    own_error = _catch(lambda: run_failing_code(own_file))
    last_step = own_error.__traceback__
    assert last_step is not None
    while last_step.tb_next is not None:
        last_step = last_step.tb_next
    own_error.__traceback__ = TracebackType(None, last_step.tb_frame, 0, 100_000)

    # Act
    nameless_event, own_event = _build(nameless_error), _build(own_error)

    # Assert
    nameless_frames = nameless_event["exception"]["values"][0]["stacktrace"]["frames"]
    assert nameless_frames[-1]["filename"] == "unknown"
    assert "marker" not in str(nameless_event)
    [own_frame] = own_event["exception"]["values"][0]["stacktrace"]["frames"]
    assert "context_line" not in own_frame


def test_own_error_lines_have_fixed_message() -> None:
    allure.dynamic.story("RULES §8")

    # Arrange: the message of these lines leaves the server, so it must be a
    # text in the code. An f-string or a variable could hold a private value.
    # `_log_problem` gets its message from its callers, which the next test reads.
    allowed_variables = {("key_rotation/files.py", "message")}
    wrong_lines = []

    # Act
    for file_path in APP_DIRECTORY.rglob("*.py"):
        file_name = file_path.relative_to(APP_DIRECTORY).as_posix()
        for node in ast.walk(ast.parse(file_path.read_text("utf-8"))):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "logger"
                and node.func.attr in {"error", "exception", "critical", "log"}
            ):
                continue
            message = node.args[1 if node.func.attr == "log" else 0]
            if isinstance(message, ast.Constant):
                continue
            variable_name = message.id if isinstance(message, ast.Name) else None
            if (file_name, variable_name) not in allowed_variables:
                wrong_lines.append(f"{file_name}:{node.lineno}")

    # Assert
    assert wrong_lines == []


def test_callers_of_log_helper_pass_fixed_message() -> None:
    allure.dynamic.story("RULES §8")

    # Arrange: this helper writes the message of its caller into an `ERROR` line.
    file_path = APP_DIRECTORY / "key_rotation/files.py"

    # Act
    messages = [
        node.args[0]
        for node in ast.walk(ast.parse(file_path.read_text("utf-8")))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_log_problem"
    ]

    # Assert
    assert len(messages) == 2
    for message in messages:
        assert isinstance(message, ast.Constant), ast.unparse(message)
        assert isinstance(message.value, str)
