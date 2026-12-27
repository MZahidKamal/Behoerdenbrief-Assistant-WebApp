"""API tests: random changes at the same moment end in the right state (MEMORY D-228).

Every round starts several changes of one user together, each in its own session.
Whatever their order was, the saved reminders must be exactly those of the saved
deadline and the saved days. A deadlock would raise an error and fail the test.
"""

import asyncio
import random
from collections import Counter
from datetime import date, timedelta
from uuid import UUID, uuid4

import allure
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.letters import service as letters_service
from app.features.letters.exceptions import LetterNotFoundError
from app.features.letters.models import Letter
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.features.users.notification_settings_service import (
    NotificationSettingsChange,
    change_notification_settings,
)
from app.features.users.repository import update_last_login_at
from tests.support.authenticated_requests import NOW, save_user
from tests.support.manual_clock import ManualClock
from tests.support.reminder_rows import (
    expect_reminders,
    read_reminders_in_session,
    save_letter_with_reminders,
)

pytestmark = [allure.feature("notifications")]

TODAY = NOW.date()
CLOCK = ManualClock(NOW)
ROUND_COUNT = 40
CHANGES_PER_ROUND = 6
LETTER_COUNT = 3


def _choose_deadline(generator: random.Random) -> date | None:
    if generator.random() < 0.2:
        return None
    return TODAY + timedelta(days=generator.randint(-2, 20))


async def _run_change(
    engine: AsyncEngine, user_id: UUID, letter_id: UUID, kind: str, seed: int
) -> str:
    generator = random.Random(seed)  # noqa: S311  (test data, no secret)
    try:
        async with create_session_factory(engine).begin() as session:
            # Like a real request: the first one of a day writes the user row.
            if generator.random() < 0.3:
                outdated_before = NOW + timedelta(seconds=1)
                await update_last_login_at(session, user_id, NOW, outdated_before)
            if kind == "days":
                await change_notification_settings(
                    session,
                    user_id,
                    NotificationSettingsChange(
                        reminder_email_enabled=generator.choice((True, False, None)),
                        reminder_push_enabled=None,
                        reminder_days_before_deadline=generator.sample(
                            range(1, 15), generator.randint(1, 5)
                        ),
                    ),
                    CLOCK,
                )
            elif kind == "deadline":
                await letters_service.update_letter(
                    session,
                    user_id=user_id,
                    letter_id=letter_id,
                    is_deadline_sent=True,
                    user_deadline=_choose_deadline(generator),
                    clock=CLOCK,
                )
            else:
                await session.execute(delete(Letter).where(Letter.id == letter_id))
    except LetterNotFoundError:
        return "deadline of a missing letter"
    return kind


async def _check_all_letters(engine: AsyncEngine, user_id: UUID) -> list[UUID]:
    async with create_session_factory(engine)() as session:
        user = await session.get_one(User, user_id)
        letters = (
            await session.scalars(select(Letter).where(Letter.user_id == user_id))
        ).all()
        for letter in letters:
            reminders = await read_reminders_in_session(session, letter.id)
            assert reminders == expect_reminders(
                {},
                letter.user_deadline or letter.extracted_deadline,
                user.reminder_days_before_deadline,
                TODAY,
            )
        return [letter.id for letter in letters]


async def test_random_changes_at_the_same_moment_give_the_final_state(
    test_database_engine: AsyncEngine,
) -> None:
    allure.dynamic.story("MEMORY D-228")
    generator = random.Random(318)  # noqa: S311  (test data, no secret)
    counts: Counter[str] = Counter()
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    letter_ids: list[UUID] = []

    for round_number in range(ROUND_COUNT):
        # Act: the first round has no letter at all.
        kinds = generator.choices(
            ("days", "deadline", "delete"), (4, 6, 1), k=CHANGES_PER_ROUND
        )
        results = await asyncio.gather(
            *(
                _run_change(
                    test_database_engine,
                    user_id,
                    generator.choice(letter_ids or [uuid4()]),
                    kind,
                    generator.randrange(2**32),
                )
                for kind in kinds
            )
        )
        counts.update(results)
        counts["days and deadline together"] += {"days", "deadline"} <= set(results)

        # Assert
        letter_ids = await _check_all_letters(test_database_engine, user_id)
        assert round_number > 0 or not letter_ids

        # Arrange the next round: a deleted letter gets a new one in its place.
        while len(letter_ids) < LETTER_COUNT:
            letter_ids.append(
                await save_letter_with_reminders(test_database_engine, user_id, {})
            )

    # Every case really occurred, so the test is not empty.
    assert len(counts) == 5
    assert min(counts.values()) >= 5, counts
