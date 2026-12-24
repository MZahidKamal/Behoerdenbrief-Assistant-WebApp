"""Business rules of the global settings (API_DESIGN §5.4, PRD AD-03).

There is one setting: how often the worker reads a web page again. The admin
routes and the job that plans the next crawl (TASKS T-192) both read it here.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.admin.constants import AdminAuditActionType
from app.features.admin.service import (
    AdminAuditRepository,
    FieldChange,
    record_admin_action,
)
from app.features.knowledge import repository
from app.features.knowledge.constants import (
    RECRAWL_INTERVAL_DEFAULT_DAYS,
    RECRAWL_INTERVAL_MAX_DAYS,
    RECRAWL_INTERVAL_MIN_DAYS,
    RECRAWL_INTERVAL_SETTING_KEY,
)
from app.features.knowledge.exceptions import BrokenApplicationSettingError
from app.features.knowledge.models import ApplicationSetting


def _read_interval(application_setting: ApplicationSetting) -> int:
    # The database checks no values (DATA_MODEL §3.3). `type` and not
    # `isinstance`, because `True` is an `int` for Python too.
    saved_value = application_setting.setting_value
    if (
        type(saved_value) is not int
        or not RECRAWL_INTERVAL_MIN_DAYS <= saved_value <= RECRAWL_INTERVAL_MAX_DAYS
    ):
        raise BrokenApplicationSettingError(RECRAWL_INTERVAL_SETTING_KEY)
    return saved_value


async def get_recrawl_interval_days(database_session: AsyncSession) -> int:
    """Return after how many days a web page is read again.

    Args:
        database_session: The session of the current request or task.

    Returns:
        The saved value, or the default when no admin has saved one.

    Raises:
        BrokenApplicationSettingError: The saved value is no whole number from
            1 to 365. The default must not hide this.
    """
    application_setting = await repository.get_application_setting(
        database_session, RECRAWL_INTERVAL_SETTING_KEY
    )
    if application_setting is None:
        return RECRAWL_INTERVAL_DEFAULT_DAYS
    return _read_interval(application_setting)


async def change_recrawl_interval_days(
    database_session: AsyncSession,
    *,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    new_interval_days: int | None,
) -> int:
    """Save a new interval and its audit entry together (PRD AD-03, AD-13).

    Without a new value, nothing is written and nothing is logged.

    Args:
        database_session: The session of the current request.
        admin_audit_repository: The audit write: the module
            `app.features.admin.repository` or a fake.
        admin_user_id: The id of the admin who acts.
        new_interval_days: The checked value, or `None` when it was not sent.

    Returns:
        The interval after the change.

    Raises:
        BrokenApplicationSettingError: The saved value is broken. The change
            does not overwrite it, because the audit entry needs the old value.
    """
    current_interval_days = await get_recrawl_interval_days(database_session)
    if new_interval_days is None or new_interval_days == current_interval_days:
        return current_interval_days

    application_setting = await repository.lock_application_setting(
        database_session,
        RECRAWL_INTERVAL_SETTING_KEY,
        default_value=RECRAWL_INTERVAL_DEFAULT_DAYS,
    )
    # Another admin may have saved a value before the lock.
    old_interval_days = _read_interval(application_setting)
    if new_interval_days == old_interval_days:
        return old_interval_days
    application_setting.setting_value = new_interval_days
    await database_session.flush()
    await record_admin_action(
        database_session,
        admin_audit_repository=admin_audit_repository,
        admin_user_id=admin_user_id,
        action_type=AdminAuditActionType.UPDATE,
        target_model=ApplicationSetting,
        target_id=RECRAWL_INTERVAL_SETTING_KEY,
        field_changes={
            RECRAWL_INTERVAL_SETTING_KEY: FieldChange(
                old_value=old_interval_days, new_value=new_interval_days
            )
        },
    )
    return new_interval_days
