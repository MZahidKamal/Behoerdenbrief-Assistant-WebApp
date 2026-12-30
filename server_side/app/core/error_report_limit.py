"""Limit how many error reports one process sends.

One broken line of code can fail in every request. Without a limit, it would
use up the reports of the whole month in minutes and hide all other errors.
"""

import threading
from collections import deque
from datetime import datetime, timedelta

from app.core.date_and_time import Clock

# The limits of one process (SECURITY §15).
REPORT_LIMIT_WINDOW = timedelta(minutes=1)
MAXIMUM_REPORTS = 20
MAXIMUM_REPORTS_OF_ONE_KIND = 5

# The kind of a report: the type of the error and its place in the code.
type ReportKind = tuple[str, str]


class ErrorReportLimit:
    """Count the reports of the last minute. Safe for several threads.

    The minute moves with the time. So there is no border between two minutes
    at which twice as many reports could leave.
    """

    def __init__(self, clock: Clock) -> None:
        """Start with no reports.

        Args:
            clock: Gives the current time.
        """
        self._clock = clock
        self._lock = threading.Lock()
        # Never longer than `MAXIMUM_REPORTS`, so it cannot fill the memory.
        self._sent_reports: deque[tuple[datetime, ReportKind]] = deque()
        self._left_out_count = 0

    def take_place(self, kind: ReportKind) -> bool:
        """Take one place for a report, or count the report as left out.

        Args:
            kind: The type of the error and its place in the code.

        Returns:
            Whether the report may be sent.
        """
        with self._lock:
            now = self._clock.now()
            # `abs` also removes entries from the future. They exist after the
            # clock of the server was set back, and would block the reports.
            self._sent_reports = deque(
                (sent_at, sent_kind)
                for sent_at, sent_kind in self._sent_reports
                if abs(now - sent_at) < REPORT_LIMIT_WINDOW
            )
            count_of_kind = sum(
                sent_kind == kind for _, sent_kind in self._sent_reports
            )
            if (
                len(self._sent_reports) >= MAXIMUM_REPORTS
                or count_of_kind >= MAXIMUM_REPORTS_OF_ONE_KIND
            ):
                self._left_out_count += 1
                return False
            self._sent_reports.append((now, kind))
            return True

    def take_left_out_count(self) -> int:
        """Give the number of reports that were left out, and start again at 0.

        Returns:
            The number since the last call.
        """
        with self._lock:
            left_out_count = self._left_out_count
            self._left_out_count = 0
            return left_out_count
