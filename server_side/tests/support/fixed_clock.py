"""A fake clock for tests: it always tells the same time."""

from datetime import datetime

from app.core.date_and_time import convert_to_utc


class FixedClock:
    """A clock that always returns the moment it was given.

    Pass it wherever code expects a `Clock`. So a test can stand exactly at
    Berlin midnight or at a daylight-saving change (RULES §10.2).

    Args:
        moment: The time the clock tells. Any time zone is fine. It is
            stored in UTC.

    Raises:
        ValueError: `moment` has no time zone (a "naive" datetime).
    """

    def __init__(self, moment: datetime) -> None:
        # Check once, at the start. `convert_to_utc` rejects a naive
        # datetime, so `now()` always returns UTC (RULES §4.5).
        self._moment = convert_to_utc(moment)

    def now(self) -> datetime:
        """Return the fixed moment.

        Returns:
            The moment given to the clock, in UTC, with a time zone.
        """
        return self._moment
