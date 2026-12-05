"""A fake clock for tests that the test can move forward."""

from datetime import datetime, timedelta

from app.core.date_and_time import convert_to_utc


class ManualClock:
    """A clock that tells one time until the test moves it forward.

    Pass it wherever code expects a `Clock`. So a test can stand exactly one
    second before or at a time limit, for example the end of a cache lifetime
    (RULES §10.2).

    Args:
        moment: The start time. Any time zone is fine. It is stored in UTC.

    Raises:
        ValueError: `moment` has no time zone (a "naive" datetime).
    """

    def __init__(self, moment: datetime) -> None:
        # `convert_to_utc` rejects a naive datetime, so `now()` is always UTC
        # (RULES §4.5).
        self._moment = convert_to_utc(moment)

    def now(self) -> datetime:
        """Return the current time of the clock.

        Returns:
            The time of the clock, in UTC, with a time zone.
        """
        return self._moment

    def move_forward(self, duration: timedelta) -> None:
        """Move the clock forward.

        Args:
            duration: How far to move. Zero is allowed.

        Raises:
            ValueError: `duration` is negative. Time never goes back.
        """
        if duration < timedelta(0):
            raise ValueError("The clock can only move forward.")
        self._moment += duration
