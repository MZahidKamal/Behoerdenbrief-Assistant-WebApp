"""Set up Sentry error reports and remove personal data before sending.

Two barriers keep personal data inside our server (SECURITY §15):

1. `SentrySender` throws away the event of the Sentry package and sends the one
   that `app/core/error_report_event.py` builds from allowed fields only.
2. The options below switch off everything that collects data by itself.

The module makes its own `Client` and never calls `sentry_sdk.init()`. So no
other code in the process can send something through it by accident, no other
library is patched, and the package prints no hints into our logs.

Only `app/core/error_reports.py` imports this module, and only when a DSN is set.
"""

import logging
from typing import Any, cast

from sentry_sdk import Client
from sentry_sdk.integrations import Integration
from sentry_sdk.transport import Transport
from sentry_sdk.types import Event, Hint

from app.core.error_report_event import ErrorReport, build_event

logger = logging.getLogger(__name__)

# The integrations of the Sentry package that we use: none. Our own code reports
# the errors of the API, of the tasks and of the log lines. An integration would
# patch other libraries and collect requests, SQL and task arguments.
SENTRY_INTEGRATIONS: tuple[Integration, ...] = ()

# Reports wait here while Sentry is slow. When it is full, new ones are dropped.
TRANSPORT_QUEUE_SIZE = 20

# The place of our own report in the `hint` that the package hands through.
_REPORT_HINT = "error_report"

# What the package may collect by itself: nothing. The package ignores a wrong
# name in this table without a message, and reads some short forms such as
# `cookies=False` as "on". So the tests check the result and not this text.
DATA_COLLECTION: dict[str, object] = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "off"}},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},
    "graphql": {"document": False, "variables": False},
    "gen_ai": {"inputs": False, "outputs": False},
    "mcp": {"inputs": False, "outputs": False},
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
    "frame_context_lines": 0,
}

# An option that is missing or `None` can be filled from an environment variable
# or from Git. So each of those options has a value here.
SENTRY_OPTIONS: dict[str, object] = {
    # Only our own list of integrations.
    "default_integrations": False,
    "auto_enabling_integrations": False,
    "integrations": list(SENTRY_INTEGRATIONS),
    # No data that the package collects by itself.
    "data_collection": DATA_COLLECTION,
    "max_request_body_size": "never",
    "max_breadcrumbs": 0,
    "attach_stacktrace": False,
    "server_name": "",
    "project_root": "",
    "enable_db_query_source": False,
    "enable_http_request_source": False,
    # No tracing. `None` is off; `0` would still continue a trace of a client.
    "traces_sample_rate": None,
    "traces_sampler": None,
    "trace_propagation_targets": [],
    "functions_to_trace": [],
    # No profiling, no session pings and no reports about lost reports.
    "profile_session_sample_rate": 0.0,
    "auto_session_tracking": False,
    "send_client_reports": False,
    # No extra thread, no copy to a local tool and no output of the package.
    "enable_backpressure_handling": False,
    "spotlight": False,
    "debug": False,
    # The way to Sentry. An empty proxy means: never one from the environment.
    "transport_queue_size": TRANSPORT_QUEUE_SIZE,
    "keep_alive": False,
    "http_proxy": "",
    "https_proxy": "",
}


class SentrySender:
    """Send error reports to Sentry, in a thread of its own."""

    def __init__(
        self,
        dsn: str,
        *,
        environment: str,
        release: str,
        transport: Transport | None = None,
    ) -> None:
        """Start the client. It opens no connection before the first report.

        Args:
            dsn: The address of the Sentry project.
            environment: `APP_ENV`.
            release: The short id of the running commit, or an empty text.
            transport: Only for tests: it keeps the reports in memory.
        """
        self._environment = environment
        self._release = release
        options: dict[str, Any] = {
            **SENTRY_OPTIONS,
            "dsn": dsn,
            "environment": environment,
            "release": release,
            "transport": transport,
            "before_send": self._replace_event,
        }
        self._client = Client(**options)

    @property
    def client(self) -> Client:
        """The client of the Sentry package, to check its options in tests."""
        return self._client

    def send(self, report: ErrorReport) -> None:
        """Put a report into the queue. It never waits for the network.

        Args:
            report: The error.
        """
        # No scope is passed, so the package adds no breadcrumbs and no contexts.
        self._client.capture_event({}, hint={_REPORT_HINT: report})

    def close(self, timeout_seconds: float) -> None:
        """Send the waiting reports, but only for a short time, and stop.

        Args:
            timeout_seconds: The longest time to wait. The rest is lost.
        """
        self._client.close(timeout=timeout_seconds)

    def _replace_event(self, event: Event, hint: Hint) -> Event | None:
        # The event of the package is used for one thing: its random id.
        report = hint.get(_REPORT_HINT)
        if not isinstance(report, ErrorReport):
            return None
        try:
            new_event = build_event(
                report,
                event_id=event["event_id"],
                environment=self._environment,
                release=self._release,
            )
        except Exception as error:
            # Only the type: the text of the error could hold personal data.
            # A warning is never reported, so this cannot run in a circle.
            logger.warning(
                "An error report could not be built and was not sent",
                extra={"error_type": type(error).__name__},
            )
            return None
        return cast("Event", new_event)
