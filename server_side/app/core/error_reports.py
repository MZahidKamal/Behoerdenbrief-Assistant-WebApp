"""Decide which errors become a report, and send each error only once.

A report is made for an unexpected error of a request (500), for a task that
failed after its last try, and for our own log lines of level `ERROR` and higher
(SECURITY §15). What a report holds is decided in `app/core/error_report_event.py`.

Without `SENTRY_DSN` nothing here is started: no thread, no log handler and no
connection. Then every function of this module does nothing.
"""

import asyncio
import logging
import sys
import threading
from collections import deque
from collections.abc import MutableMapping
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

from fastapi.exceptions import RequestValidationError
from fastapi.routing import iter_route_contexts
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import Settings
from app.core.date_and_time import Clock
from app.core.error_report_event import (
    UNKNOWN_NAME,
    ErrorReport,
    ReportPart,
    ReportPlace,
    find_own_file_name,
    list_errors_of_chain,
    list_traceback_steps,
)
from app.core.error_report_limit import ErrorReportLimit, ReportKind
from app.core.exceptions import AppException
from app.core.logging import current_request_id

if TYPE_CHECKING:
    from sentry_sdk.transport import Transport

    from app.core.sentry import SentrySender

logger = logging.getLogger(__name__)

# The parent of all our own loggers. Lines of other libraries are not reported.
OWN_LOGGER_NAME = "app"

# How long the end of the process may wait for the last reports. The whole stop
# may take at most 2 seconds longer, so there is space for the rest of the work.
STOP_TIMEOUT_SECONDS = 1.0

# How often one log line gives the number of reports that were left out.
LEFT_OUT_LOG_INTERVAL = timedelta(minutes=1)

# The first characters of the commit id, as Git and GitHub show them.
SHORT_COMMIT_LENGTH = 7

# Errors that belong to the normal work of the app. They are no failure.
EXPECTED_ERROR_TYPES = (
    AppException,
    StarletteHTTPException,
    RequestValidationError,
    ClientDisconnect,
    asyncio.CancelledError,
)

# The name of the mark on an error that already has its report.
_REPORTED_MARK = "_has_error_report"

# How many places of reported log lines are kept, to find the error that the
# same function raises directly after its log line.
_REMEMBERED_LOG_LINES = 100

# The most lines from the start of a log call to the `raise` directly after it.
# A call with several extra fields has about 7 lines, and `generate_answer` of the
# AI client needs 9.
_LINES_FROM_LOG_TO_RAISE = 9


@dataclass(kw_only=True)
class _CurrentWork:
    """The request or the task that is running now.

    It can be changed. So a value that a dependency or another thread adds is
    seen everywhere in the same request, also when the context was copied.
    """

    scope: MutableMapping[str, Any] | None = None
    task_name: str | None = None
    task_id: str | None = None
    user_id: str | None = None


@dataclass(frozen=True)
class _LogLinePlace:
    """Where a log line with its own report was written."""

    work: _CurrentWork
    file_path: str
    function_name: str
    line_number: int


_current_work: ContextVar[_CurrentWork | None] = ContextVar(
    "current_work_for_error_reports", default=None
)


class ErrorReporter:
    """Make reports for one process and hand them to the sender."""

    def __init__(self, *, part: ReportPart, clock: Clock, sender: SentrySender) -> None:
        """Start with an empty limit.

        Args:
            part: The process: the API or the worker.
            clock: The clock of the app.
            sender: Sends the reports in its own thread.
        """
        self._part: ReportPart = part
        self._clock = clock
        self._sender = sender
        self._limit = ErrorReportLimit(clock)
        self._log_lines: deque[_LogLinePlace] = deque(maxlen=_REMEMBERED_LOG_LINES)
        self._timer_lock = threading.Lock()
        self._left_out_timer: threading.Timer | None = None

    def report_error(self, error: BaseException) -> None:
        """Report an unexpected error, unless it already has a report.

        Args:
            error: The error that no code has handled.
        """
        if (
            _is_expected(error)
            or _has_report(error)
            or self._was_logged_before_raise(error)
        ):
            return
        _mark_as_reported(error)
        self._send(
            ErrorReport(
                happened_at=self._clock.now(),
                level="error",
                place=self._build_place(),
                error=error,
            ),
            kind=_find_kind(error),
        )

    def report_log_line(self, record: logging.LogRecord) -> None:
        """Report one of our own log lines of level `ERROR` or higher.

        Args:
            record: The log line. Its arguments are never read.
        """
        named_error = record.exc_info[1] if record.exc_info else None
        if named_error is not None and _is_expected(named_error):
            return
        # The error was logged where it was raised, and here once more. An error
        # with an older one behind it comes from that one, not from a log line.
        if (
            named_error is not None
            and len(_list_related_errors(named_error)) == 1
            and self._was_logged_before_raise(named_error)
        ):
            return

        # A line in an `except` block belongs to the error that is handled
        # there, also when the line does not name it.
        error = named_error or sys.exception()
        if error is not None and _is_expected(error):
            error = None
        if error is not None:
            if _has_report(error):
                return
            _mark_as_reported(error)

        work = _current_work.get()
        if work is not None:
            self._log_lines.append(
                _LogLinePlace(work, record.pathname, record.funcName, record.lineno)
            )
        self._send(
            ErrorReport(
                happened_at=self._clock.now(),
                level="fatal" if record.levelno >= logging.CRITICAL else "error",
                place=self._build_place(),
                error=error,
                # `msg` is the fixed text of the code. `getMessage()` would put
                # the arguments into it.
                message=record.msg if isinstance(record.msg, str) else UNKNOWN_NAME,
                extra_fields=vars(record),
            ),
            kind=(
                _find_kind(error)
                if error is not None
                else ("log line", f"{record.pathname}:{record.lineno}")
            ),
        )

    def log_left_out_reports(self) -> None:
        """Write one log line with the number of reports that were left out."""
        with self._timer_lock:
            self._left_out_timer = None
        left_out_count = self._limit.take_left_out_count()
        if left_out_count > 0:
            logger.warning(
                "Error reports were left out because of the limit",
                extra={"left_out_count": left_out_count},
            )

    def stop(self) -> None:
        """Send the waiting reports for a short time, then stop the sender."""
        with self._timer_lock:
            if self._left_out_timer is not None:
                self._left_out_timer.cancel()
        self.log_left_out_reports()
        self._sender.close(STOP_TIMEOUT_SECONDS)

    def _send(self, report: ErrorReport, *, kind: ReportKind) -> None:
        if self._limit.take_place(kind):
            self._sender.send(report)
        else:
            self._start_left_out_timer()

    def _start_left_out_timer(self) -> None:
        # The first report that is left out starts the minute. So the line also
        # comes when no other error follows.
        with self._timer_lock:
            if self._left_out_timer is not None:
                return
            self._left_out_timer = threading.Timer(
                LEFT_OUT_LOG_INTERVAL.total_seconds(), self.log_left_out_reports
            )
            # A daemon thread never holds up the end of the process.
            self._left_out_timer.daemon = True
            self._left_out_timer.start()

    def _build_place(self) -> ReportPlace:
        work = _current_work.get() or _CurrentWork()
        if work.scope is None:
            return ReportPlace(
                part=self._part,
                task_name=work.task_name,
                task_id=work.task_id,
                user_id=work.user_id,
            )
        return ReportPlace(
            part=self._part,
            http_method=work.scope["method"],
            route_template=_find_route_template(work.scope),
            request_id=current_request_id.get(),
            user_id=work.user_id,
        )

    def _was_logged_before_raise(self, error: BaseException) -> bool:
        # Some functions write an `ERROR` line and directly after it raise a new
        # error. Both are one failure. An error further down is another one.
        work = _current_work.get()
        raised_at = [
            (step.tb_frame.f_code, step.tb_lineno)
            for chained_error in list_errors_of_chain(error)
            for step in list_traceback_steps(chained_error)[-1:]
        ]
        return any(
            log_line.work is work
            and log_line.file_path == code.co_filename
            and log_line.function_name == code.co_name
            and 0 < line_number - log_line.line_number <= _LINES_FROM_LOG_TO_RAISE
            for log_line in list(self._log_lines)
            for code, line_number in raised_at
        )


class _ErrorReportLogHandler(logging.Handler):
    """Hand our own log lines of level `ERROR` and higher to the reporter."""

    def __init__(self, reporter: ErrorReporter) -> None:
        super().__init__(level=logging.ERROR)
        self._reporter = reporter

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._reporter.report_log_line(record)
        except Exception as error:
            _log_failed_report(error)


@dataclass(frozen=True)
class _RunningReports:
    reporter: ErrorReporter
    log_handler: _ErrorReportLogHandler


# The reporter of this process, or `None` while the reports are off.
_running_reports: _RunningReports | None = None


class ErrorReportMiddleware:
    """Report the unexpected errors of the requests.

    It must be the outermost middleware. Then it also sees an error in another
    middleware. Errors with an answer of their own (`AppException`, validation)
    are handled further inside and never arrive here.
    """

    def __init__(self, app: ASGIApp) -> None:
        """Wrap the next part of the app.

        Args:
            app: The next middleware or the router.
        """
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Run the request, and report the error that ends it.

        Args:
            scope: The data of the request.
            receive: Reads the body.
            send: Sends the answer.
        """
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        token = _current_work.set(_CurrentWork(scope=scope))
        try:
            await self._app(scope, receive, send)
        except Exception as error:
            report_unexpected_error(error)
            # The answer 500 is still made by the error handler outside.
            raise
        finally:
            _current_work.reset(token)


def start_error_reports(
    settings: Settings,
    *,
    part: ReportPart,
    clock: Clock,
    transport: Transport | None = None,
) -> None:
    """Start the error reports of this process, when a DSN is set.

    Args:
        settings: The settings of the app.
        part: The process: the API or the worker.
        clock: The clock of the app.
        transport: Only for tests: it keeps the reports in memory.
    """
    global _running_reports
    stop_error_reports()
    if settings.sentry_dsn is None:
        return

    # Imported here, so a process without a DSN never loads the package.
    from app.core.sentry import SentrySender

    sender = SentrySender(
        settings.sentry_dsn.get_secret_value(),
        environment=settings.app_env,
        release=(settings.render_git_commit or "")[:SHORT_COMMIT_LENGTH],
        transport=transport,
    )
    reporter = ErrorReporter(part=part, clock=clock, sender=sender)
    log_handler = _ErrorReportLogHandler(reporter)
    logging.getLogger(OWN_LOGGER_NAME).addHandler(log_handler)
    _running_reports = _RunningReports(reporter, log_handler)


def stop_error_reports() -> None:
    """Stop the error reports. It waits at most `STOP_TIMEOUT_SECONDS`."""
    global _running_reports
    running_reports = _running_reports
    if running_reports is None:
        return
    _running_reports = None
    logging.getLogger(OWN_LOGGER_NAME).removeHandler(running_reports.log_handler)
    try:
        running_reports.reporter.stop()
    except Exception as error:
        _log_failed_report(error)


def warn_when_error_reports_are_off(settings: Settings) -> None:
    """Write one log line when production runs without error reports.

    Args:
        settings: The settings of the app.
    """
    if settings.app_env == "production" and settings.sentry_dsn is None:
        logger.warning("Error reports are off, because SENTRY_DSN is not set")


def report_unexpected_error(error: BaseException) -> None:
    """Report an error of a request or a task. It never raises an error itself.

    Args:
        error: The error that no code has handled.
    """
    if _running_reports is None:
        return
    try:
        _running_reports.reporter.report_error(error)
    except Exception as report_error:
        _log_failed_report(report_error)


def remember_current_user(user_id: UUID) -> None:
    """Remember who is logged in, for a report of the running request.

    Args:
        user_id: The account id. It is the only personal value of a report.
    """
    work = _current_work.get()
    if work is not None:
        work.user_id = str(user_id)


def remember_current_task(task_name: str, task_id: str) -> None:
    """Remember the running task, for a report of the worker.

    Args:
        task_name: The name of the task.
        task_id: Its random id.
    """
    _current_work.set(_CurrentWork(task_name=task_name, task_id=task_id))


def forget_current_task() -> None:
    """Forget the task, so a later log line does not name it."""
    _current_work.set(None)


def _is_expected(error: BaseException) -> bool:
    if isinstance(error, BaseExceptionGroup):
        return all(_is_expected(inner_error) for inner_error in error.exceptions)
    return isinstance(error, EXPECTED_ERROR_TYPES)


def _list_related_errors(error: BaseException) -> list[BaseException]:
    # Unlike a report, this also follows an error that `from None` hides. It
    # may have its report already.
    related_errors: list[BaseException] = []
    open_errors: list[BaseException | None] = [error]
    while open_errors:
        current_error = open_errors.pop()
        if current_error is None or any(
            current_error is known_error for known_error in related_errors
        ):
            continue
        related_errors.append(current_error)
        open_errors += [current_error.__cause__, current_error.__context__]
        if isinstance(current_error, BaseExceptionGroup):
            open_errors += current_error.exceptions
    return related_errors


def _has_report(error: BaseException) -> bool:
    return any(
        getattr(related_error, _REPORTED_MARK, False)
        for related_error in _list_related_errors(error)
    )


def _mark_as_reported(error: BaseException) -> None:
    # `object.__setattr__` also works for an error that is a frozen dataclass.
    object.__setattr__(error, _REPORTED_MARK, True)


def _find_kind(error: BaseException) -> ReportKind:
    error_type = f"{type(error).__module__}.{type(error).__qualname__}"
    steps = list_traceback_steps(error)
    if not steps:
        return (error_type, UNKNOWN_NAME)
    # The last line of our own code says more than a line deep in a library.
    own_steps = [
        step for step in steps if find_own_file_name(step.tb_frame.f_code.co_filename)
    ]
    step = (own_steps or steps)[-1]
    return (error_type, f"{step.tb_frame.f_code.co_filename}:{step.tb_lineno}")


def _find_route_template(scope: MutableMapping[str, Any]) -> str | None:
    # The router writes the function of the route into the scope. The path in
    # `scope["route"]` can miss its prefix, so the full one is looked up. An
    # error in a middleware comes before the router, so it has no route.
    if "endpoint" not in scope:
        return None
    return next(
        (
            route_context.path
            for route_context in iter_route_contexts(scope["app"].routes)
            if getattr(route_context, "endpoint", None) is scope["endpoint"]
        ),
        None,
    )


def _log_failed_report(error: Exception) -> None:
    # Only the type: the text of the error could hold personal data.
    logger.warning(
        "An error report could not be made",
        extra={"error_type": type(error).__name__},
    )
