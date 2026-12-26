"""Fixtures for the integration tests of the `replies` feature."""

from collections.abc import AsyncIterator

import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_database_engine


@pytest.fixture
async def engine(migrated_test_database_url: SecretStr) -> AsyncIterator[AsyncEngine]:
    """Give an engine for tests that need more than one connection.

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.

    Yields:
        The engine. It is closed after the test.
    """
    engine = create_database_engine(migrated_test_database_url)
    try:
        yield engine
    finally:
        await engine.dispose()
