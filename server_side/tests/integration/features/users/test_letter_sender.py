"""Integration tests: the sender data of a German letter from an account (T-263)."""

from uuid import uuid4

import allure
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.users import repository
from app.features.users.service import get_letter_sender
from tests.support.database_rows import add_and_flush
from tests.support.encrypted_account_rows import (
    FIRST_ADDRESS,
    FIRST_IDENTITY,
    TEST_ENCRYPTION_KEYS,
    build_user_with_encrypted_values,
)

pytestmark = [allure.feature("users")]

SENDER_STORY = "SECURITY §9.1"


async def test_letter_sender_has_only_the_five_decrypted_values(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SENDER_STORY)
    user = build_user_with_encrypted_values(FIRST_IDENTITY, FIRST_ADDRESS)
    await add_and_flush(test_database_session, user)

    sender = await get_letter_sender(
        test_database_session,
        user.id,
        TEST_ENCRYPTION_KEYS,
        users_repository=repository,
    )

    # No customer number: it is never printed (PRD A-05).
    assert sender.model_dump() == {
        "first_name": "Rahim",
        "last_name": "Uddin",
        "address_line": "Musterstraße 1",
        "postal_code": "10115",
        "city": "Berlin",
    }
    for value in sender.model_dump().values():
        assert value not in f"{sender} {sender!r}"


async def test_letter_sender_of_an_incomplete_profile_has_no_address(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SENDER_STORY)
    user = build_user_with_encrypted_values(FIRST_IDENTITY, None)
    await add_and_flush(test_database_session, user)

    sender = await get_letter_sender(
        test_database_session,
        user.id,
        TEST_ENCRYPTION_KEYS,
        users_repository=repository,
    )

    assert sender.model_dump() == {
        "first_name": "Rahim",
        "last_name": "Uddin",
        "address_line": None,
        "postal_code": None,
        "city": None,
    }


async def test_letter_sender_of_an_unknown_account_is_an_error(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SENDER_STORY)

    with pytest.raises(RuntimeError, match=r"The account has no database row\."):
        await get_letter_sender(
            test_database_session,
            uuid4(),
            TEST_ENCRYPTION_KEYS,
            users_repository=repository,
        )
