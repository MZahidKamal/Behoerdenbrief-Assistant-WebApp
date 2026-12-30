"""Helpers for the tests of the error reports: Sentry without a network."""

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from pydantic import SecretStr
from sentry_sdk.envelope import Envelope
from sentry_sdk.transport import Transport

from app.core.config import Settings, load_settings
from app.core.date_and_time import Clock
from app.core.error_report_event import ReportPart
from app.core.error_reports import start_error_reports, stop_error_reports
from tests.support.manual_clock import ManualClock

# An invented address with the right form. No test connects to it.
TEST_SENTRY_KEY = "0123456789abcdef0123456789abcdef"
TEST_SENTRY_DSN = f"https://{TEST_SENTRY_KEY}@o1.ingest.de.sentry.io/2"

TEST_COMMIT = "a1b2c3d4e5f60718293a4b5c6d7e8f9001122334"
REPORT_TIME = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)


class CollectingTransport(Transport):
    """Keeps every envelope in memory, exactly as it would leave the process."""

    def __init__(self) -> None:
        """Start with no envelopes."""
        super().__init__()
        self.sent_bytes: list[bytes] = []

    def capture_envelope(self, envelope: Envelope) -> None:
        """Keep the bytes of the complete envelope with all its parts.

        Args:
            envelope: The envelope of the Sentry package.
        """
        self.sent_bytes.append(envelope.serialize())

    def read_events(self) -> list[dict[str, Any]]:
        """Read the event of every envelope.

        Returns:
            The events, the oldest first.
        """
        events = []
        for sent_bytes in self.sent_bytes:
            # An envelope has a header line, then a header line and the content
            # of each item. A second item would make more lines.
            _, _, event_line = sent_bytes.strip().split(b"\n")
            events.append(json.loads(event_line))
        return events


class FailingTransport(Transport):
    """Fails with every report."""

    def capture_envelope(self, envelope: Envelope) -> None:
        """Fail, like a broken connection.

        Args:
            envelope: It is not used.

        Raises:
            ConnectionError: Always. Its text must not be in a log line.
        """
        raise ConnectionError("marker-transport-error-text")


def build_settings_with_dsn(**changes: object) -> Settings:
    """Build the test settings with the invented DSN.

    Args:
        **changes: Other settings to change.

    Returns:
        The settings.
    """
    return load_settings().model_copy(
        update={"sentry_dsn": SecretStr(TEST_SENTRY_DSN), **changes}
    )


@contextmanager
def run_error_reports(
    part: ReportPart = "api",
    *,
    clock: Clock | None = None,
    transport: Transport | None = None,
    **changed_settings: object,
) -> Iterator[CollectingTransport]:
    """Run the error reports for one test, and stop them afterwards.

    Args:
        part: The process that the test plays.
        clock: The clock. Without one, the time stands still.
        transport: Another transport, for example one that fails.
        **changed_settings: Other settings to change.

    Yields:
        The transport with the reports. It stays empty with another transport.
    """
    collecting_transport = CollectingTransport()
    start_error_reports(
        build_settings_with_dsn(**changed_settings),
        part=part,
        clock=clock or ManualClock(REPORT_TIME),
        transport=transport or collecting_transport,
    )
    try:
        yield collecting_transport
    finally:
        stop_error_reports()


def list_thread_names() -> list[str]:
    """List the names of all running threads.

    Returns:
        The names, sorted.
    """
    return sorted(thread.name for thread in threading.enumerate())
