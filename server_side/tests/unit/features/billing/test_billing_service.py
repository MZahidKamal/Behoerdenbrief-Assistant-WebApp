"""Unit tests: the trial hook of `billing.service` (T-093)."""

from uuid import uuid4

import allure
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.billing.service import start_trial_if_eligible

pytestmark = [allure.feature("billing")]


async def test_start_trial_if_eligible_changes_nothing_until_trial_task() -> None:
    allure.dynamic.story("ARCHITECTURE §7.8")

    # Arrange: the session is never connected; T-205 fills the hook.
    database_session = AsyncSession()

    # Act
    await start_trial_if_eligible(database_session, uuid4())

    # Assert
    assert list(database_session.new) == []
    assert list(database_session.dirty) == []
