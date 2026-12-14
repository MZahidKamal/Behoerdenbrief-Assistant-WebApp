"""Unit tests of the reference number rules in the users service."""

from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authorities import service as authorities_service
from app.features.authorities.exceptions import AuthorityNotFoundError
from app.features.authorities.service import AuthoritySummary
from app.features.users import repository
from app.features.users.exceptions import (
    ReferenceNumberExistsError,
    ReferenceNumberNotFoundError,
)
from app.features.users.repository import DecryptedReferenceNumber
from app.features.users.service import (
    AuthorityDirectory,
    OwnReferenceNumber,
    ReferenceNumberRepository,
    change_own_reference_number,
    create_own_reference_number,
    delete_own_reference_number,
    list_own_reference_numbers,
)
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.fake_authority_directory import FakeAuthorityDirectory
from tests.support.fake_reference_number_repository import (
    FAKE_REFERENCE_NUMBER_CHANGED_AT,
    FAKE_REFERENCE_NUMBER_UPDATED_AT,
    FakeReferenceNumberRepository,
)

pytestmark = [allure.feature("users")]

REFERENCE_NUMBER_STORY = "API_DESIGN §4.3"

# mypy checks that the real modules match the protocols (MEMORY D-186).
REAL_REFERENCE_NUMBER_REPOSITORY: ReferenceNumberRepository = repository
REAL_AUTHORITY_DIRECTORY: AuthorityDirectory = authorities_service

USER_ID = uuid4()
TEST_AUTHORITY = AuthoritySummary(id=uuid4(), display_name="Test Authority")


async def test_list_own_reference_numbers_sorts_by_casefold_name_then_id() -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: casefold makes "Straße" and "STRASSE" equal, so the id decides.
    sharp_s_authority = AuthoritySummary(id=UUID(int=1), display_name="Straße Amt")
    double_s_authority = AuthoritySummary(id=UUID(int=2), display_name="STRASSE Amt")
    inactive_authority = AuthoritySummary(id=UUID(int=3), display_name="beta Amt")
    reference_number_repository = FakeReferenceNumberRepository()
    for authority in (double_s_authority, inactive_authority, sharp_s_authority):
        reference_number_repository.stored_reference_numbers.append(
            (USER_ID, _build_stored_reference_number(authority.id))
        )
    authority_directory = FakeAuthorityDirectory(
        active_authorities=[sharp_s_authority, double_s_authority],
        inactive_authorities=[inactive_authority],
    )

    # Act
    own_reference_numbers = await list_own_reference_numbers(
        AsyncSession(),
        USER_ID,
        TEST_ENCRYPTION_KEYS,
        reference_number_repository=reference_number_repository,
        authority_directory=authority_directory,
    )

    # Assert
    sorted_authorities = [
        own_reference_number.authority for own_reference_number in own_reference_numbers
    ]
    assert sorted_authorities == [
        inactive_authority,
        sharp_s_authority,
        double_s_authority,
    ]


async def test_list_own_reference_numbers_returns_empty_list_without_numbers() -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Act
    own_reference_numbers = await list_own_reference_numbers(
        AsyncSession(),
        USER_ID,
        TEST_ENCRYPTION_KEYS,
        reference_number_repository=FakeReferenceNumberRepository(),
        authority_directory=FakeAuthorityDirectory(),
    )

    # Assert
    assert own_reference_numbers == []


async def test_create_own_reference_number_returns_number_with_authority() -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    reference_number_repository = FakeReferenceNumberRepository()
    authority_directory = FakeAuthorityDirectory(active_authorities=[TEST_AUTHORITY])

    # Act
    own_reference_number = await _create_test_reference_number(
        reference_number_repository, authority_directory
    )

    # Assert: the number was stored for the user, and the answer holds it.
    stored_reference_numbers = reference_number_repository.stored_reference_numbers
    assert len(stored_reference_numbers) == 1
    stored_user_id, stored_reference_number = stored_reference_numbers[0]
    assert stored_user_id == USER_ID
    assert own_reference_number == OwnReferenceNumber(
        id=stored_reference_number.id,
        authority=TEST_AUTHORITY,
        reference_label="Versichertennummer",
        reference_number="A123456789",
        updated_at=FAKE_REFERENCE_NUMBER_UPDATED_AT,
    )


async def test_create_own_reference_number_raises_for_inactive_authority() -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    reference_number_repository = FakeReferenceNumberRepository()
    authority_directory = FakeAuthorityDirectory(inactive_authorities=[TEST_AUTHORITY])

    # Act and assert: the check runs before any write.
    with pytest.raises(AuthorityNotFoundError):
        await _create_test_reference_number(
            reference_number_repository, authority_directory
        )
    assert reference_number_repository.create_call_count == 0


async def test_create_own_reference_number_raises_when_number_exists() -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: the user has a number for this authority already.
    reference_number_repository = FakeReferenceNumberRepository()
    reference_number_repository.stored_reference_numbers.append(
        (USER_ID, _build_stored_reference_number(TEST_AUTHORITY.id))
    )
    authority_directory = FakeAuthorityDirectory(active_authorities=[TEST_AUTHORITY])

    # Act and assert
    with pytest.raises(ReferenceNumberExistsError):
        await _create_test_reference_number(
            reference_number_repository, authority_directory
        )


async def test_change_own_reference_number_updates_label_only() -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    reference_number_repository = FakeReferenceNumberRepository()
    stored_reference_number = _build_stored_reference_number(TEST_AUTHORITY.id)
    reference_number_repository.stored_reference_numbers.append(
        (USER_ID, stored_reference_number)
    )

    # Act
    own_reference_number = await _change_test_reference_number(
        reference_number_repository, stored_reference_number.id, "Mitgliedsnummer"
    )

    # Assert: the new label, the stored number and the time of the change.
    assert own_reference_number == OwnReferenceNumber(
        id=stored_reference_number.id,
        authority=TEST_AUTHORITY,
        reference_label="Mitgliedsnummer",
        reference_number="A123456789",
        updated_at=FAKE_REFERENCE_NUMBER_CHANGED_AT,
    )


async def test_change_own_reference_number_reads_number_for_empty_change() -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    reference_number_repository = FakeReferenceNumberRepository()
    stored_reference_number = _build_stored_reference_number(TEST_AUTHORITY.id)
    reference_number_repository.stored_reference_numbers.append(
        (USER_ID, stored_reference_number)
    )

    # Act
    own_reference_number = await _change_test_reference_number(
        reference_number_repository, stored_reference_number.id, None
    )

    # Assert: no write, and the stored values with the old time.
    assert reference_number_repository.update_call_count == 0
    assert own_reference_number == OwnReferenceNumber(
        id=stored_reference_number.id,
        authority=TEST_AUTHORITY,
        reference_label="Versichertennummer",
        reference_number="A123456789",
        updated_at=FAKE_REFERENCE_NUMBER_UPDATED_AT,
    )


async def test_change_own_reference_number_raises_for_unknown_id() -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: the user has no number.
    reference_number_repository = FakeReferenceNumberRepository()

    # Act and assert
    with pytest.raises(ReferenceNumberNotFoundError):
        await _change_test_reference_number(
            reference_number_repository, uuid4(), "Mitgliedsnummer"
        )


async def test_delete_own_reference_number_raises_for_unknown_id() -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: the user has no number.
    reference_number_repository = FakeReferenceNumberRepository()

    # Act and assert
    with pytest.raises(ReferenceNumberNotFoundError):
        await delete_own_reference_number(
            AsyncSession(),
            USER_ID,
            reference_number_id=uuid4(),
            reference_number_repository=reference_number_repository,
        )


def _build_stored_reference_number(authority_id: UUID) -> DecryptedReferenceNumber:
    return DecryptedReferenceNumber(
        id=uuid4(),
        authority_id=authority_id,
        reference_label="Versichertennummer",
        reference_number="A123456789",
        updated_at=FAKE_REFERENCE_NUMBER_UPDATED_AT,
    )


async def _create_test_reference_number(
    reference_number_repository: FakeReferenceNumberRepository,
    authority_directory: FakeAuthorityDirectory,
) -> OwnReferenceNumber:
    return await create_own_reference_number(
        AsyncSession(),
        USER_ID,
        TEST_ENCRYPTION_KEYS,
        authority_id=TEST_AUTHORITY.id,
        reference_label="Versichertennummer",
        reference_number="A123456789",
        reference_number_repository=reference_number_repository,
        authority_directory=authority_directory,
    )


async def _change_test_reference_number(
    reference_number_repository: FakeReferenceNumberRepository,
    reference_number_id: UUID,
    reference_label: str | None,
) -> OwnReferenceNumber:
    authority_directory = FakeAuthorityDirectory(active_authorities=[TEST_AUTHORITY])
    return await change_own_reference_number(
        AsyncSession(),
        USER_ID,
        TEST_ENCRYPTION_KEYS,
        reference_number_id=reference_number_id,
        reference_label=reference_label,
        reference_number=None,
        reference_number_repository=reference_number_repository,
        authority_directory=authority_directory,
    )
