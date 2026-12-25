"""Integration tests: what all five billing tables have in common (T-202, T-203).

Row level security, the rights, the names of the checks, and the migrations
down and up, also when the tables have rows.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from uuid import uuid4

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import create_database_engine
from tests.factories.billing import (
    build_invoice,
    build_plan,
    build_plan_price,
    build_stripe_event,
    build_subscription,
)
from tests.factories.users import build_user
from tests.support.database_cleanup import empty_application_tables
from tests.support.database_rows import save_and_commit_rows
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import (
    open_default_rights_at_revision,
    read_relation_exists,
)
from tests.support.table_catalog import (
    DENY_ALL_ROW_LEVEL_SECURITY,
    read_check_names,
    read_model_check_names,
    read_row_level_security,
)

pytestmark = [allure.feature("billing")]

# In the order in which the migrations create the tables.
BILLING_TABLE_NAMES = (
    "plans",
    "plan_prices",
    "subscriptions",
    "invoices",
    "stripe_events",
)

# The migration just before `add_plans_table`.
PREVIOUS_MIGRATION_REVISION_ID = "fb81b5bbd5ca"


def _read_existing_table_names(database_url: SecretStr) -> list[str]:
    return [
        table_name
        for table_name in BILLING_TABLE_NAMES
        if asyncio.run(read_relation_exists(database_url, f"public.{table_name}"))
    ]


async def _save_one_row_in_each_table(database_url: SecretStr) -> None:
    user_id, subscription_id = uuid4(), uuid4()
    trial_plan_id, paid_plan_id, plan_price_id = uuid4(), uuid4(), uuid4()
    engine = create_database_engine(database_url)
    try:
        # An earlier test can leave an active trial plan, and only one is
        # allowed.
        async with engine.begin() as connection:
            await empty_application_tables(connection)

        # One after the other: without a relationship between the models, a
        # session does not know which row must come first.
        for row in (
            build_user(id=user_id),
            build_plan("trial", id=trial_plan_id),
            build_plan("paid", id=paid_plan_id),
            build_plan_price(paid_plan_id, "synced", id=plan_price_id),
            build_subscription(user_id, trial_plan_id, None, "expired"),
            build_subscription(
                user_id, paid_plan_id, plan_price_id, id=subscription_id
            ),
            build_invoice(user_id, subscription_id, "paid"),
            build_stripe_event(),
        ):
            await save_and_commit_rows(engine, row)
    finally:
        await engine.dispose()


@pytest.mark.parametrize("table_name", BILLING_TABLE_NAMES)
async def test_billing_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession, table_name: str
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, table_name
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


@pytest.mark.parametrize("table_name", BILLING_TABLE_NAMES)
async def test_check_names_of_billing_table_match_the_model(
    test_database_session: AsyncSession, table_name: str
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(test_database_session, table_name)

    # Assert: a table without any check would also be a mistake.
    assert database_check_names == read_model_check_names(table_name)
    assert database_check_names != []


def test_upgrade_revokes_billing_rights_when_default_rights_are_open(
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Arrange: without open default rights, this test would pass even if the
    # migrations revoked nothing (MEMORY D-205).
    with open_default_rights_at_revision(
        migrated_test_database_url, PREVIOUS_MIGRATION_REVISION_ID
    ) as alembic_configuration:
        # Act
        command.upgrade(alembic_configuration, "head")

        # Assert
        rights_by_table_name = {
            table_name: asyncio.run(
                read_table_rights(migrated_test_database_url, f"public.{table_name}")
            )
            for table_name in BILLING_TABLE_NAMES
        }
        no_rights = dict.fromkeys(DATA_API_ROLE_NAMES, False)
        assert rights_by_table_name == dict.fromkeys(BILLING_TABLE_NAMES, no_rights)


def test_each_downgrade_removes_only_its_own_table_when_it_has_rows(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Arrange
    asyncio.run(_save_one_row_in_each_table(migrated_test_database_url))
    tables_before = _read_existing_table_names(migrated_test_database_url)

    # Act: one step down after the other, the last table first.
    command.downgrade(alembic_configuration_at_head, "9600fe0359f9")
    tables_after_each_step = []
    for _ in BILLING_TABLE_NAMES:
        command.downgrade(alembic_configuration_at_head, "-1")
        tables_after_each_step.append(
            _read_existing_table_names(migrated_test_database_url)
        )
    command.upgrade(alembic_configuration_at_head, "head")

    # Assert
    all_tables = list(BILLING_TABLE_NAMES)
    assert tables_before == all_tables
    assert tables_after_each_step == [
        all_tables[:4],
        all_tables[:3],
        all_tables[:2],
        all_tables[:1],
        [],
    ]
    assert _read_existing_table_names(migrated_test_database_url) == all_tables


def test_migrations_run_down_to_base_and_up_when_billing_has_rows(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("RULES §9")

    # Arrange
    asyncio.run(_save_one_row_in_each_table(migrated_test_database_url))

    # Act and assert
    command.downgrade(alembic_configuration_at_head, "base")
    assert _read_existing_table_names(migrated_test_database_url) == []

    # Act and assert
    command.upgrade(alembic_configuration_at_head, "head")
    assert _read_existing_table_names(migrated_test_database_url) == list(
        BILLING_TABLE_NAMES
    )
