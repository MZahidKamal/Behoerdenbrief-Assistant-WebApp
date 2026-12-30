"""Unit tests: the own identity and address change of `PATCH /me` (T-092, T-093).

The service runs with `FakeUsersRepository`, without a database. Every name
is invented.
"""

import logging
from contextlib import suppress
from dataclasses import replace
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

import allure
import pytest
from pydantic import SecretBytes
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.billing import service as billing_service
from app.features.users import repository
from app.features.users.constants import AccountStatus, ProfileChangeRefusalReason
from app.features.users.exceptions import PossibleExistingAccountError
from app.features.users.models import User
from app.features.users.repository import DecryptedUser, UserAddress
from app.features.users.service import (
    OwnAccount,
    OwnAccountChange,
    OwnAccountChangeRepository,
    OwnIdentityChange,
    OwnIdentityChangeRepository,
    TrialStarter,
    change_own_account,
    change_own_identity,
)
from tests.factories.users import build_user
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.fake_users_repository import FakeUsersRepository
from tests.support.identity_hashes import build_expected_identity_hash
from tests.support.service_log_records import get_service_log_records

pytestmark = [allure.feature("users")]

IDENTITY_CHANGE_STORY = "DATA_MODEL §5"
IDENTITY_HASH_KEY = SecretBytes(bytes([9]) * 32)
OWN_USER_ID = uuid4()
INVENTED_TIME = datetime(2026, 1, 1, tzinfo=UTC)
# The stored person: Rahim Uddin, born 1990-05-14.
STORED_PARTS = ("rahim", "uddin", "1990-05-14")
# Another person: Karim Uddin, born 1990-05-14.
OTHER_PARTS = ("karim", "uddin", "1990-05-14")

# mypy checks that the real module matches the protocol (MEMORY D-186).
REAL_USERS_REPOSITORY: OwnIdentityChangeRepository = repository

PROFILE_COMPLETION_STORY = "PRD A-09"
NEW_ADDRESS = UserAddress(
    address_line="Musterstraße 1", postal_code="60311", city="Frankfurt am Main"
)
COMPLETED_AT = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
OLDER_COMPLETED_AT = datetime(2026, 2, 1, tzinfo=UTC)
NO_IDENTITY_CHANGE = OwnIdentityChange(
    first_name=None, last_name=None, date_of_birth=None
)

# mypy checks that the real module and hook match the protocols (MEMORY D-186).
REAL_OWN_ACCOUNT_REPOSITORY: OwnAccountChangeRepository = repository
REAL_TRIAL_STARTER: TrialStarter = billing_service.start_trial_if_eligible


def _expected_hash(first_name: str, last_name: str, date_of_birth: str) -> str:
    return build_expected_identity_hash(
        first_name, last_name, date_of_birth, IDENTITY_HASH_KEY.get_secret_value()
    )


def _build_stored_account() -> DecryptedUser:
    # Every field of `DecryptedUser`, in the order of repository.py.
    return DecryptedUser(
        id=OWN_USER_ID,
        customer_number="C-000001",
        email="rahim@example.test",
        first_name="Rahim",
        last_name="Uddin",
        date_of_birth=date(1990, 5, 14),
        identity_hash=_expected_hash(*STORED_PARTS),
        previous_user_id=None,
        address_line=None,
        postal_code=None,
        city=None,
        account_status=AccountStatus.VERIFIED.value,
        role="user",
        stripe_customer_id=None,
        reminder_email_enabled=True,
        reminder_push_enabled=False,
        reminder_days_before_deadline=(7, 3, 1),
        disclaimer_accepted_at=INVENTED_TIME,
        privacy_terms_accepted_at=INVENTED_TIME,
        profile_completed_at=None,
        last_login_at=None,
        inactivity_warning_sent_at=None,
        inactivity_final_warning_sent_at=None,
        deleted_at=None,
        identity_data_retained_until=None,
        created_at=INVENTED_TIME,
        updated_at=INVENTED_TIME,
    )


def _build_fake(stored_users: list[User]) -> FakeUsersRepository:
    return FakeUsersRepository(
        stored_users, stored_decrypted_users=[_build_stored_account()]
    )


def _build_matching_user(account_status: AccountStatus) -> User:
    # Another account that holds the hash of `OTHER_PARTS`.
    return build_user(
        identity_hash=_expected_hash(*OTHER_PARTS), account_status=account_status.value
    )


def _first_name_change(first_name: str) -> OwnIdentityChange:
    return OwnIdentityChange(first_name=first_name, last_name=None, date_of_birth=None)


async def _change(
    fake: FakeUsersRepository, identity_change: OwnIdentityChange
) -> DecryptedUser:
    # The session is never used: the fake repository needs no database.
    return await change_own_identity(
        AsyncSession(),
        OWN_USER_ID,
        identity_change,
        TEST_ENCRYPTION_KEYS,
        users_repository=fake,
        identity_hash_key=IDENTITY_HASH_KEY,
    )


async def _read_written_hash(fake: FakeUsersRepository) -> str | None:
    written_account = await fake.get_decrypted_user_by_id(
        AsyncSession(), OWN_USER_ID, TEST_ENCRYPTION_KEYS
    )
    return None if written_account is None else written_account.identity_hash


class _RecordingTrialStarter:
    # Records each call instead of starting a trial.
    def __init__(self) -> None:
        self.started_user_ids: list[UUID] = []
        self.received_values: list[tuple[UUID | None, datetime]] = []

    async def __call__(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        *,
        previous_user_id: UUID | None,
        completed_at: datetime,
    ) -> None:
        self.started_user_ids.append(user_id)
        self.received_values.append((previous_user_id, completed_at))

    async def is_account_read_only(
        self, database_session: AsyncSession, user_id: UUID, now: datetime
    ) -> bool:
        # Only a trial that has started before this question gives access.
        return (user_id, now) != (OWN_USER_ID, COMPLETED_AT) or not (
            self.started_user_ids
        )


def _build_account_fake(
    account_status: AccountStatus,
    profile_completed_at: datetime | None = None,
    *,
    lose_profile_completion_race: bool = False,
) -> FakeUsersRepository:
    stored_account = replace(
        _build_stored_account(),
        account_status=account_status.value,
        profile_completed_at=profile_completed_at,
    )
    return FakeUsersRepository(
        [],
        stored_decrypted_users=[stored_account],
        lose_profile_completion_race=lose_profile_completion_race,
    )


async def _change_account(
    fake: FakeUsersRepository,
    trial_starter: _RecordingTrialStarter,
    identity_change: OwnIdentityChange,
    address: UserAddress | None,
) -> OwnAccount:
    # The session is never used: the fake repository needs no database.
    return await change_own_account(
        AsyncSession(),
        OWN_USER_ID,
        OwnAccountChange(identity_change=identity_change, address=address),
        TEST_ENCRYPTION_KEYS,
        COMPLETED_AT,
        users_repository=fake,
        identity_hash_key=IDENTITY_HASH_KEY,
        start_trial_if_eligible=trial_starter,
        is_account_read_only=trial_starter.is_account_read_only,
    )


async def _read_completed_at(fake: FakeUsersRepository) -> datetime | None:
    stored_account = await fake.get_decrypted_user_by_id(
        AsyncSession(), OWN_USER_ID, TEST_ENCRYPTION_KEYS
    )
    return None if stored_account is None else stored_account.profile_completed_at


async def test_change_own_identity_writes_hash_of_new_first_name() -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)
    fake = _build_fake([])

    own_account = await _change(fake, _first_name_change("Karim"))

    assert await _read_written_hash(fake) == _expected_hash(*OTHER_PARTS)
    assert (own_account.first_name, own_account.last_name) == ("Karim", "Uddin")


async def test_change_own_identity_writes_hash_of_normalised_new_last_name() -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)
    fake = _build_fake([])
    identity_change = OwnIdentityChange(
        first_name=None, last_name="MÜLLER-Lüdenscheidt", date_of_birth=None
    )

    await _change(fake, identity_change)

    assert await _read_written_hash(fake) == _expected_hash(
        "rahim", "mueller luedenscheidt", "1990-05-14"
    )


async def test_change_own_identity_writes_hash_of_new_date_of_birth() -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)
    fake = _build_fake([])
    identity_change = OwnIdentityChange(
        first_name=None, last_name=None, date_of_birth=date(1991, 6, 15)
    )

    await _change(fake, identity_change)

    assert await _read_written_hash(fake) == _expected_hash(
        "rahim", "uddin", "1991-06-15"
    )


async def test_change_own_identity_writes_nothing_when_change_is_empty() -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)
    fake = _build_fake([])
    empty_change = OwnIdentityChange(
        first_name=None, last_name=None, date_of_birth=None
    )

    own_account = await _change(fake, empty_change)

    assert fake.recorded_operations == []
    assert own_account.first_name == "Rahim"


async def test_change_own_identity_raises_when_active_account_has_identity() -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)
    fake = _build_fake([_build_matching_user(AccountStatus.ACTIVE)])

    with pytest.raises(PossibleExistingAccountError):
        await _change(fake, _first_name_change("Karim"))

    assert fake.recorded_operations == []


@pytest.mark.parametrize(
    "account_status",
    [
        AccountStatus.REGISTERED,
        AccountStatus.VERIFIED,
        AccountStatus.DELETED,
        AccountStatus.PURGED,
    ],
)
async def test_change_own_identity_raises_when_other_status_has_identity(
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)
    fake = _build_fake([_build_matching_user(account_status)])

    with pytest.raises(PossibleExistingAccountError):
        await _change(fake, _first_name_change("Karim"))

    assert fake.recorded_operations == []


@pytest.mark.parametrize("is_own_account_first", [True, False])
async def test_a_new_spelling_is_saved_when_two_people_share_the_identity(
    *, is_own_account_first: bool
) -> None:
    allure.dynamic.story("MEMORY D-375")
    shared_hash = _expected_hash(*STORED_PARTS)
    stored_users = [
        build_user(id=OWN_USER_ID, identity_hash=shared_hash),
        build_user(identity_hash=shared_hash),
    ]
    if not is_own_account_first:
        stored_users.reverse()
    fake = _build_fake(stored_users)

    saved_name = None
    with suppress(PossibleExistingAccountError):
        saved_name = (await _change(fake, _first_name_change("RAHIM"))).first_name

    assert saved_name == "RAHIM"
    assert await _read_written_hash(fake) == shared_hash


async def test_change_own_identity_writes_when_only_own_account_matches() -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)
    own_user = build_user(
        id=OWN_USER_ID,
        identity_hash=_expected_hash(*STORED_PARTS),
        account_status=AccountStatus.VERIFIED.value,
    )
    fake = _build_fake([own_user])

    own_account = await _change(fake, _first_name_change("RAHIM"))

    assert fake.recorded_operations == ["update_user_identity"]
    assert own_account.first_name == "RAHIM"


async def test_change_own_identity_logs_only_reason_when_identity_matches(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)
    fake = _build_fake([_build_matching_user(AccountStatus.ACTIVE)])

    with (
        caplog.at_level(logging.INFO, logger="app"),
        pytest.raises(PossibleExistingAccountError),
    ):
        await _change(fake, _first_name_change("Karim"))

    service_records = get_service_log_records(caplog)
    assert len(service_records) == 1
    assert service_records[0].levelno == logging.INFO
    assert service_records[0].getMessage() == "A profile change was refused."
    assert vars(service_records[0]).get("refusal_reason") == (
        ProfileChangeRefusalReason.IDENTITY_MATCHES_ACCOUNT
    )
    # No name, hash or id in any field of the record.
    record_texts = [str(value).lower() for value in vars(service_records[0]).values()]
    assert not any("karim" in text or "rahim" in text for text in record_texts)
    assert not any(_expected_hash(*OTHER_PARTS) in text for text in record_texts)
    assert not any(str(OWN_USER_ID) in text for text in record_texts)


async def test_change_own_identity_writes_hash_of_name_with_period() -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)
    fake = _build_fake([])

    await _change(fake, _first_name_change("Md. Karim"))

    assert await _read_written_hash(fake) == _expected_hash(
        "md karim", "uddin", "1990-05-14"
    )


async def test_change_own_identity_raises_runtime_error_when_row_is_missing() -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)

    with pytest.raises(RuntimeError, match="database row"):
        await _change(FakeUsersRepository([]), _first_name_change("Karim"))


async def test_change_own_account_completes_profile_of_verified_account() -> None:
    allure.dynamic.story(PROFILE_COMPLETION_STORY)

    # Arrange
    fake = _build_account_fake(AccountStatus.VERIFIED)
    trial_starter = _RecordingTrialStarter()

    # Act
    own_account = await _change_account(
        fake, trial_starter, NO_IDENTITY_CHANGE, NEW_ADDRESS
    )

    # Assert
    assert own_account.account_status == AccountStatus.ACTIVE
    assert own_account.address == NEW_ADDRESS
    assert await _read_completed_at(fake) == COMPLETED_AT
    assert trial_starter.started_user_ids == [OWN_USER_ID]
    assert trial_starter.received_values == [(None, COMPLETED_AT)]
    # The answer was built after the trial had started.
    assert own_account.is_read_only is False


async def test_change_own_account_tells_trial_hook_the_earlier_account() -> None:
    allure.dynamic.story(PROFILE_COMPLETION_STORY)

    # Arrange: the person had an account before.
    earlier_user_id = uuid4()
    stored_account = replace(_build_stored_account(), previous_user_id=earlier_user_id)
    fake = FakeUsersRepository([], stored_decrypted_users=[stored_account])
    trial_starter = _RecordingTrialStarter()

    # Act
    await _change_account(fake, trial_starter, NO_IDENTITY_CHANGE, NEW_ADDRESS)

    # Assert: billing decides, so the hook still runs.
    assert trial_starter.received_values == [(earlier_user_id, COMPLETED_AT)]


async def test_change_own_account_keeps_first_completion_of_reactivated_account() -> (
    None
):
    allure.dynamic.story(PROFILE_COMPLETION_STORY)

    # Arrange
    fake = _build_account_fake(AccountStatus.VERIFIED, OLDER_COMPLETED_AT)
    trial_starter = _RecordingTrialStarter()

    # Act
    own_account = await _change_account(
        fake, trial_starter, NO_IDENTITY_CHANGE, NEW_ADDRESS
    )

    # Assert
    assert own_account.account_status == AccountStatus.ACTIVE
    assert await _read_completed_at(fake) == OLDER_COMPLETED_AT
    assert trial_starter.started_user_ids == []


async def test_change_own_account_only_replaces_address_of_active_account() -> None:
    allure.dynamic.story(PROFILE_COMPLETION_STORY)

    # Arrange
    fake = _build_account_fake(AccountStatus.ACTIVE, OLDER_COMPLETED_AT)
    trial_starter = _RecordingTrialStarter()

    # Act
    own_account = await _change_account(
        fake, trial_starter, NO_IDENTITY_CHANGE, NEW_ADDRESS
    )

    # Assert
    assert own_account.address == NEW_ADDRESS
    assert fake.recorded_operations == ["update_user_address"]
    assert trial_starter.started_user_ids == []


async def test_change_own_account_replaces_address_when_race_is_lost() -> None:
    allure.dynamic.story(PROFILE_COMPLETION_STORY)

    # Arrange
    fake = _build_account_fake(
        AccountStatus.VERIFIED, lose_profile_completion_race=True
    )
    trial_starter = _RecordingTrialStarter()

    # Act
    own_account = await _change_account(
        fake, trial_starter, NO_IDENTITY_CHANGE, NEW_ADDRESS
    )

    # Assert
    assert own_account.address == NEW_ADDRESS
    assert fake.recorded_operations == [
        "complete_user_profile",
        "update_user_address",
    ]
    assert trial_starter.started_user_ids == []


async def test_change_own_account_writes_no_address_when_identity_matches() -> None:
    allure.dynamic.story(PROFILE_COMPLETION_STORY)

    # Arrange
    fake = FakeUsersRepository(
        [_build_matching_user(AccountStatus.ACTIVE)],
        stored_decrypted_users=[_build_stored_account()],
    )
    trial_starter = _RecordingTrialStarter()

    # Act and Assert
    with pytest.raises(PossibleExistingAccountError):
        await _change_account(
            fake, trial_starter, _first_name_change("Karim"), NEW_ADDRESS
        )
    assert fake.recorded_operations == []
    assert trial_starter.started_user_ids == []


async def test_change_own_account_writes_identity_before_address() -> None:
    allure.dynamic.story(PROFILE_COMPLETION_STORY)

    # Arrange
    fake = _build_account_fake(AccountStatus.ACTIVE)
    trial_starter = _RecordingTrialStarter()

    # Act
    own_account = await _change_account(
        fake, trial_starter, _first_name_change("Rahima"), NEW_ADDRESS
    )

    # Assert
    assert own_account.first_name == "Rahima"
    assert own_account.address == NEW_ADDRESS
    assert fake.recorded_operations == [
        "update_user_identity",
        "update_user_address",
    ]


async def test_change_own_account_writes_no_address_when_address_is_missing() -> None:
    allure.dynamic.story(PROFILE_COMPLETION_STORY)

    # Arrange
    fake = _build_account_fake(AccountStatus.VERIFIED)
    trial_starter = _RecordingTrialStarter()

    # Act
    own_account = await _change_account(
        fake, trial_starter, _first_name_change("Rahima"), None
    )

    # Assert
    assert own_account.account_status == AccountStatus.VERIFIED
    assert own_account.address is None
    assert fake.recorded_operations == ["update_user_identity"]
    assert trial_starter.started_user_ids == []
