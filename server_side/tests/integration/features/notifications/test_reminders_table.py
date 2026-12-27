"""Integration tests: the table `reminders` (T-316) on the TestDB.

A refused row must name its own constraint or give the error code of a trigger,
so a test can never pass because of another error.

The migration test is a normal `def` function, not `async def`, because our
`env.py` calls `asyncio.run(...)`.
"""

import asyncio
from datetime import UTC, date, datetime

import allure
import pytest
from alembic import command
from pydantic import SecretStr
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.letters.models import Letter
from app.features.notifications.constants import ReminderStatus
from app.features.notifications.models import Reminder
from tests.factories.letters import build_letter
from tests.factories.reminders import (
    INVENTED_REMINDER_DAY,
    INVENTED_SENT_TIME,
    build_reminder,
    build_reminder_column_values,
)
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import add_and_flush, add_new_letter, add_new_user
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import open_default_rights_at_revision
from tests.support.table_catalog import (
    DENY_ALL_ROW_LEVEL_SECURITY,
    read_check_names,
    read_constraint_definition,
    read_index_definitions,
    read_row_level_security,
    read_trigger_definitions,
)

pytestmark = [allure.feature("notifications")]

TABLE_STORY = "DATA_MODEL §3.7"
TRIGGER_STORY = "DATA_MODEL §9"

TABLE_NAME = "reminders"
TRIGGER_ERROR_SQLSTATE = "P0001"

# The migration just before `add_reminders_table`.
PREVIOUS_MIGRATION_REVISION_ID = "a93c5d18e7f4"

OTHER_DAY = date(2026, 12, 21)


async def _add_reminder(
    session: AsyncSession,
    reminder_status: str = ReminderStatus.SCHEDULED,
    **column_values: object,
) -> Reminder:
    letter = await add_new_letter(session)
    reminder = build_reminder(
        letter.id, letter.user_id, reminder_status, **column_values
    )
    await add_and_flush(session, reminder)
    return reminder


async def _update_reminder(
    session: AsyncSession, reminder: Reminder, **column_values: object
) -> str | None:
    # A plain UPDATE, because a session leaves out values that are equal.
    return await get_sqlstate_of_statement(
        session,
        update(Base.metadata.tables[TABLE_NAME])
        .where(Reminder.id == reminder.id)
        .values(column_values),
    )


async def test_reminder_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    reminder = await _add_reminder(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert reminder.created_at == current_time
    assert reminder.updated_at == current_time
    assert reminder.remind_on == INVENTED_REMINDER_DAY
    assert reminder.sent_at is None


@pytest.mark.parametrize(
    "missing_column_name", ["letter_id", "user_id", "remind_on", "reminder_status"]
)
async def test_insert_reminder_fails_when_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT with NULL in the column.
    letter = await add_new_letter(test_database_session)
    column_values = build_reminder_column_values(letter.id, letter.user_id) | {
        missing_column_name: None
    }

    # Act and assert
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(Base.metadata.tables[TABLE_NAME]).values(column_values)
        )


@pytest.mark.parametrize("reminder_status", ["scheduled", "sent", "canceled"])
async def test_every_reminder_status_can_be_saved(
    test_database_session: AsyncSession, reminder_status: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    reminder = await _add_reminder(test_database_session, reminder_status)

    # Assert
    await test_database_session.refresh(reminder)
    assert reminder.reminder_status in set(ReminderStatus)
    assert (reminder.sent_at is not None) is (reminder_status == "sent")


@pytest.mark.parametrize(
    ("reminder_status", "sent_at", "constraint_name"),
    [
        ("postponed", None, "reminder_status_allowed_values"),
        ("sent", None, "sent_at_set_exactly_when_sent"),
        ("scheduled", INVENTED_SENT_TIME, "sent_at_set_exactly_when_sent"),
        ("canceled", INVENTED_SENT_TIME, "sent_at_set_exactly_when_sent"),
    ],
)
async def test_check_refuses_a_wrong_reminder(
    test_database_session: AsyncSession,
    reminder_status: str,
    sent_at: datetime | None,
    constraint_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert
    with pytest.raises(IntegrityError, match=f"ck_reminders_{constraint_name}"):
        await _add_reminder(test_database_session, reminder_status, sent_at=sent_at)


async def test_second_reminder_of_a_letter_on_one_day_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange: the same day in another letter is no problem.
    await _add_reminder(test_database_session)
    reminder = await _add_reminder(test_database_session, ReminderStatus.CANCELED)

    # Act and assert: also a canceled row uses its day.
    with pytest.raises(IntegrityError, match="uq_reminders_letter_id_remind_on"):
        await add_and_flush(
            test_database_session, build_reminder(reminder.letter_id, reminder.user_id)
        )


async def test_reminder_of_another_owner_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange: both rows exist, but this user does not own this letter.
    letter = await add_new_letter(test_database_session)
    other_user = await add_new_user(test_database_session)

    # Act and assert
    with pytest.raises(IntegrityError, match="fk_reminders_letter_id_letters"):
        await add_and_flush(
            test_database_session, build_reminder(letter.id, other_user.id)
        )


async def test_foreign_key_of_a_reminder_names_letter_and_owner(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    foreign_key_definition = await read_constraint_definition(
        test_database_session, "fk_reminders_letter_id_letters"
    )

    # Assert
    assert foreign_key_definition == (
        "FOREIGN KEY (letter_id, user_id) REFERENCES letters(id, user_id) "
        "ON DELETE CASCADE"
    )


async def test_delete_of_all_letters_of_a_user_takes_their_reminders(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("H-04")

    # Arrange: rows of every status in two letters, and a letter of another user.
    reminder = await _add_reminder(test_database_session, ReminderStatus.SENT)
    second_letter = build_letter(reminder.user_id)
    await add_and_flush(test_database_session, second_letter)
    for day, status in enumerate((ReminderStatus.SCHEDULED, ReminderStatus.CANCELED)):
        await add_and_flush(
            test_database_session,
            build_reminder(
                second_letter.id,
                reminder.user_id,
                status,
                remind_on=date(2026, 12, 1 + day),
            ),
        )
    other_reminder = await _add_reminder(test_database_session)
    other_reminder_id = other_reminder.id

    # Act: the trigger for final rows must not stop the cascade.
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, delete(Letter).where(Letter.user_id == reminder.user_id)
    )

    # Assert
    assert sqlstate is None
    reminder_ids = await test_database_session.scalars(select(Reminder.id))
    assert reminder_ids.all() == [other_reminder_id]


@pytest.mark.parametrize("reminder_status", ["sent", "canceled"])
async def test_scheduled_reminder_becomes_final_and_sets_updated_at(
    test_database_session: AsyncSession, reminder_status: str
) -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Arrange: an old time, because `now()` stays the same in one transaction.
    old_time = datetime(2026, 1, 1, tzinfo=UTC)
    reminder = await _add_reminder(test_database_session, updated_at=old_time)

    # Act
    sqlstate = await _update_reminder(
        test_database_session,
        reminder,
        reminder_status=reminder_status,
        sent_at=INVENTED_SENT_TIME if reminder_status == "sent" else None,
    )

    # Assert
    assert sqlstate is None
    await test_database_session.refresh(reminder)
    assert reminder.reminder_status == reminder_status
    assert reminder.updated_at == await test_database_session.scalar(select(func.now()))


@pytest.mark.parametrize("reminder_status", ["sent", "canceled"])
@pytest.mark.parametrize(
    "changed_values",
    [
        {"reminder_status": "scheduled", "sent_at": None},
        {"reminder_status": "canceled", "sent_at": None},
        {"reminder_status": "sent", "sent_at": INVENTED_SENT_TIME},
        {"remind_on": OTHER_DAY},
    ],
    ids=["scheduled_again", "canceled", "sent", "other_day"],
)
async def test_final_reminder_cannot_be_changed(
    test_database_session: AsyncSession,
    reminder_status: str,
    changed_values: dict[str, object],
) -> None:
    allure.dynamic.story(TRIGGER_STORY)
    reminder = await _add_reminder(test_database_session, reminder_status)

    # Act
    sqlstate = await _update_reminder(test_database_session, reminder, **changed_values)

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    await test_database_session.refresh(reminder)
    assert reminder.reminder_status == reminder_status
    assert reminder.remind_on == INVENTED_REMINDER_DAY


async def test_reminders_table_has_its_checks_and_triggers(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TRIGGER_STORY)

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, TABLE_NAME
    )
    check_names = await read_check_names(test_database_session, TABLE_NAME)

    # Assert
    assert sorted(trigger_definitions) == [
        "CREATE TRIGGER reject_update_on_reminders "
        "BEFORE UPDATE ON public.reminders "
        "FOR EACH ROW WHEN ((old.reminder_status <> 'scheduled'::text)) "
        "EXECUTE FUNCTION reject_update()",
        "CREATE TRIGGER set_updated_at_on_reminders "
        "BEFORE UPDATE ON public.reminders "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    ]
    assert set(check_names) == {
        "ck_reminders_reminder_status_allowed_values",
        "ck_reminders_sent_at_set_exactly_when_sent",
    }


async def test_reminders_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(test_database_session, TABLE_NAME)

    # Assert
    assert index_definitions == [
        "CREATE INDEX ix_reminders_remind_on ON public.reminders "
        "USING btree (remind_on) WHERE (reminder_status = 'scheduled'::text)",
        "CREATE UNIQUE INDEX pk_reminders ON public.reminders USING btree (id)",
        "CREATE UNIQUE INDEX uq_reminders_letter_id_remind_on "
        "ON public.reminders USING btree (letter_id, remind_on)",
    ]


async def test_reminders_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, TABLE_NAME
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


def test_upgrade_revokes_reminder_rights_when_default_rights_are_open(
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Arrange: without open default rights, this test would pass even if the
    # migration revoked nothing (MEMORY D-205).
    with open_default_rights_at_revision(
        migrated_test_database_url, PREVIOUS_MIGRATION_REVISION_ID
    ) as alembic_configuration:
        # Act
        command.upgrade(alembic_configuration, "head")

        # Assert
        table_rights = asyncio.run(
            read_table_rights(migrated_test_database_url, f"public.{TABLE_NAME}")
        )
        assert table_rights == dict.fromkeys(DATA_API_ROLE_NAMES, False)
