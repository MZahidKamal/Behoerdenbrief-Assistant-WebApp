"""Integration tests: the audit log helper `record_admin_action` (T-112).

The tests use a real session on the TestDB, because only a real session shows
that the audit row lives in the caller's transaction (PRD AD-13,
DATA_MODEL §5): a rollback removes it, and a second session does not see it
before the commit.
"""

from uuid import uuid4

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import create_database_engine, create_session_factory
from app.features.admin import repository as admin_repository
from app.features.admin.constants import AdminAuditActionType
from app.features.admin.models import AdminAuditLog
from app.features.admin.service import FieldChange, record_admin_action
from app.features.authorities.models import Authority
from app.features.users.models import User
from tests.support.database_rows import add_new_user

pytestmark = [allure.feature("admin")]

# The foreign key name, as the migration writes it.
ADMIN_USER_FOREIGN_KEY_NAME = "fk_admin_audit_logs_admin_user_id_users"


async def _read_only_admin_audit_log(database_session: AsyncSession) -> AdminAuditLog:
    # `populate_existing` loads the values from the database, not the values
    # the session still holds in memory.
    admin_audit_logs = await database_session.scalars(
        select(AdminAuditLog).execution_options(populate_existing=True)
    )
    return admin_audit_logs.one()


async def _count_admin_audit_logs(database_session: AsyncSession) -> int:
    count_result = await database_session.execute(
        select(func.count()).select_from(AdminAuditLog)
    )
    return count_result.scalar_one()


async def test_record_admin_action_writes_one_row_with_given_values(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.10")

    # Arrange
    admin_user = await add_new_user(test_database_session)
    target_user_id = uuid4()

    # Act
    await record_admin_action(
        test_database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.id,
        action_type=AdminAuditActionType.UPDATE,
        target_model=User,
        target_id=target_user_id,
    )

    # Assert
    stored_row = await _read_only_admin_audit_log(test_database_session)
    assert stored_row.admin_user_id == admin_user.id
    assert stored_row.action_type == AdminAuditActionType.UPDATE
    assert stored_row.target_table == "users"
    assert stored_row.target_id == str(target_user_id)
    assert stored_row.change_details is None


async def test_record_admin_action_stores_field_changes_as_old_and_new(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.10")

    # Arrange
    admin_user = await add_new_user(test_database_session)
    field_changes = {
        "is_active": FieldChange(old_value=True, new_value=False),
        "sort_order": FieldChange(old_value=1, new_value=2),
    }

    # Act
    await record_admin_action(
        test_database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.id,
        action_type=AdminAuditActionType.UPDATE,
        target_model=Authority,
        target_id=uuid4(),
        field_changes=field_changes,
    )

    # Assert
    stored_row = await _read_only_admin_audit_log(test_database_session)
    assert stored_row.change_details == {
        "is_active": {"old": True, "new": False},
        "sort_order": {"old": 1, "new": 2},
    }


async def test_record_admin_action_list_view_has_null_target_and_details(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.10")

    # Arrange
    admin_user = await add_new_user(test_database_session)

    # Act
    await record_admin_action(
        test_database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.id,
        action_type=AdminAuditActionType.VIEW,
        target_model=User,
    )

    # Assert
    stored_row = await _read_only_admin_audit_log(test_database_session)
    assert stored_row.action_type == AdminAuditActionType.VIEW
    assert stored_row.target_id is None
    assert stored_row.change_details is None


async def test_record_admin_action_reads_table_name_from_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.10")

    # Arrange
    admin_user = await add_new_user(test_database_session)

    # Act
    await record_admin_action(
        test_database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.id,
        action_type=AdminAuditActionType.CREATE,
        target_model=Authority,
        target_id=uuid4(),
    )

    # Assert
    stored_row = await _read_only_admin_audit_log(test_database_session)
    assert stored_row.target_table == "authorities"


async def test_record_admin_action_row_is_gone_after_rollback(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    admin_user = await add_new_user(test_database_session)
    await record_admin_action(
        test_database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.id,
        action_type=AdminAuditActionType.VIEW,
        target_model=User,
    )

    # Act: the admin change fails, so its transaction is rolled back.
    await test_database_session.rollback()

    # Assert
    assert await _count_admin_audit_logs(test_database_session) == 0


async def test_record_admin_action_row_is_not_visible_before_commit(
    test_database_session: AsyncSession, migrated_test_database_url: SecretStr
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    admin_user = await add_new_user(test_database_session)
    await record_admin_action(
        test_database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.id,
        action_type=AdminAuditActionType.VIEW,
        target_model=User,
    )
    second_engine = create_database_engine(migrated_test_database_url)

    # Act: a second session counts before and after the caller's commit.
    try:
        async with create_session_factory(second_engine)() as second_session:
            count_before_commit = await _count_admin_audit_logs(second_session)
            await test_database_session.commit()
            count_after_commit = await _count_admin_audit_logs(second_session)
    finally:
        await second_engine.dispose()

    # Assert: the count after the commit shows the second session can see it.
    assert count_before_commit == 0
    assert count_after_commit == 1


async def test_record_admin_action_fails_at_once_for_unknown_admin(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: the flush sends the INSERT inside the call, so the error
    # comes before any commit.
    with pytest.raises(IntegrityError, match=ADMIN_USER_FOREIGN_KEY_NAME):
        await record_admin_action(
            test_database_session,
            admin_audit_repository=admin_repository,
            admin_user_id=uuid4(),
            action_type=AdminAuditActionType.VIEW,
            target_model=User,
        )
