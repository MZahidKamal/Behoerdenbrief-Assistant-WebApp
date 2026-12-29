"""The background task that deletes stored files (ARCHITECTURE §7.4).

A deletion sends it after its commit. Beat sends it every hour for everything
that is left; its time is in `BEAT_SCHEDULE` (`app/worker/celery_app.py`).
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.features.file_deletion import service
from app.features.file_deletion.constants import DELETE_PENDING_FILES_TASK_NAME
from app.integrations.storage.base import StorageAdapter
from app.integrations.storage.supabase import SupabaseStorageAdapter
from app.worker.celery_app import celery_app
from app.worker.task_base import get_worker_session_factory, run_async

# Enough for the files of many letters, also when the storage is slow. What is
# left waits for the next run.
DELETE_FILES_TIMEOUT_SECONDS = 9 * 60.0
DELETE_FILES_TIME_LIMIT_SECONDS = 10 * 60

logger = logging.getLogger(__name__)


def build_storage_adapter(settings: Settings) -> StorageAdapter:
    """Build the adapter of the real storage. It makes no call.

    Args:
        settings: The app settings.

    Returns:
        A new adapter.
    """
    return SupabaseStorageAdapter(
        str(settings.supabase_url), settings.supabase_secret_key
    )


async def _delete_pending_files(_database_session: AsyncSession) -> int:
    # The job opens a short session of its own for each step.
    return await service.delete_pending_files(
        get_worker_session_factory(), build_storage_adapter(get_settings())
    )


@celery_app.task(
    name=DELETE_PENDING_FILES_TASK_NAME,
    shared=False,
    time_limit=DELETE_FILES_TIME_LIMIT_SECONDS,
)
def delete_pending_files() -> None:
    """Delete the files of letters that are gone (PRD H-04, H-05)."""
    deleted_count = run_async(
        _delete_pending_files, timeout_seconds=DELETE_FILES_TIMEOUT_SECONDS
    )
    logger.info(
        "The files of deleted letters are deleted",
        extra={"deleted_file_count": deleted_count},
    )
