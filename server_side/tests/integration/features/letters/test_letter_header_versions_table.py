"""Integration tests: the table `letter_header_versions` (T-404) on the TestDB.

Most tests write rows through the model `LetterHeaderVersion` with a real
session, so the model and the migration are checked together. A refused row
must name its own constraint or give the error code of a trigger, so a test can
never pass because of another error.

The migration test is a normal `def` function, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import allure
import pytest
from alembic import command
from pydantic import JsonValue, SecretStr
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.core.encryption import (
    EncryptionKeys,
    decrypt_json_column_value,
    encrypt_json_column_value,
)
from app.features.letters.constants import LetterHeaderVersionSource
from app.features.letters.models import Letter, LetterHeaderVersion
from tests.factories.letters import (
    INVENTED_ENCRYPTED_VALUE,
    build_letter,
    build_letter_header_version,
    build_letter_header_version_column_values,
)
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import add_and_flush, add_new_letter, add_new_user
from tests.support.default_rights import (
    DATA_API_ROLE_NAMES,
    read_function_rights,
    read_table_rights,
)
from tests.support.migrations import open_default_rights_at_revision
from tests.support.table_catalog import (
    DENY_ALL_ROW_LEVEL_SECURITY,
    read_check_names,
    read_constraint_definition,
    read_index_definitions,
    read_row_level_security,
    read_trigger_definitions,
)

pytestmark = [allure.feature("letters")]

TABLE_STORY = "DATA_MODEL §3.5"
TRIGGER_STORY = "DATA_MODEL §9"

TABLE_NAME = "letter_header_versions"
TRIGGER_ERROR_SQLSTATE = "P0001"

# The migration just before `add_letter_header_versions_table`.
PREVIOUS_MIGRATION_REVISION_ID = "c81d4f07a2be"

CONFIRMED_AT = datetime(2026, 11, 3, 9, 0, tzinfo=UTC)

# The same length as `INVENTED_ENCRYPTED_VALUE`, with key version 2.
VALUE_WITH_NEW_KEY = b"\x02INVENTED ENCRYPTED BYTES"
VALUE_WITH_SAME_KEY = b"\x01INVENTED ENCRYPTED BYTES"

# A new value for each column that no update may ever change.
FIXED_COLUMN_CHANGES: dict[str, object] = {
    "id": text("gen_random_uuid()"),
    "letter_id": text("gen_random_uuid()"),
    "user_id": text("gen_random_uuid()"),
    "version_number": text("version_number + 1"),
    "version_source": "user",
    "created_at": text("created_at + interval '1 second'"),
}

ALLOWED_CHANGES: dict[str, dict[str, object]] = {
    "confirmation": {"confirmed_at": CONFIRMED_AT},
    "new_key": {"header_encrypted": VALUE_WITH_NEW_KEY},
}


async def _add_version(
    session: AsyncSession, **column_values: object
) -> LetterHeaderVersion:
    letter = await add_new_letter(session)
    version = build_letter_header_version(letter.id, letter.user_id, **column_values)
    await add_and_flush(session, version)
    return version


async def _update_version(
    session: AsyncSession, version: LetterHeaderVersion, **column_values: object
) -> str | None:
    # A plain UPDATE, because a session leaves out values that are equal. The
    # object `version` keeps its old values until the test refreshes it.
    return await get_sqlstate_of_statement(
        session,
        update(Base.metadata.tables[TABLE_NAME])
        .where(LetterHeaderVersion.id == version.id)
        .values(column_values),
    )


async def test_header_version_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    version = await _add_version(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert version.created_at == current_time
    assert version.confirmed_at is None
    assert version.header_encrypted == INVENTED_ENCRYPTED_VALUE


@pytest.mark.parametrize(
    "missing_column_name",
    ["letter_id", "user_id", "version_number", "version_source", "header_encrypted"],
)
async def test_insert_header_version_fails_when_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT with NULL in the column.
    letter = await add_new_letter(test_database_session)
    column_values = build_letter_header_version_column_values(
        letter.id, letter.user_id, confirmed_at=CONFIRMED_AT
    ) | {missing_column_name: None}

    # Act and assert
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(Base.metadata.tables[TABLE_NAME]).values(column_values)
        )


@pytest.mark.parametrize(
    ("version_source", "version_number", "confirmed_at"),
    [
        ("extracted", 1, None),
        ("extracted", 1, CONFIRMED_AT),
        ("user", 1, CONFIRMED_AT),
        ("user", 2, CONFIRMED_AT),
        ("case", 1, CONFIRMED_AT),
    ],
)
async def test_every_allowed_version_can_be_saved(
    test_database_session: AsyncSession,
    version_source: str,
    version_number: int,
    confirmed_at: datetime | None,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    version = await _add_version(
        test_database_session,
        version_source=version_source,
        version_number=version_number,
        confirmed_at=confirmed_at,
    )

    # Assert
    await test_database_session.refresh(version)
    assert version.version_source in set(LetterHeaderVersionSource)
    assert version.confirmed_at == confirmed_at


@pytest.mark.parametrize(
    ("changed_values", "constraint_name"),
    [
        (
            {"version_source": "admin", "confirmed_at": CONFIRMED_AT},
            "version_source_allowed_values",
        ),
        (
            {
                "version_source": "user",
                "version_number": 0,
                "confirmed_at": CONFIRMED_AT,
            },
            "version_number_at_least_one",
        ),
        ({"version_number": 2}, "extracted_is_version_one"),
        ({"version_source": "user"}, "only_extracted_is_unconfirmed"),
        ({"version_source": "case"}, "only_extracted_is_unconfirmed"),
    ],
    ids=[
        "unknown_source",
        "version_zero",
        "extracted_version_two",
        "unconfirmed_user_version",
        "unconfirmed_case_version",
    ],
)
async def test_check_refuses_a_wrong_version(
    test_database_session: AsyncSession,
    changed_values: dict[str, object],
    constraint_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert
    with pytest.raises(
        IntegrityError, match=f"ck_letter_header_versions_{constraint_name}"
    ):
        await _add_version(test_database_session, **changed_values)


async def test_same_version_number_twice_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange: the same number in another letter is no problem.
    await _add_version(test_database_session)
    version = await _add_version(test_database_session)

    # Act and assert
    with pytest.raises(
        IntegrityError, match="uq_letter_header_versions_letter_id_version_number"
    ):
        await add_and_flush(
            test_database_session,
            build_letter_header_version(version.letter_id, version.user_id),
        )


async def test_version_of_another_owner_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange: both rows exist, but this user does not own this letter.
    letter = await add_new_letter(test_database_session)
    other_user = await add_new_user(test_database_session)

    # Act and assert
    with pytest.raises(
        IntegrityError, match="fk_letter_header_versions_letter_id_letters"
    ):
        await add_and_flush(
            test_database_session,
            build_letter_header_version(letter.id, other_user.id),
        )


async def test_foreign_key_names_the_letter_with_its_owner(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    foreign_key_definition = await read_constraint_definition(
        test_database_session, "fk_letter_header_versions_letter_id_letters"
    )

    # Assert
    assert foreign_key_definition == (
        "FOREIGN KEY (letter_id, user_id) REFERENCES letters(id, user_id) "
        "ON DELETE CASCADE"
    )


async def test_extracted_version_can_be_confirmed_exactly_once(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TRIGGER_STORY)
    version = await _add_version(test_database_session)

    # Act and assert: the first confirmation works.
    first_error = await _update_version(
        test_database_session, version, confirmed_at=CONFIRMED_AT
    )
    assert first_error is None

    # Act and assert: later nobody can change or remove the time.
    for new_value in (CONFIRMED_AT + timedelta(seconds=1), None):
        next_error = await _update_version(
            test_database_session, version, confirmed_at=new_value
        )
        assert next_error == TRIGGER_ERROR_SQLSTATE
    await test_database_session.refresh(version)
    assert version.confirmed_at == CONFIRMED_AT


@pytest.mark.parametrize("version_source", ["user", "case"])
async def test_confirmation_of_other_sources_cannot_be_changed(
    test_database_session: AsyncSession, version_source: str
) -> None:
    allure.dynamic.story(TRIGGER_STORY)
    version = await _add_version(
        test_database_session, version_source=version_source, confirmed_at=CONFIRMED_AT
    )

    # Act
    sqlstate = await _update_version(
        test_database_session, version, confirmed_at=CONFIRMED_AT + timedelta(days=1)
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


@pytest.mark.parametrize("confirmed_at", [None, CONFIRMED_AT])
async def test_header_can_be_encrypted_again_with_a_new_key(
    test_database_session: AsyncSession, confirmed_at: datetime | None
) -> None:
    allure.dynamic.story("SECURITY §5.3")

    # Arrange: a header that is really encrypted with key version 1. The keys
    # are invented.
    header: JsonValue = {"sender": {"officer_name": "Frau Beispiel"}, "deadlines": []}
    old_keys = EncryptionKeys(keys_by_version={1: b"1" * 32}, current_version=1)
    new_keys = EncryptionKeys(
        keys_by_version={1: b"1" * 32, 2: b"2" * 32}, current_version=2
    )
    version_id = uuid4()
    column = (TABLE_NAME, "header_encrypted", version_id)
    version = await _add_version(
        test_database_session,
        id=version_id,
        header_encrypted=encrypt_json_column_value(header, *column, old_keys),
        confirmed_at=confirmed_at,
    )

    # Act: read with the old key, write with the new one.
    decrypted_header = decrypt_json_column_value(
        version.header_encrypted, *column, new_keys
    )
    new_value = encrypt_json_column_value(decrypted_header, *column, new_keys)
    sqlstate = await _update_version(
        test_database_session, version, header_encrypted=new_value
    )

    # Assert
    assert sqlstate is None
    await test_database_session.refresh(version)
    assert version.header_encrypted == new_value
    assert version.header_encrypted[0] == 2
    assert (
        decrypt_json_column_value(version.header_encrypted, *column, new_keys) == header
    )
    assert version.confirmed_at == confirmed_at

    # Act and assert: another header with the same key is refused, also when
    # its text has the same length.
    changed_header: JsonValue = {
        "sender": {"officer_name": "Herr Beispiel"},
        "deadlines": [],
    }
    changed_value = encrypt_json_column_value(changed_header, *column, new_keys)
    assert len(changed_value or b"") == len(version.header_encrypted)
    refused_sqlstate = await _update_version(
        test_database_session, version, header_encrypted=changed_value
    )
    assert refused_sqlstate == TRIGGER_ERROR_SQLSTATE
    await test_database_session.refresh(version)
    assert version.header_encrypted == new_value


@pytest.mark.parametrize(
    "changed_values",
    [
        {"header_encrypted": VALUE_WITH_SAME_KEY},
        {"header_encrypted": VALUE_WITH_NEW_KEY + b"x"},
        {"header_encrypted": VALUE_WITH_NEW_KEY[:-1]},
        {"header_encrypted": b""},
        {"header_encrypted": None},
        {"header_encrypted": VALUE_WITH_NEW_KEY, "confirmed_at": CONFIRMED_AT},
        {"header_encrypted": VALUE_WITH_SAME_KEY, "confirmed_at": CONFIRMED_AT},
        {"header_encrypted": INVENTED_ENCRYPTED_VALUE},
    ],
    ids=[
        "same_key",
        "longer_value",
        "shorter_value",
        "empty_value",
        "null",
        "new_key_and_confirmation",
        "changed_header_and_confirmation",
        "nothing_changes",
    ],
)
async def test_trigger_refuses_every_other_change_of_the_header(
    test_database_session: AsyncSession, changed_values: dict[str, object]
) -> None:
    allure.dynamic.story(TRIGGER_STORY)
    version = await _add_version(test_database_session)

    # Act
    sqlstate = await _update_version(test_database_session, version, **changed_values)

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    await test_database_session.refresh(version)
    assert version.header_encrypted == INVENTED_ENCRYPTED_VALUE
    assert version.confirmed_at is None


@pytest.mark.parametrize("allowed_change", [None, "confirmation", "new_key"])
@pytest.mark.parametrize("column_name", list(FIXED_COLUMN_CHANGES))
async def test_trigger_refuses_a_change_of_every_fixed_column(
    test_database_session: AsyncSession, column_name: str, allowed_change: str | None
) -> None:
    allure.dynamic.story(TRIGGER_STORY)

    # Arrange: alone, and hidden in an update that would be allowed.
    version = await _add_version(test_database_session)
    changed_values = {column_name: FIXED_COLUMN_CHANGES[column_name]} | (
        ALLOWED_CHANGES[allowed_change] if allowed_change else {}
    )

    # Act
    sqlstate = await _update_version(test_database_session, version, **changed_values)

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


def test_trigger_tests_know_every_column_of_the_table() -> None:
    allure.dynamic.story(TRIGGER_STORY)

    # A new column must also go into the trigger function and the tests above.
    column_names = {column.name for column in Base.metadata.tables[TABLE_NAME].columns}
    assert column_names == {*FIXED_COLUMN_CHANGES, "header_encrypted", "confirmed_at"}


async def test_version_alone_cannot_be_deleted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TRIGGER_STORY)
    version = await _add_version(test_database_session)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        delete(LetterHeaderVersion).where(LetterHeaderVersion.id == version.id),
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


async def test_delete_of_all_letters_of_a_user_takes_their_versions(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("H-04")

    # Arrange: two letters of one user, and one letter of another user.
    version = await _add_version(test_database_session)
    second_letter = build_letter(version.user_id)
    await add_and_flush(test_database_session, second_letter)
    await add_and_flush(
        test_database_session,
        build_letter_header_version(second_letter.id, version.user_id),
    )
    other_version = await _add_version(test_database_session)
    other_version_id = other_version.id

    # Act: the deletion of an account keeps the row in `users` and deletes the
    # letters.
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, delete(Letter).where(Letter.user_id == version.user_id)
    )

    # Assert
    assert sqlstate is None
    version_ids = await test_database_session.scalars(select(LetterHeaderVersion.id))
    assert version_ids.all() == [other_version_id]


async def test_header_versions_table_has_its_checks_and_triggers(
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
        "CREATE TRIGGER reject_header_version_change_on_letter_header_versions "
        "BEFORE UPDATE ON public.letter_header_versions "
        "FOR EACH ROW EXECUTE FUNCTION reject_header_version_change()",
        "CREATE TRIGGER reject_header_version_delete_on_letter_header_versions "
        "BEFORE DELETE ON public.letter_header_versions "
        "FOR EACH ROW EXECUTE FUNCTION reject_header_version_delete()",
    ]
    assert set(check_names) == {
        "ck_letter_header_versions_version_source_allowed_values",
        "ck_letter_header_versions_version_number_at_least_one",
        "ck_letter_header_versions_extracted_is_version_one",
        "ck_letter_header_versions_only_extracted_is_unconfirmed",
    }


async def test_header_versions_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(test_database_session, TABLE_NAME)

    # Assert
    assert index_definitions == [
        "CREATE UNIQUE INDEX pk_letter_header_versions "
        "ON public.letter_header_versions USING btree (id)",
        "CREATE UNIQUE INDEX uq_letter_header_versions_id_letter_id "
        "ON public.letter_header_versions USING btree (id, letter_id)",
        "CREATE UNIQUE INDEX uq_letter_header_versions_letter_id_version_number "
        "ON public.letter_header_versions USING btree (letter_id, version_number)",
    ]


async def test_header_versions_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, TABLE_NAME
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


def test_upgrade_revokes_all_rights_when_default_rights_are_open(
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
        no_rights = dict.fromkeys(DATA_API_ROLE_NAMES, False)
        assert (
            asyncio.run(
                read_table_rights(migrated_test_database_url, f"public.{TABLE_NAME}")
            )
            == no_rights
        )
        for function_signature in (
            "public.reject_header_version_change()",
            "public.reject_header_version_delete()",
        ):
            function_rights = asyncio.run(
                read_function_rights(migrated_test_database_url, function_signature)
            )
            assert function_rights == no_rights, function_signature
