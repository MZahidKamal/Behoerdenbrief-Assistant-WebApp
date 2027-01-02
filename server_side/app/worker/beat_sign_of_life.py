"""The sign of life of Beat, and the health check that reads it (MEMORY D-284).

Beat saves a small file each time it looks at its plan. Docker runs this module as
the health check of the container. When the sign is too old, the check ends Beat.
Then the container ends too, and Docker starts it again.

Nothing of Celery is imported here, because Docker starts this module every 30
seconds.
"""

import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Final

# Beat looks at its plan at least this often, also when no job is due.
LONGEST_SLEEP_SECONDS: Final = 30

# Four looks. So a slow answer of Redis never ends a healthy Beat.
MAXIMUM_SILENCE_SECONDS: Final = 120.0

# The container user can write only here. The file is lost with the container.
SIGN_OF_LIFE_FILE = Path("/tmp/beat-sign-of-life")  # noqa: S108  (no secret inside)

# Linux shows each process as a folder with its number.
PROCESS_FOLDER = Path("/proc")

# The init process of the container (`init: true`). Beat is its only child. A
# command that Docker starts in the container is no child of it.
INIT_PROCESS_ID: Final = 1

# The unit of the start times in `stat`, on every Linux.
CLOCK_TICKS_PER_SECOND: Final = 100

# SIGKILL, because a Beat that hangs may not react to a polite signal. Windows,
# where the tests run too, does not know the name.
KILL_SIGNAL: Final = 9


@dataclass(frozen=True)
class BeatProcess:
    """The running process of Beat.

    Attributes:
        process_id: Its number in the container.
        age_seconds: How long it has been running.
    """

    process_id: int
    age_seconds: float


def save_sign_of_life() -> None:
    """Save that Beat is alive now."""
    # The clock since the start of the computer: a change of the time of day does
    # not touch it, and it is the same for all processes.
    new_file = SIGN_OF_LIFE_FILE.with_suffix(".new")
    new_file.write_text(str(time.monotonic()), encoding="ascii")
    # In one step, so the check never reads a half file.
    new_file.replace(SIGN_OF_LIFE_FILE)


def read_seconds_since_sign() -> float | None:
    """Read how old the last sign of life is.

    Returns:
        The age, or `None` without a usable sign: no file, a broken file, or a file
        from before the last start of the computer.
    """
    try:
        seconds = time.monotonic() - float(SIGN_OF_LIFE_FILE.read_text("ascii"))
    except OSError, ValueError:
        return None
    return seconds if seconds >= 0 else None


def find_beat_process() -> BeatProcess | None:
    """Find Beat among the processes of the container.

    Returns:
        The process, or `None` when Beat does not run.
    """
    for stat_file in PROCESS_FOLDER.glob("[0-9]*/stat"):
        try:
            # The name stands in brackets and can hold spaces, so it is cut off.
            fields = stat_file.read_text("utf-8").rpartition(")")[2].split()
            uptime_text = (PROCESS_FOLDER / "uptime").read_text("ascii")
        except OSError:
            # This process has just ended.
            continue
        # The fields 4 and 22 of `stat`; the first two are cut off.
        parent_id, started_at_ticks = int(fields[1]), int(fields[19])
        if parent_id == INIT_PROCESS_ID:
            started_at = started_at_ticks / CLOCK_TICKS_PER_SECOND
            return BeatProcess(
                process_id=int(stat_file.parent.name),
                age_seconds=float(uptime_text.split()[0]) - started_at,
            )
    return None


def check_beat() -> int:
    """Check the sign of life, and end Beat when it is too old.

    Returns:
        The exit code for Docker: 0 when Beat is healthy, or else 1.
    """
    beat_process = find_beat_process()
    if beat_process is None:
        sys.stdout.write("Beat does not run.\n")
        return 1

    # A Beat that has just started has no sign yet, or still the one from before.
    # So nobody is silent for longer than it runs.
    silent_seconds = beat_process.age_seconds
    seconds_since_sign = read_seconds_since_sign()
    if seconds_since_sign is not None:
        silent_seconds = min(silent_seconds, seconds_since_sign)

    if silent_seconds <= MAXIMUM_SILENCE_SECONDS:
        sys.stdout.write(f"The last sign of Beat is {silent_seconds:.0f} s old.\n")
        return 0
    sys.stdout.write(f"Beat is silent for {silent_seconds:.0f} s. It is ended.\n")
    os.kill(beat_process.process_id, KILL_SIGNAL)
    return 1


if __name__ == "__main__":  # pragma: no cover  (Docker starts it)
    sys.exit(check_beat())
