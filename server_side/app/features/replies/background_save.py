"""What the paid work of a reply does around its save (MEMORY D-346).

The chat answer and the preview save in a transaction of their own, beside the
session of the background work. Both ask the same questions before they save, and
both free the lock of the work afterwards.
"""

import asyncio
from typing import Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import BackgroundWorkStoppedError, WorkStopReason
from app.features.replies.constants import GenerationStatus

# A dead connection can hang, and the save has only a few seconds.
WORK_ROLLBACK_SECONDS: Final = 2.0


def check_run_may_save(
    *, current_status: str, current_start_count: int, own_start_count: int
) -> None:
    """Refuse to save the result of a run that no longer owns its row.

    The job for stuck work can have ended this run and started another one. Or an
    earlier try has saved the result, and only its confirmation was lost.

    Args:
        current_status: The status of the locked row.
        current_start_count: The number of starts in the locked row.
        own_start_count: The number that this run has read at its beginning.

    Raises:
        BackgroundWorkStoppedError: This run must not save anything.
    """
    is_same_start = current_start_count == own_start_count
    if current_status == GenerationStatus.READY and is_same_start:
        raise BackgroundWorkStoppedError(WorkStopReason.RESULT_SAVED)
    if current_status != GenerationStatus.PROCESSING:
        raise BackgroundWorkStoppedError(WorkStopReason.WORK_ENDED)
    if not is_same_start:
        raise BackgroundWorkStoppedError(WorkStopReason.OTHER_RUN)


async def roll_back_work_session(work_session: AsyncSession) -> None:
    """Free the advisory lock of the work, in a short time.

    A second call changes nothing.

    Args:
        work_session: The session of the background work.

    Raises:
        Exception: The connection is broken or silent. Nothing that is saved
            changes by that, so the caller only writes a warning.
    """
    async with asyncio.timeout(WORK_ROLLBACK_SECONDS):
        await work_session.rollback()
