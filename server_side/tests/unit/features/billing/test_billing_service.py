"""Unit tests: the rules of `billing.service` that need no database."""

from datetime import UTC, datetime
from uuid import uuid4

import allure
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.billing.service import start_trial_if_eligible

pytestmark = [allure.feature("billing")]


async def test_trial_start_asks_no_database_for_an_earlier_account() -> None:
    allure.dynamic.story("ARCHITECTURE §7.8")

    # Arrange: this session has no engine, so every query would be an error.
    database_session = AsyncSession()

    # Act
    await start_trial_if_eligible(
        database_session,
        uuid4(),
        previous_user_id=uuid4(),
        completed_at=datetime(2026, 1, 5, 9, 0, tzinfo=UTC),
    )

    # Assert
    assert list(database_session.new) == []
