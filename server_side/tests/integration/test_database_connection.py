"""Integration test: the engine really connects to the local test database."""

import allure
from pydantic import SecretStr
from sqlalchemy import func, select

from app.core.database import create_database_engine

pytestmark = [allure.feature("server")]

# The name from T-033 and ARCHITECTURE §9.2.
TEST_DATABASE_NAME = "behoerdenbrief_assistant_webapp_testdb"


async def test_database_engine_connects_to_test_database_when_url_is_set(
    test_database_url: SecretStr,
) -> None:
    # Arrange: the checked TestDB URL from `tests/conftest.py`.
    engine = create_database_engine(test_database_url)

    # Act: ask Postgres which database this connection uses.
    try:
        async with engine.connect() as connection:
            database_name = await connection.scalar(select(func.current_database()))
    finally:
        await engine.dispose()

    # Assert: the test database, never the development database.
    assert database_name == TEST_DATABASE_NAME
