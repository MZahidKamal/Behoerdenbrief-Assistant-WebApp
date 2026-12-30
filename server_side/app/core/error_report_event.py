"""Build the error report that leaves our server, from allowed fields only.

The report goes to Sentry, an outside service. So this module is an allow list:
it builds a new report and puts in only what is named here. It never takes a
ready event and removes parts of it, because the next version of the Sentry
package could add a new field that nobody removes (SECURITY §15).

Never in a report: the text of an error, local variables, the real path, the
query, headers, a body, the arguments of a log line or of a task, and SQL.
"""

import linecache
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from types import FrameType, TracebackType
from typing import Literal

# Our own code. Its source lines may be in a report, because the repository is
# public (MEMORY D-051).
APP_DIRECTORY = Path(__file__).resolve().parents[1]

# The lines before and after the line of a frame, only for our own code.
SOURCE_CONTEXT_LINES = 3

# An error that calls itself has about 1,000 frames, and a group can hold many
# errors. The newest frames show the place.
MAXIMUM_FRAMES = 50
MAXIMUM_EXCEPTIONS = 10

# The extra fields of our own log lines that a report may hold. All of them are
# names, codes and counts of our own code. Never add an id of a row, a path or
# a text: `storage_path`, for example, holds the id of a user.
ALLOWED_EXTRA_FIELDS = frozenset(
    {
        "attempt",
        "caller_type",
        "column_name",
        "duration_milliseconds",
        "error_code",
        "error_type",
        "failure",
        "model_calls",
        "model_name",
        "operation_type",
        "problem",
        "prompt_step",
        "provider_name",
        "table_name",
        "task_name",
        "token_counts_complete",
        "tool_name",
        "tool_round_number",
        "work_kind",
    }
)

# A second check of each text value: only the form of a name or a code. So a
# sentence or an email address never gets out through an allowed field.
_NAME_PATTERN = re.compile(r"[A-Za-z0-9_.:<>\-]{1,200}")

# Ids are random and have only these characters.
_ID_PATTERN = re.compile(r"[0-9a-fA-F\-]{32,36}")

# The client can send any text as method, so only the known ones are used.
_HTTP_METHODS = frozenset(
    {"DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT", "TRACE"}
)

UNKNOWN_NAME = "unknown"

type ReportPart = Literal["api", "worker"]
type ReportLevel = Literal["error", "fatal"]


@dataclass(frozen=True, kw_only=True)
class ReportPlace:
    """Where in the app an error happened.

    Attributes:
        part: The process: the API or the worker.
        http_method: The method of the request, only in the API.
        route_template: The route as it is written in the code, for example
            `/api/v1/letters/{letter_id}`. Never the real path.
        task_name: The name of the task, only in the worker.
        task_id: The random id of the task, only in the worker.
        request_id: Our random id of the request, only in the API.
        user_id: The account id of the logged-in user.
    """

    part: ReportPart
    http_method: str | None = None
    route_template: str | None = None
    task_name: str | None = None
    task_id: str | None = None
    request_id: str | None = None
    user_id: str | None = None


@dataclass(frozen=True, kw_only=True)
class ErrorReport:
    """One error, before the allowed parts are taken out of it.

    Attributes:
        happened_at: When the error happened.
        level: `fatal` only for a log line of level `CRITICAL`.
        place: Where in the app it happened.
        error: The exception, or `None` for a log line without one.
        message: The fixed text of our own log line, without its arguments.
        extra_fields: The extra fields of the log line, not filtered yet.
    """

    happened_at: datetime
    level: ReportLevel
    place: ReportPlace
    error: BaseException | None = None
    message: str | None = None
    extra_fields: Mapping[str, object] = field(default_factory=dict)


def build_event(
    report: ErrorReport, *, event_id: str, environment: str, release: str
) -> dict[str, object]:
    """Build the event for Sentry. It has only the fields of this function.

    Args:
        report: The error.
        event_id: The random id of the new event.
        environment: `APP_ENV`.
        release: The short id of the running commit, or an empty text.

    Returns:
        A new event in the format of Sentry.
    """
    event: dict[str, object] = {
        "event_id": event_id,
        "timestamp": report.happened_at.isoformat(),
        "platform": "python",
        "level": report.level,
        "environment": environment,
        "release": release,
        "tags": _build_tags(report.place),
    }

    # The title of the report in Sentry: the route or the task.
    title = _build_title(report.place)
    if title is not None:
        event["transaction"] = title

    # Only the account id, never an email or a name (MEMORY D-302).
    user_id = _keep_id(report.place.user_id)
    if user_id is not None:
        event["user"] = {"id": user_id}

    if report.message is not None:
        event["logentry"] = {"message": report.message}
    extra_fields = _filter_extra_fields(report.extra_fields)
    if extra_fields:
        event["extra"] = extra_fields

    # Sentry wants the first cause at the start and the last error at the end.
    if report.error is not None:
        errors = list_errors_of_chain(report.error)[:MAXIMUM_EXCEPTIONS]
        event["exception"] = {
            "values": [_describe_exception(error) for error in reversed(errors)]
        }
    return event


def list_errors_of_chain(error: BaseException) -> list[BaseException]:
    """List an error, the errors behind it and the errors inside a group.

    It follows the same links as the traceback of Python: a cause, or else the
    error before it, when it is not hidden with `from None`.

    Args:
        error: The last error.

    Returns:
        The error itself first, then the older ones, each only once.
    """
    errors: list[BaseException] = []
    seen_ids: set[int] = set()
    open_errors: list[BaseException | None] = [error]
    while open_errors:
        current_error = open_errors.pop(0)
        if current_error is None or id(current_error) in seen_ids:
            continue
        seen_ids.add(id(current_error))
        errors.append(current_error)
        if isinstance(current_error, BaseExceptionGroup):
            open_errors += current_error.exceptions
        if current_error.__cause__ is not None:
            open_errors.append(current_error.__cause__)
        elif not current_error.__suppress_context__:
            open_errors.append(current_error.__context__)
    return errors


def list_traceback_steps(error: BaseException) -> list[TracebackType]:
    """List the steps of the traceback of an error.

    Args:
        error: The error.

    Returns:
        The steps, the place where the error was raised at the end. Empty when
        the error was never raised.
    """
    steps = []
    step = error.__traceback__
    while step is not None:
        steps.append(step)
        step = step.tb_next
    return steps


def find_own_file_name(file_path: str) -> str | None:
    """Find the name of one of our files, relative to the project.

    Args:
        file_path: The full path of a source file.

    Returns:
        For example `app/core/database.py`, or `None` for foreign code.
    """
    try:
        relative_path = Path(file_path).relative_to(APP_DIRECTORY)
    except ValueError:
        return None
    return f"{APP_DIRECTORY.name}/{relative_path.as_posix()}"


def _build_tags(place: ReportPlace) -> dict[str, str]:
    tags: dict[str, str | None] = {
        "part": place.part,
        "http_method": _keep_http_method(place.http_method),
        "route": place.route_template,
        "task_name": _keep_name(place.task_name),
        "task_id": _keep_id(place.task_id),
        "request_id": _keep_id(place.request_id),
    }
    return {name: value for name, value in tags.items() if value is not None}


def _build_title(place: ReportPlace) -> str | None:
    if place.route_template is not None:
        method = _keep_http_method(place.http_method) or UNKNOWN_NAME
        return f"{method} {place.route_template}"
    return _keep_name(place.task_name)


def _describe_exception(error: BaseException) -> dict[str, object]:
    # The text of the error (`value`) is left out on purpose: it can hold a
    # value of a row, of a request or of a letter.
    error_class = type(error)
    description: dict[str, object] = {
        "type": _keep_name(error_class.__qualname__) or UNKNOWN_NAME,
        "module": _keep_name(error_class.__module__) or UNKNOWN_NAME,
    }
    frames = [
        _describe_frame(step.tb_frame, step.tb_lineno)
        for step in list_traceback_steps(error)[-MAXIMUM_FRAMES:]
    ]
    if frames:
        description["stacktrace"] = {"frames": frames}
    return description


def _describe_frame(frame: FrameType, line_number: int) -> dict[str, object]:
    # Only the name of the code is read here, never `frame.f_locals`.
    own_file_name = find_own_file_name(frame.f_code.co_filename)
    description: dict[str, object] = {
        "filename": own_file_name or _find_package_name(frame),
        "function": _keep_name(frame.f_code.co_qualname) or UNKNOWN_NAME,
        "lineno": line_number,
        "in_app": own_file_name is not None,
    }
    if own_file_name is not None:
        description |= _read_source_lines(frame.f_code.co_filename, line_number)
    return description


def _find_package_name(frame: FrameType) -> str:
    # The path of a foreign file shows the folders of the server, so only the
    # name of its package is used.
    module_name = frame.f_globals.get("__name__")
    if not isinstance(module_name, str):
        return UNKNOWN_NAME
    return _keep_name(module_name.partition(".")[0]) or UNKNOWN_NAME


def _read_source_lines(file_path: str, line_number: int) -> dict[str, object]:
    lines = [line.rstrip("\n") for line in linecache.getlines(file_path)]
    position = line_number - 1
    if not 0 <= position < len(lines):
        return {}
    return {
        "pre_context": lines[max(0, position - SOURCE_CONTEXT_LINES) : position],
        "context_line": lines[position],
        "post_context": lines[position + 1 : position + 1 + SOURCE_CONTEXT_LINES],
    }


def _filter_extra_fields(extra_fields: Mapping[str, object]) -> dict[str, object]:
    allowed_fields: dict[str, object] = {}
    for name in sorted(ALLOWED_EXTRA_FIELDS & extra_fields.keys()):
        value = extra_fields[name]
        # An enum of ours stands for its value, for example an error code.
        if isinstance(value, Enum):
            value = value.value
        if isinstance(value, bool | int | float):
            allowed_fields[name] = value
        elif isinstance(value, str) and _keep_name(value) is not None:
            allowed_fields[name] = str(value)
    return allowed_fields


def _keep_name(text: str | None) -> str | None:
    if text is None or _NAME_PATTERN.fullmatch(text) is None:
        return None
    return text


def _keep_id(text: str | None) -> str | None:
    if text is None or _ID_PATTERN.fullmatch(text) is None:
        return None
    return text


def _keep_http_method(method: str | None) -> str | None:
    return method if method in _HTTP_METHODS else None
