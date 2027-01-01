"""Set up structured logging that never writes personal data.

In production every log line is one JSON object, so a log tool can search it.
Locally every line is readable text. Both formats have the time (UTC), the
level, the logger name, the message and the extra fields (RULES §8).

A middleware gives every request its own request id. A log filter adds this
id to every line that is written during the request, so we can find all lines
of one request (RULES §8). In the worker, each line of a task has the task id
in the same way. Another filter hides the token in download paths in the
access log (SECURITY §15).

After a database error, the formatters also hide the texts in which Postgres
repeats the values of a row. Apart from that, this module does not check the
messages themselves. The code that writes a log line must never pass personal
data, letter content, tokens or keys.
"""

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import TextIO
from urllib.parse import unquote_plus
from uuid import uuid4

import asyncpg  # type: ignore[import-untyped]  # the package has no types
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import Settings
from app.core.download_path import mask_download_token

# Our handler on the root logger has this name. So `configure_logging` can find
# and replace only its own handler, never the handlers of other tools.
APP_LOG_HANDLER_NAME = "app_log_handler"

# Uvicorn writes start-up lines and one access line per request with these
# loggers. Their lines should look like all our other lines.
UVICORN_LOGGER_NAMES = ("uvicorn", "uvicorn.error", "uvicorn.access")

# httpx writes one INFO line with the full address of every request. A storage
# path and an admin call to Supabase Auth hold a user id (MEMORY D-212).
HTTPX_LOGGER_NAME = "httpx"

# httpcore is the layer under httpx. At DEBUG it writes the IP address of every
# connection and all headers of the answers (MEMORY D-221).
HTTPCORE_LOGGER_NAME = "httpcore"

# pypdf writes a warning for every small mistake in a PDF, and the warning can
# repeat values of the file, so text of a letter (SECURITY §15).
PYPDF_LOGGER_NAME = "pypdf"

# The library that finds the files in an upload form. Its warnings about a
# broken form can repeat bytes of the request, so of a letter (SECURITY §15).
FORM_PARSER_LOGGER_NAME = "python_multipart"

# The packages of Google. Their lines can hold the project id, the address of
# the service account and parts of a request or an answer, so of a letter
# (SECURITY §13, §15). Our providers say in their own words what went wrong.
GOOGLE_LOGGER_NAMES = ("google", "google_genai")

# The HTTP packages under them. At INFO and DEBUG they write the full address of
# a request, and the project id is a part of it.
GOOGLE_HTTP_LOGGER_NAMES = ("httpx2", "httpcore2", "urllib3")

# The MCP SDK. Its lines can hold a broken message of a client as it came, and
# a traceback with the values of a call, so a search query (SECURITY §15). Our
# MCP server writes a line of its own for every unexpected error.
MCP_LOGGER_NAME = "mcp"

# The package of Stripe. At INFO it writes the text of every error and at DEBUG
# whole answers, so an email address and the link to a payment page (SECURITY
# §14). Our adapter writes a line of its own.
STRIPE_LOGGER_NAME = "stripe"

# Query parameters whose values no access line may show: the key of a letter
# upload in `GET /letters` (SECURITY §12), and the search text of an admin in
# `GET /admin/users`, which can be an email address (SECURITY §15).
MASKED_QUERY_PARAMETERS = frozenset({"upload_key", "search"})

# Paths whose whole query no access line may show. The MCP server reads no
# query, but a partner could put its access token there by mistake.
PATHS_WITH_HIDDEN_QUERY = frozenset({"/mcp", "/mcp/"})

# The id of the request that is running now, or None outside a request.
# A context variable is like a global variable, but each request has its own
# value. So two requests at the same time never see each other's id.
current_request_id: ContextVar[str | None] = ContextVar(
    "current_request_id", default=None
)

# The id of the Celery task that is running now, or None outside a task. The
# worker sets it (`app/worker/worker_logging.py`). `run_async` runs the service
# on another thread, but the value goes with it.
current_task_id: ContextVar[str | None] = ContextVar("current_task_id", default=None)

# This text stands in place of a database text that can hold values of a row.
HIDDEN_DATABASE_VALUES = "[hidden: may contain values]"

# Every log record has these attributes; anything else came from `extra=`.
# Uvicorn also adds `color_message` (the message with terminal colours),
# which is only noise in our logs, so we skip it too.
_NOT_EXTRA_FIELDS = frozenset(vars(logging.makeLogRecord({}))) | {
    "message",
    "asctime",
    "color_message",
}


def _get_extra_fields(record: logging.LogRecord) -> dict[str, object]:
    return {
        field_name: value
        for field_name, value in vars(record).items()
        if field_name not in _NOT_EXTRA_FIELDS
    }


def _get_utc_time(record: logging.LogRecord) -> datetime:
    return datetime.fromtimestamp(record.created, tz=UTC)


def _get_texts_with_database_values(error: BaseException) -> set[str]:
    # The database repeats the values of a row in the `detail` of its error,
    # for example "Key (email)=(...) already exists". A `DataError` (a value of
    # the wrong type) repeats the value in its main text, and so can its cause.
    # The error can be anywhere in the chain or inside an exception group.
    texts: set[str] = set()
    seen_errors: list[BaseException] = []
    open_errors: list[BaseException | None] = [error]
    while open_errors:
        current_error = open_errors.pop()
        if current_error is None or current_error in seen_errors:
            continue
        seen_errors.append(current_error)
        open_errors += [current_error.__cause__, current_error.__context__]
        if isinstance(current_error, BaseExceptionGroup):
            open_errors += current_error.exceptions
        if isinstance(current_error, asyncpg.PostgresError):
            texts.add(current_error.detail or "")
        if isinstance(current_error, asyncpg.DataError):
            texts |= {str(current_error.args[0]), str(current_error.__cause__ or "")}
    return texts - {""}


def _hide_database_values(text: str, record: logging.LogRecord) -> str:
    # Only the exact texts are replaced, so the type of the error, the name of
    # the constraint and the traceback stay (SECURITY §15).
    error = record.exc_info[1] if record.exc_info else None
    if error is None:
        return text
    # The longest text first, because it can contain a shorter one.
    for hidden_text in sorted(
        _get_texts_with_database_values(error), key=len, reverse=True
    ):
        # Python starts each line of an exception group with spaces and `|`.
        line_patterns = [re.escape(line) for line in hidden_text.split("\n")]
        text = re.sub(r"\n[ |]*".join(line_patterns), HIDDEN_DATABASE_VALUES, text)
        # Celery writes `repr(error)`, where a line break is written as `\n`.
        text = text.replace(repr(hidden_text)[1:-1], HIDDEN_DATABASE_VALUES)
    return text


def _get_message(record: logging.LogRecord) -> str:
    # Some messages end with a newline, for example Uvicorn's
    # "Exception in ASGI application\n". Without it, the extra fields
    # (like `request_id`) stay on the same line as the message.
    return _hide_database_values(record.getMessage().rstrip(), record)


class JsonLogFormatter(logging.Formatter):
    """Write each log record as one line of JSON (used in production)."""

    def format(self, record: logging.LogRecord) -> str:
        """Turn one log record into one JSON line.

        Args:
            record: The log record from Python's logging module.

        Returns:
            One JSON object with `time`, `level`, `logger`, `message`, the extra
            fields and, after an error, `exception`.
        """
        # The four fields that every line has.
        log_entry: dict[str, object] = {
            "time": _get_utc_time(record).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": _get_message(record),
        }

        # Add the structured fields from `extra=` (RULES §8). They never
        # replace the four main fields.
        for field_name, value in _get_extra_fields(record).items():
            log_entry.setdefault(field_name, value)

        # After an error, add the traceback, so we can find the broken line.
        if record.exc_info:
            log_entry["exception"] = _hide_database_values(
                self.formatException(record.exc_info), record
            )

        # `ensure_ascii=False` keeps "ü" readable. `default=str` turns values
        # like a UUID into text instead of failing.
        return json.dumps(log_entry, ensure_ascii=False, default=str)


class TextLogFormatter(logging.Formatter):
    """Write each log record as one readable line (used locally and in tests)."""

    def format(self, record: logging.LogRecord) -> str:
        """Turn one log record into one readable line.

        Args:
            record: The log record from Python's logging module.

        Returns:
            For example `2026-11-23 10:15:30 UTC  INFO     app.main: Started
            letter_id=42`, and after an error the traceback on the next lines.
        """
        # Time, level, logger and message. The level has a fixed width, so the
        # columns line up and the lines are easy to scan.
        time_text = _get_utc_time(record).strftime("%Y-%m-%d %H:%M:%S UTC")
        line = (
            f"{time_text}  {record.levelname:<8} {record.name}: {_get_message(record)}"
        )

        # Add the extra fields as `key=value` at the end of the line.
        extra_fields = _get_extra_fields(record)
        if extra_fields:
            field_texts = [f"{name}={value}" for name, value in extra_fields.items()]
            line += "  " + " ".join(field_texts)

        # After an error, add the traceback on the next lines.
        if record.exc_info:
            traceback_text = self.formatException(record.exc_info)
            line += "\n" + _hide_database_values(traceback_text, record)

        return line


class RequestIdMiddleware:
    """Give every HTTP and WebSocket request its own new request id.

    The id is a random UUID in hex form (32 characters). We never take an id
    from the client's `X-Request-ID` header: a client could send fake or very
    long text, and it would go straight into our logs.

    This is a plain ASGI middleware (not Starlette's `BaseHTTPMiddleware`).
    The route then runs in the same context, so it sees the id. The access line
    of Uvicorn is written while the response starts, so it sees the id too.
    After an unexpected error the id stays set, so the `500` answer, its access
    line and Uvicorn's traceback line also have it.

    Args:
        app: The next part of the app that handles the request.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Run one request with a new request id.

        Args:
            scope: Information about the connection, for example its type.
            receive: Reads the next message from the client.
            send: Sends the next message to the client.
        """
        # Start-up and shut-down ("lifespan") are not requests, so they get
        # no id.
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        # Set a new id for this request.
        reset_token = current_request_id.set(uuid4().hex)
        await self.app(scope, receive, send)

        # After a normal end, remove the id, so no id is left over. After an
        # error we keep it on purpose: Starlette's error layer (outside this
        # middleware) and Uvicorn's traceback line run after us, and they need
        # the id too. It is safe, because Uvicorn runs every request in its
        # own task, and the id lives only in that task. The next request
        # always sets a new id.
        current_request_id.reset(reset_token)


class RequestIdLogFilter(logging.Filter):
    """Add the current request id to each log record as `request_id`.

    Outside a request (for example at start-up) the record gets no
    `request_id` field.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """Add `request_id` to the record when a request is running.

        Args:
            record: The log record from Python's logging module.

        Returns:
            Always True, so the line is still written.
        """
        # The formatters write every extra attribute of the record as a field.
        # We use `__dict__`, because `LogRecord` has no typed `request_id`.
        request_id = current_request_id.get()
        if request_id is not None:
            record.__dict__["request_id"] = request_id
        return True


class TaskIdLogFilter(logging.Filter):
    """Add the current Celery task id to each log record as `task_id`.

    Outside a task (for example in the API) the record gets no `task_id` field.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """Add `task_id` to the record when a task is running.

        Args:
            record: The log record from Python's logging module.

        Returns:
            Always True, so the line is still written.
        """
        task_id = current_task_id.get()
        if task_id is not None:
            record.__dict__["task_id"] = task_id
        return True


class CeleryContextLogFilter(logging.Filter):
    """Remove the extra field `data` from Celery's own lines.

    Celery puts everything about a task into it: the arguments, the return
    value and the traceback as text (`celery/app/trace.py` in Celery 5.7.0).
    Our formatters write every extra field, so without this filter all of it
    would be in the logs, and the traceback twice.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """Remove `data` from the record when Celery wrote it.

        Args:
            record: The log record from Python's logging module.

        Returns:
            Always True, so the line is still written.
        """
        # Our own loggers start with `app.`, so their fields stay.
        if record.name.startswith("celery."):
            record.__dict__.pop("data", None)
        return True


class AccessLogMaskingFilter(logging.Filter):
    """Replace the secret parts of Uvicorn's access lines with `***`."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Hide the token of a download path and the secret query values.

        Args:
            record: The log record from Python's logging module.

        Returns:
            Always True, so the line is still written, but without the secrets.
        """
        # Uvicorn writes the path as one of the values in `record.args`, not in
        # the message text. We check every text value, so a secret is hidden
        # even if Uvicorn changes the order of the values (SECURITY §15).
        if record.name == "uvicorn.access" and isinstance(record.args, tuple):
            record.args = tuple(
                _mask_query_values(mask_download_token(value))
                if isinstance(value, str)
                else value
                for value in record.args
            )
        return True


def _mask_query_values(path_with_query: str) -> str:
    path, question_mark, query = path_with_query.partition("?")
    if question_mark and path in PATHS_WITH_HIDDEN_QUERY:
        return f"{path}?***"
    parts = []
    for part in query.split("&"):
        name, equals_sign, _ = part.partition("=")
        # The route decodes the name before it reads it, so `sear%63h` is
        # `search` there. The filter must see the same name.
        is_secret = unquote_plus(name).lower() in MASKED_QUERY_PARAMETERS
        parts.append(f"{name}=***" if equals_sign and is_secret else part)
    return path + question_mark + "&".join(parts)


def configure_logging(settings: Settings, *, log_stream: TextIO | None = None) -> None:
    """Send all log lines to one stream in the right format.

    It is safe to call this function more than once: it replaces only its own
    handler and keeps the handlers of other tools (for example pytest).

    Args:
        settings: `APP_ENV` chooses the format (JSON only in production);
            `LOG_LEVEL` chooses the lowest level that is written.
        log_stream: Where the lines go; `None` for standard output. The local
            MCP server needs standard error, because its standard output
            belongs to the protocol (ARCHITECTURE §7.12).
    """
    # Choose the format. Render collects everything from standard output.
    # The level is also set on the handler, so lines that other loggers
    # (like Uvicorn) pass up to us follow LOG_LEVEL too.
    formatter: logging.Formatter
    if settings.app_env == "production":
        formatter = JsonLogFormatter()
    else:
        formatter = TextLogFormatter()
    app_handler = logging.StreamHandler(log_stream or sys.stdout)
    app_handler.set_name(APP_LOG_HANDLER_NAME)
    app_handler.setFormatter(formatter)
    app_handler.setLevel(settings.log_level)

    # Filters on our handler see every line, also the lines that other
    # loggers pass up to us: add the request id or the task id, remove Celery's
    # extra field and hide download tokens and upload keys.
    app_handler.addFilter(RequestIdLogFilter())
    app_handler.addFilter(TaskIdLogFilter())
    app_handler.addFilter(CeleryContextLogFilter())
    app_handler.addFilter(AccessLogMaskingFilter())

    # Remove our handler from an earlier call, so no line is written twice.
    root_logger = logging.getLogger()
    for existing_handler in list(root_logger.handlers):
        if existing_handler.get_name() == APP_LOG_HANDLER_NAME:
            root_logger.removeHandler(existing_handler)
    root_logger.addHandler(app_handler)
    root_logger.setLevel(settings.log_level)

    # Uvicorn has its own handlers with its own format. Remove them and pass
    # its lines up to our handler, so all lines have one format.
    for uvicorn_logger_name in UVICORN_LOGGER_NAMES:
        uvicorn_logger = logging.getLogger(uvicorn_logger_name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True

    # Our adapters write their own lines without the address, so the INFO line
    # of httpx is not needed. It stays off at every LOG_LEVEL, and so do the
    # DEBUG lines of the layer under it.
    logging.getLogger(HTTPX_LOGGER_NAME).setLevel(logging.WARNING)
    logging.getLogger(HTTPCORE_LOGGER_NAME).setLevel(logging.WARNING)

    # Our code says in its own words that a PDF or a form is not allowed. Both
    # libraries use no level above ERROR, so this turns their lines off.
    logging.getLogger(PYPDF_LOGGER_NAME).setLevel(logging.CRITICAL)
    logging.getLogger(FORM_PARSER_LOGGER_NAME).setLevel(logging.CRITICAL)

    # The same for the MCP SDK. Its server answers the client in every case.
    logging.getLogger(MCP_LOGGER_NAME).setLevel(logging.CRITICAL)

    # The same for Stripe.
    logging.getLogger(STRIPE_LOGGER_NAME).setLevel(logging.CRITICAL)

    # The same for Google. urllib3 also warns with the address of a request, so
    # its limit is as high as the one of the Google packages.
    for logger_name in GOOGLE_LOGGER_NAMES + GOOGLE_HTTP_LOGGER_NAMES:
        logging.getLogger(logger_name).setLevel(logging.CRITICAL)
