"""The scheduler of Beat (MEMORY D-284).

It keeps the plan only in memory. So no file can stop it, and a start never makes
up a missed run: every job takes what is due by itself (ARCHITECTURE §7.10).
"""

import logging
from typing import Any

from celery.beat import Scheduler

from app.worker.beat_sign_of_life import read_seconds_since_sign, save_sign_of_life

logger = logging.getLogger(__name__)


class SignOfLifeScheduler(Scheduler):
    """Celery's scheduler in memory, which also shows that it is alive."""

    def setup_schedule(self) -> None:
        """Read the plan at the start of Beat."""
        # A sign from before means: Beat ended in this container, and Docker has
        # started it again. Without this line, nobody would see it.
        seconds_since_sign = read_seconds_since_sign()
        if seconds_since_sign is not None:
            logger.warning(
                "Beat starts again",
                extra={"seconds_since_last_sign": round(seconds_since_sign)},
            )
        super().setup_schedule()

    def tick(self, *arguments: Any, **options: Any) -> float:
        """Send a due job, or find out how long Beat can sleep.

        Args:
            *arguments: The arguments of Celery, unchanged.
            **options: The options of Celery, unchanged.

        Returns:
            The seconds until the next look at the plan.
        """
        # Before the work: when a call to Redis hangs, the sign gets old.
        save_sign_of_life()
        return super().tick(*arguments, **options)
