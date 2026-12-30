"""Run the change to the current encryption key in short parts (SECURITY §5.3).

A run first changes the columns of every table and then the files. After that it
counts from the beginning what is left. Only this count decides whether the old
key can go.

Two runs at the same time are safe: a locked row is left out, and a file is
changed only while its row still has the old path. The second run then finds
little that is left, and ends early.
"""

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from typing import Final
from uuid import UUID

from app.core.exceptions import TemporaryError
from app.core.key_rotation import RotatedFiles
from app.core.repeated_save import SaveFailedError
from app.features.letters.key_rotation_service import LETTER_PAGE_FILES
from app.features.replies.key_rotation_service import REPLY_DOCUMENT_FILES
from app.key_rotation.columns import (
    change_next_rows,
    count_next_rows,
    list_encrypted_tables,
)
from app.key_rotation.files import FileTools, change_next_file, count_next_file
from app.key_rotation.progress import RotationProgress, StepResult

# After this time a part ends, and the letters of users come before the next
# part (MEMORY K-98).
PART_SECONDS: Final = 60.0

ROTATED_FILES: Final[tuple[RotatedFiles, ...]] = (
    LETTER_PAGE_FILES,
    REPLY_DOCUMENT_FILES,
)

# Does a small piece of work behind the given row.
type StepFunction = Callable[[UUID | None], Awaitable[StepResult]]


class CurrentKeyChangedError(Exception):
    """The current key is another one than at the start of the run.

    The numbers of the run would be wrong. The command must start a new run.
    """


@dataclass(frozen=True, kw_only=True)
class PartResult:
    """The end of one part of a run.

    Attributes:
        progress: Where the run is now. Nothing before it is lost.
        temporary_error: Why the part ended too early, or `None`.
    """

    progress: RotationProgress
    temporary_error: Exception | None = None


async def run_part(
    progress: RotationProgress | None, *, tools: FileTools
) -> PartResult:
    """Work for about one minute.

    Args:
        progress: The end of the part before, or `None` for a new run.
        tools: The outside parts.

    Returns:
        The new progress. The run is finished when it has no next step.

    Raises:
        CurrentKeyChangedError: Another key is current since the start.
    """
    steps = _build_steps(tools)
    step_names = list(steps)
    current_version = tools.encryption_keys.current_version
    if progress is None:
        progress = RotationProgress(
            key_version=current_version, step_name=step_names[0]
        )
    if progress.key_version != current_version:
        raise CurrentKeyChangedError("The current key has changed during the run.")

    end_time = time.monotonic() + PART_SECONDS
    while (step_name := progress.step_name) is not None:
        try:
            result = await steps[step_name](progress.after_id)
        except (TemporaryError, SaveFailedError) as error:
            return PartResult(progress=progress, temporary_error=error)
        progress = progress.add(result)
        if result.last_id is None:
            later_names = step_names[step_names.index(step_name) + 1 :]
            progress = progress.go_to(later_names[0] if later_names else None)
        if time.monotonic() >= end_time:
            break
    return PartResult(progress=progress)


def _build_steps(tools: FileTools) -> dict[str, StepFunction]:
    # In their order. The names travel to the next part.
    steps: dict[str, StepFunction] = {}
    for kind, row_function, file_function in (
        ("change", change_next_rows, change_next_file),
        ("count", count_next_rows, count_next_file),
    ):
        for table in list_encrypted_tables():
            steps[f"{kind}_columns:{table.table.name}"] = partial(
                row_function,
                table,
                session_factory=tools.session_factory,
                encryption_keys=tools.encryption_keys,
            )
        for files in ROTATED_FILES:
            steps[f"{kind}_files:{files.table_name}"] = partial(
                file_function, files, tools=tools
            )
    return steps
