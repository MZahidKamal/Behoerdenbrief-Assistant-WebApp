"""Integration tests: the table `transactions` (T-143) on the TestDB.

Most tests write rows through the model `Transaction` with a real session, so
the model and the migration are checked together. A refused statement must name
its own constraint or give its own error code, so a test can never pass because
of another error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import func, insert, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.transactions.constants import TransactionKind, TransactionStatus
from app.features.transactions.models import Transaction
from tests.factories.authorities import build_authority
from tests.factories.transactions import (
    build_transaction,
    build_transaction_column_values,
)
from tests.support.database_cleanup import empty_application_tables
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import add_and_flush, add_new_letter, add_new_user
from tests.support.default_rights import (
    DATA_API_ROLE_NAMES,
    read_function_rights,
    read_sequence_rights,
    read_table_rights,
)
from tests.support.migrations import (
    open_default_rights_at_revision,
    read_relation_exists,
)
from tests.support.table_catalog import (
    DENY_ALL_ROW_LEVEL_SECURITY,
    read_allowed_values_of_check,
    read_check_names,
    read_constraint_definition,
    read_index_definitions,
    read_model_check_names,
    read_row_level_security,
    read_trigger_definitions,
)

pytestmark = [allure.feature("transactions")]

# The migration just before `add_transactions_table`.
PREVIOUS_MIGRATION_REVISION_ID = "9931febd65f9"

# The names, as the migration writes them.
TRANSACTION_NUMBER_SEQUENCE_NAME = "public.transactions_transaction_number_sequence"
REJECT_DELETE_FUNCTION_SIGNATURE = "public.reject_delete()"

# Error codes of Postgres.
TRIGGER_ERROR_SQLSTATE = "P0001"
FOREIGN_KEY_VIOLATION_SQLSTATE = "23503"
CHECK_VIOLATION_SQLSTATE = "23514"

# An invented time of the first download.
INVENTED_COMPLETION_TIME = datetime(2026, 1, 16, 9, 30, tzinfo=UTC)

# Every index of the table, as Postgres writes it (DATA_MODEL §7).
EXPECTED_TRANSACTIONS_INDEX_DEFINITIONS = [
    "CREATE INDEX ix_transactions_authority_id "
    "ON public.transactions USING btree (authority_id)",
    "CREATE INDEX ix_transactions_started_at "
    "ON public.transactions USING btree (started_at)",
    "CREATE INDEX ix_transactions_user_id_authority_id_started_at "
    "ON public.transactions USING btree (user_id, authority_id, started_at)",
    "CREATE INDEX ix_transactions_user_id_started_at "
    "ON public.transactions USING btree (user_id, started_at)",
    "CREATE UNIQUE INDEX pk_transactions ON public.transactions USING btree (id)",
    "CREATE UNIQUE INDEX uq_transactions_letter_id "
    "ON public.transactions USING btree (letter_id)",
    "CREATE UNIQUE INDEX uq_transactions_transaction_number "
    "ON public.transactions USING btree (transaction_number)",
]


async def _add_transaction(
    session: AsyncSession, **column_values: object
) -> Transaction:
    user = await add_new_user(session)
    transaction = build_transaction(user.id, **column_values)
    await add_and_flush(session, transaction)
    return transaction


async def _count_transactions(session: AsyncSession) -> int:
    count_result = await session.execute(select(func.count()).select_from(Transaction))
    return count_result.scalar_one()


async def _build_transaction_number_at(
    session: AsyncSession, given_time: datetime
) -> str:
    # The time of the database cannot be set. So we take the real default of
    # the column from the catalog and put the given time in place of `now()`.
    default_expression = str(
        await session.scalar(
            text(
                "SELECT pg_get_expr(pg_attrdef.adbin, pg_attrdef.adrelid) "
                "FROM pg_attrdef JOIN pg_attribute "
                "ON pg_attribute.attrelid = pg_attrdef.adrelid "
                "AND pg_attribute.attnum = pg_attrdef.adnum "
                "WHERE pg_attrdef.adrelid = 'public.transactions'::regclass "
                "AND pg_attribute.attname = 'transaction_number'"
            )
        )
    )
    assert default_expression.count("now()") == 1

    expression_at_given_time = default_expression.replace(
        "now()", "CAST(:given_time AS timestamptz)"
    )
    return str(
        await session.scalar(
            text(f"SELECT {expression_at_given_time}"), {"given_time": given_time}
        )
    )


async def test_transaction_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Act
    transaction = await _add_transaction(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(transaction.id, UUID)
    assert transaction.created_at == current_time
    assert transaction.updated_at == current_time
    assert transaction.authority_id is None
    assert transaction.letter_id is None
    assert transaction.completed_at is None


@pytest.mark.parametrize(
    "missing_column_name",
    ["user_id", "transaction_kind", "transaction_status", "started_at"],
)
async def test_insert_transaction_fails_when_required_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Arrange: a plain INSERT without the column.
    user = await add_new_user(test_database_session)
    column_values = build_transaction_column_values(user.id)
    del column_values[missing_column_name]
    transactions_table = Base.metadata.tables["transactions"]

    # Act and assert: none of these columns has a default (MEMORY D-216).
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(transactions_table).values(column_values)
        )


async def test_transaction_number_has_berlin_year_and_counts_up(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Act: the cleanup before each test started the sequence again.
    first_transaction = await _add_transaction(test_database_session)
    second_transaction = await _add_transaction(test_database_session)

    # Assert
    berlin_year = first_transaction.created_at.astimezone(
        ZoneInfo("Europe/Berlin")
    ).year
    assert first_transaction.transaction_number == f"TX-{berlin_year}-000001"
    assert second_transaction.transaction_number == f"TX-{berlin_year}-000002"


@pytest.mark.parametrize(
    ("given_time", "expected_number"),
    [
        (datetime(2026, 12, 31, 22, 59, 59, tzinfo=UTC), "TX-2026-000001"),
        (datetime(2026, 12, 31, 23, 0, 0, tzinfo=UTC), "TX-2027-000001"),
    ],
    ids=["last_second_of_the_year", "first_second_of_the_year"],
)
async def test_transaction_number_year_changes_at_new_year_in_berlin(
    test_database_session: AsyncSession, given_time: datetime, expected_number: str
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Act: Berlin is one hour ahead of UTC in winter.
    transaction_number = await _build_transaction_number_at(
        test_database_session, given_time
    )

    # Assert
    assert transaction_number == expected_number


async def test_transaction_number_is_999999_when_sequence_is_near_its_end(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange
    await test_database_session.execute(
        text("SELECT setval('public.transactions_transaction_number_sequence', 999998)")
    )

    # Act
    transaction = await _add_transaction(test_database_session)

    # Assert
    assert transaction.transaction_number.endswith("-999999")


async def test_insert_transaction_fails_when_number_sequence_is_at_its_end(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: the next number would be 1000000.
    await test_database_session.execute(
        text("SELECT setval('public.transactions_transaction_number_sequence', 999999)")
    )

    # Act and assert: an error, never a cut or a used number.
    with pytest.raises(DBAPIError, match="reached maximum value of sequence"):
        await _add_transaction(test_database_session)


@pytest.mark.parametrize(
    "transaction_number",
    ["TX-2026-12345", "TX-2026-1234567", "TX-26-000001", "tx-2026-000001", "C-000001"],
)
async def test_transaction_number_rejects_wrong_format(
    test_database_session: AsyncSession, transaction_number: str
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Act and assert
    with pytest.raises(
        IntegrityError, match="ck_transactions_transaction_number_format"
    ):
        await _add_transaction(
            test_database_session, transaction_number=transaction_number
        )


async def test_insert_transaction_fails_when_transaction_number_is_used(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    number = "TX-2026-000500"
    await _add_transaction(test_database_session, transaction_number=number)

    # Act and assert
    with pytest.raises(IntegrityError, match="uq_transactions_transaction_number"):
        await _add_transaction(test_database_session, transaction_number=number)


async def test_insert_transaction_fails_when_letter_already_has_one(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    letter = await add_new_letter(test_database_session)
    await _add_transaction(test_database_session, letter_id=letter.id)

    # Act and assert
    with pytest.raises(IntegrityError, match="uq_transactions_letter_id"):
        await _add_transaction(test_database_session, letter_id=letter.id)


@pytest.mark.parametrize("transaction_kind", list(TransactionKind))
async def test_transaction_kind_accepts_every_allowed_value(
    test_database_session: AsyncSession, transaction_kind: TransactionKind
) -> None:
    allure.dynamic.story("C-04")

    # Arrange
    user = await add_new_user(test_database_session)
    statement = insert(Transaction).values(
        build_transaction_column_values(user.id, transaction_kind=transaction_kind)
    )

    # Act
    sqlstate = await get_sqlstate_of_statement(test_database_session, statement)

    # Assert
    assert sqlstate is None


@pytest.mark.parametrize(
    ("column_name", "allowed_values"),
    [("transaction_kind", TransactionKind), ("transaction_status", TransactionStatus)],
    ids=["transaction_kind", "transaction_status"],
)
async def test_allowed_values_of_database_match_the_constants(
    test_database_session: AsyncSession,
    column_name: str,
    allowed_values: type[TransactionKind] | type[TransactionStatus],
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, f"ck_transactions_{column_name}_allowed_values"
    )

    # Assert
    assert database_values == sorted(allowed_values)


@pytest.mark.parametrize("column_name", ["transaction_kind", "transaction_status"])
async def test_insert_transaction_fails_when_fixed_value_is_unknown(
    test_database_session: AsyncSession, column_name: str
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Act and assert
    with pytest.raises(
        IntegrityError, match=f"ck_transactions_{column_name}_allowed_values"
    ):
        await _add_transaction(test_database_session, **{column_name: "unknown"})


@pytest.mark.parametrize(
    ("transaction_status", "completed_at", "expected_sqlstate"),
    [
        (TransactionStatus.STARTED, None, None),
        (TransactionStatus.FAILED, None, None),
        (TransactionStatus.COMPLETED, INVENTED_COMPLETION_TIME, None),
        (TransactionStatus.STARTED, INVENTED_COMPLETION_TIME, CHECK_VIOLATION_SQLSTATE),
        (TransactionStatus.FAILED, INVENTED_COMPLETION_TIME, CHECK_VIOLATION_SQLSTATE),
        (TransactionStatus.COMPLETED, None, CHECK_VIOLATION_SQLSTATE),
    ],
    ids=[
        "started_without_time",
        "failed_without_time",
        "completed_with_time",
        "started_with_time",
        "failed_with_time",
        "completed_without_time",
    ],
)
async def test_completed_at_is_set_exactly_when_status_is_completed(
    test_database_session: AsyncSession,
    transaction_status: TransactionStatus,
    completed_at: datetime | None,
    expected_sqlstate: str | None,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    user = await add_new_user(test_database_session)
    statement = insert(Transaction).values(
        build_transaction_column_values(
            user.id, transaction_status=transaction_status, completed_at=completed_at
        )
    )

    # Act
    sqlstate = await get_sqlstate_of_statement(test_database_session, statement)

    # Assert
    assert sqlstate == expected_sqlstate


@pytest.mark.parametrize(
    ("column_name", "referred_table_name"),
    [("user_id", "users"), ("authority_id", "authorities")],
    ids=["user_id", "authority_id"],
)
async def test_insert_transaction_fails_when_parent_row_is_unknown(
    test_database_session: AsyncSession, column_name: str, referred_table_name: str
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange: an id that no parent row has.
    user = await add_new_user(test_database_session)
    column_values = build_transaction_column_values(user.id) | {column_name: uuid4()}

    # Act and assert
    with pytest.raises(
        IntegrityError, match=f"fk_transactions_{column_name}_{referred_table_name}"
    ):
        await add_and_flush(test_database_session, Transaction(**column_values))


@pytest.mark.parametrize("parent_table_name", ["users", "authorities"])
async def test_delete_parent_row_is_refused_when_transaction_exists(
    test_database_session: AsyncSession, parent_table_name: str
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange: the only user and the only authority belong to the transaction.
    authority = build_authority()
    await add_and_flush(test_database_session, authority)
    await _add_transaction(test_database_session, authority_id=authority.id)
    parent_table = Base.metadata.tables[parent_table_name]

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, parent_table.delete()
    )

    # Assert
    assert sqlstate == FOREIGN_KEY_VIOLATION_SQLSTATE


@pytest.mark.parametrize(
    ("column_name", "referred_table_name"),
    [("user_id", "users"), ("authority_id", "authorities")],
    ids=["user_id", "authority_id"],
)
async def test_foreign_keys_of_transactions_use_restrict(
    test_database_session: AsyncSession, column_name: str, referred_table_name: str
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    foreign_key_definition = await read_constraint_definition(
        test_database_session, f"fk_transactions_{column_name}_{referred_table_name}"
    )

    # Assert: RESTRICT, not the default NO ACTION.
    assert foreign_key_definition == (
        f"FOREIGN KEY ({column_name}) REFERENCES {referred_table_name}(id) "
        "ON DELETE RESTRICT"
    )


async def test_update_transaction_sets_updated_at_to_current_time(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: a row with an old time in both columns.
    old_time = datetime(2000, 1, 1, tzinfo=UTC)
    transaction = await _add_transaction(
        test_database_session, created_at=old_time, updated_at=old_time
    )

    # Act: the UPDATE does not set `updated_at`; the trigger must do it.
    transaction.transaction_status = TransactionStatus.FAILED
    await test_database_session.flush()

    # Assert
    current_time = await test_database_session.scalar(select(func.now()))
    assert transaction.updated_at == current_time
    assert transaction.created_at == old_time


async def test_delete_transaction_is_refused_when_one_row_is_deleted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    transaction = await _add_transaction(test_database_session)
    statement = text("DELETE FROM public.transactions WHERE id = :row_id").bindparams(
        row_id=transaction.id
    )

    # Act
    sqlstate = await get_sqlstate_of_statement(test_database_session, statement)

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await _count_transactions(test_database_session) == 1


async def test_delete_transaction_is_refused_when_many_rows_are_deleted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    for _ in range(3):
        await _add_transaction(test_database_session)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, text("DELETE FROM public.transactions")
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await _count_transactions(test_database_session) == 3


async def test_delete_transaction_error_names_the_table(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    await _add_transaction(test_database_session)

    # Act and assert
    with pytest.raises(DBAPIError, match="transactions rows are never deleted"):
        await test_database_session.execute(text("DELETE FROM public.transactions"))


async def test_cleanup_empties_transactions_and_restarts_the_numbers(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("ARCHITECTURE §9.2")

    # Arrange
    await _add_transaction(test_database_session)
    connection = await test_database_session.connection()

    # Act: the cleanup uses TRUNCATE, which fires no DELETE trigger.
    await empty_application_tables(connection)

    # Assert: only a sequence owned by the column starts again.
    assert await _count_transactions(test_database_session) == 0
    transaction = await _add_transaction(test_database_session)
    assert transaction.transaction_number.endswith("-000001")


async def test_transactions_table_has_the_triggers_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "transactions"
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER reject_delete_on_transactions "
        "BEFORE DELETE ON public.transactions "
        "FOR EACH ROW EXECUTE FUNCTION reject_delete()",
        "CREATE TRIGGER set_updated_at_on_transactions "
        "BEFORE UPDATE ON public.transactions "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    ]


async def test_transactions_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(
        test_database_session, "transactions"
    )

    # Assert
    assert index_definitions == EXPECTED_TRANSACTIONS_INDEX_DEFINITIONS


async def test_transactions_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, "transactions"
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_of_transactions_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(test_database_session, "transactions")

    # Assert
    assert database_check_names == read_model_check_names("transactions")


def test_upgrade_revokes_transactions_rights_when_default_rights_are_open(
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

        # Assert: no Data API role has a right on any of the new objects.
        no_rights = dict.fromkeys(DATA_API_ROLE_NAMES, False)
        assert (
            asyncio.run(
                read_table_rights(migrated_test_database_url, "public.transactions")
            )
            == no_rights
        )
        assert (
            asyncio.run(
                read_sequence_rights(
                    migrated_test_database_url, TRANSACTION_NUMBER_SEQUENCE_NAME
                )
            )
            == no_rights
        )
        assert (
            asyncio.run(
                read_function_rights(
                    migrated_test_database_url, REJECT_DELETE_FUNCTION_SIGNATURE
                )
            )
            == no_rights
        )


def test_downgrade_removes_transactions_and_upgrade_creates_it_again(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    def read_which_objects_exist() -> list[bool]:
        return [
            asyncio.run(read_relation_exists(migrated_test_database_url, relation_name))
            for relation_name in (
                "public.transactions",
                TRANSACTION_NUMBER_SEQUENCE_NAME,
            )
        ]

    # Act and assert: the table and its sequence are gone.
    command.downgrade(alembic_configuration_at_head, PREVIOUS_MIGRATION_REVISION_ID)
    assert read_which_objects_exist() == [False, False]

    # Act and assert: a left-over function would make this upgrade fail.
    command.upgrade(alembic_configuration_at_head, "head")
    assert read_which_objects_exist() == [True, True]
