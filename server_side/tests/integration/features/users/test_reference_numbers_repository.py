"""Integration tests for the reference number queries on the TestDB."""

from uuid import uuid4

import allure
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.users.models import UserAuthorityReferenceNumber
from app.features.users.repository import (
    DecryptedReferenceNumber,
    create_reference_number,
    list_decrypted_reference_numbers_by_user_id,
)
from tests.factories.authorities import build_authority
from tests.support.database_rows import add_and_flush, add_new_user
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.reference_number_rows import (
    build_reference_number_with_encrypted_value,
    decrypt_stored_reference_number,
)

pytestmark = [allure.feature("users")]

REFERENCE_NUMBER_STORY = "API_DESIGN §4.3"


async def test_create_reference_number_stores_value_that_decrypts_with_row_id(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    user = await add_new_user(test_database_session)
    authority = build_authority()
    await add_and_flush(test_database_session, authority)
    user_id = user.id
    authority_id = authority.id

    # Act
    created_reference_number = await create_reference_number(
        test_database_session,
        user_id=user_id,
        authority_id=authority_id,
        reference_label="Versichertennummer",
        reference_number="A123456789",
        encryption_keys=TEST_ENCRYPTION_KEYS,
    )
    await test_database_session.commit()
    test_database_session.expunge_all()

    # Assert: the stored bytes hide the number, and they decrypt with the
    # written-out table and column names and the row id.
    assert created_reference_number is not None
    stored_row = await test_database_session.get(
        UserAuthorityReferenceNumber, created_reference_number.id
    )
    assert stored_row is not None
    assert stored_row.user_id == user_id
    assert stored_row.authority_id == authority_id
    assert stored_row.reference_label == "Versichertennummer"
    assert b"A123456789" not in stored_row.reference_number_encrypted
    stored_reference_number = decrypt_stored_reference_number(
        stored_row, TEST_ENCRYPTION_KEYS
    )
    assert stored_reference_number == "A123456789"
    assert created_reference_number == DecryptedReferenceNumber(
        id=stored_row.id,
        authority_id=authority_id,
        reference_label="Versichertennummer",
        reference_number="A123456789",
        updated_at=stored_row.updated_at,
    )


async def test_create_reference_number_returns_none_for_same_authority(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: the user has a number for this authority already.
    user = await add_new_user(test_database_session)
    authority = build_authority()
    await add_and_flush(test_database_session, authority)
    existing_reference_number = build_reference_number_with_encrypted_value(
        user.id, authority.id, "A123456789", TEST_ENCRYPTION_KEYS
    )
    await add_and_flush(test_database_session, existing_reference_number)

    # Act
    created_reference_number = await create_reference_number(
        test_database_session,
        user_id=user.id,
        authority_id=authority.id,
        reference_label="Versichertennummer",
        reference_number="B987654321",
        encryption_keys=TEST_ENCRYPTION_KEYS,
    )

    # Assert
    assert created_reference_number is None


async def test_create_reference_number_keeps_session_usable_after_duplicate(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: the user has a number for this authority already.
    user = await add_new_user(test_database_session)
    authority = build_authority()
    await add_and_flush(test_database_session, authority)
    existing_reference_number = build_reference_number_with_encrypted_value(
        user.id, authority.id, "A123456789", TEST_ENCRYPTION_KEYS
    )
    await add_and_flush(test_database_session, existing_reference_number)
    await create_reference_number(
        test_database_session,
        user_id=user.id,
        authority_id=authority.id,
        reference_label="Versichertennummer",
        reference_number="B987654321",
        encryption_keys=TEST_ENCRYPTION_KEYS,
    )

    # A flush error without a savepoint leaves the session inactive.
    assert test_database_session.is_active

    # Act
    reference_number_count = await test_database_session.scalar(
        select(func.count()).select_from(UserAuthorityReferenceNumber)
    )

    # Assert: only the savepoint was undone; the session still answers.
    assert reference_number_count == 1


async def test_create_reference_number_raises_for_unknown_authority(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    user = await add_new_user(test_database_session)

    # Act and assert: the foreign key error is not taken for a duplicate.
    with pytest.raises(IntegrityError):
        await create_reference_number(
            test_database_session,
            user_id=user.id,
            authority_id=uuid4(),
            reference_label="Versichertennummer",
            reference_number="A123456789",
            encryption_keys=TEST_ENCRYPTION_KEYS,
        )


async def test_list_decrypted_reference_numbers_returns_only_own_numbers(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: two users with a number at the same authority.
    own_user_id = (await add_new_user(test_database_session)).id
    other_user_id = (await add_new_user(test_database_session)).id
    authority = build_authority()
    await add_and_flush(test_database_session, authority)
    authority_id = authority.id
    own_reference_number = build_reference_number_with_encrypted_value(
        own_user_id, authority_id, "A123456789", TEST_ENCRYPTION_KEYS
    )
    other_reference_number = build_reference_number_with_encrypted_value(
        other_user_id, authority_id, "B987654321", TEST_ENCRYPTION_KEYS
    )
    test_database_session.add_all([own_reference_number, other_reference_number])
    await test_database_session.commit()
    expected_reference_number = DecryptedReferenceNumber(
        id=own_reference_number.id,
        authority_id=authority_id,
        reference_label=own_reference_number.reference_label,
        reference_number="A123456789",
        updated_at=own_reference_number.updated_at,
    )
    test_database_session.expunge_all()

    # Act
    reference_numbers = await list_decrypted_reference_numbers_by_user_id(
        test_database_session, own_user_id, TEST_ENCRYPTION_KEYS
    )

    # Assert
    assert reference_numbers == [expected_reference_number]


async def test_list_decrypted_reference_numbers_without_numbers_returns_empty(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    user_id = (await add_new_user(test_database_session)).id

    # Act
    reference_numbers = await list_decrypted_reference_numbers_by_user_id(
        test_database_session, user_id, TEST_ENCRYPTION_KEYS
    )

    # Assert
    assert reference_numbers == []
