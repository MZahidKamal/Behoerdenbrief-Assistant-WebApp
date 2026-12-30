"""Background tasks of the `users` feature (ARCHITECTURE §7.10).

Beat sends the periodic job. Its time is in `BEAT_SCHEDULE`
(`app/worker/celery_app.py`).
"""

import logging
from datetime import timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import BackgroundWorkKind
from app.core.config import Settings, get_settings
from app.core.date_and_time import SystemClock
from app.core.encryption import EncryptionKeys
from app.features.users import (
    account_deletion_service,
    data_export_service,
    repository,
)
from app.features.users.constants import (
    DATA_EXPORT_TIMEOUT_SECONDS,
    EXPORT_USER_DATA_TASK_NAME,
    DataExportErrorCode,
)
from app.features.users.data_export_build_service import (
    DataExportTools,
    export_user_data,
)
from app.features.users.models import DataExport
from app.integrations.authentication.base import AuthenticationAdapter
from app.integrations.authentication.supabase import SupabaseAuthenticationAdapter
from app.integrations.storage.base import StorageAdapter
from app.integrations.storage.supabase import SupabaseStorageAdapter
from app.worker.background_tasks import create_background_task
from app.worker.celery_app import (
    DELETE_EXPIRED_DATA_EXPORTS_TASK_NAME,
    DISABLE_LOGINS_TASK_NAME,
    celery_app,
)
from app.worker.task_base import get_worker_session_factory, run_async

# One short statement. Together with the exports it stays under the time limit.
DELETE_PERMISSIONS_TIMEOUT_SECONDS = 30.0

# Enough to delete the files of many exports, also when the storage is slow.
DELETE_EXPORTS_TIMEOUT_SECONDS = 4 * 60.0
DELETE_EXPORTS_TIME_LIMIT_SECONDS = 5 * 60

# Enough for `LOGINS_DISABLED_PER_RUN` calls that all wait until their limit.
DISABLE_LOGINS_TIMEOUT_SECONDS = 4 * 60.0
DISABLE_LOGINS_TIME_LIMIT_SECONDS = 5 * 60

logger = logging.getLogger(__name__)

DATA_EXPORT_BUILDING = BackgroundWorkKind(
    name="data_export",
    id_column=DataExport.id,
    status_column=DataExport.export_status,
    start_count_column=DataExport.work_start_count,
    updated_at_column=DataExport.updated_at,
    error_code_column=DataExport.error_code,
    error_codes=frozenset(DataExportErrorCode),
)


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


def build_data_export_tools(settings: Settings) -> DataExportTools:
    """Build the real outside parts of the export. It makes no call.

    Args:
        settings: The app settings.

    Returns:
        New parts for one run.
    """
    return DataExportTools(
        session_factory=get_worker_session_factory(),
        storage_adapter=build_storage_adapter(settings),
        encryption_keys=EncryptionKeys.from_settings(settings),
        clock=SystemClock(),
        kept_for=timedelta(days=settings.data_export_retention_days),
    )


async def _export_user_data(
    database_session: AsyncSession, data_export_id: UUID
) -> None:
    await export_user_data(
        database_session,
        data_export_id,
        tools=build_data_export_tools(get_settings()),
    )


export_user_data_task = create_background_task(
    celery_app,
    name=EXPORT_USER_DATA_TASK_NAME,
    work_kind=DATA_EXPORT_BUILDING,
    service_function=_export_user_data,
    timeout_seconds=DATA_EXPORT_TIMEOUT_SECONDS,
)


async def _delete_ended_permissions(database_session: AsyncSession) -> int:
    return await repository.delete_ended_shared_identity_permissions(
        database_session, SystemClock().now()
    )


async def _delete_expired_data_exports(database_session: AsyncSession) -> int:
    return await data_export_service.delete_expired_data_exports(
        database_session,
        session_factory=get_worker_session_factory(),
        storage_adapter=build_storage_adapter(get_settings()),
        clock=SystemClock(),
    )


@celery_app.task(
    name=DELETE_EXPIRED_DATA_EXPORTS_TASK_NAME,
    shared=False,
    time_limit=DELETE_EXPORTS_TIME_LIMIT_SECONDS,
)
def delete_expired_data_exports() -> None:
    """Delete old data exports and old permissions of the users feature.

    The files of the exports that are over (PRD H-06), and the permissions of
    `allow_shared_identity` that are used or over (MEMORY D-375). The
    permissions go first, so a storage that is down does not keep them.
    """
    permission_count = run_async(
        _delete_ended_permissions, timeout_seconds=DELETE_PERMISSIONS_TIMEOUT_SECONDS
    )
    logger.info(
        "The old permissions for a shared identity are deleted",
        extra={"permission_count": permission_count},
    )
    cleaned_count = run_async(
        _delete_expired_data_exports, timeout_seconds=DELETE_EXPORTS_TIMEOUT_SECONDS
    )
    logger.info(
        "The files of old data exports are deleted",
        extra={"data_export_count": cleaned_count},
    )


def build_authentication_adapter(settings: Settings) -> AuthenticationAdapter:
    """Build the adapter of the real Supabase Auth. It makes no call.

    Args:
        settings: The app settings.

    Returns:
        A new adapter.
    """
    return SupabaseAuthenticationAdapter(
        str(settings.supabase_url),
        settings.supabase_publishable_key,
        settings.supabase_secret_key,
    )


async def _disable_logins(_database_session: AsyncSession) -> int:
    # The job opens a short session of its own for each account.
    return await account_deletion_service.disable_logins_of_deleted_accounts(
        get_worker_session_factory(),
        authentication_adapter=build_authentication_adapter(get_settings()),
        clock=SystemClock(),
    )


@celery_app.task(
    name=DISABLE_LOGINS_TASK_NAME,
    shared=False,
    time_limit=DISABLE_LOGINS_TIME_LIMIT_SECONDS,
)
def disable_logins_of_deleted_accounts() -> None:
    """Disable logins that Supabase Auth could not disable at once (PRD H-05)."""
    disabled_count = run_async(
        _disable_logins, timeout_seconds=DISABLE_LOGINS_TIMEOUT_SECONDS
    )
    logger.info(
        "The logins of deleted accounts are disabled",
        extra={"disabled_login_count": disabled_count},
    )
