"""Unit tests: the registration decision of the users service (T-084).

The service gets a fake repository (RULES §4.1), so these tests need no
database. Every name, date and email is invented.
"""

import logging
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import allure
import pytest
from pydantic import SecretBytes
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import build_identity_hash
from app.core.exceptions import AppException
from app.features.users import repository
from app.features.users.constants import AccountStatus, RegistrationRefusalReason
from app.features.users.exceptions import (
    PossibleExistingAccountError,
    ReactivationAvailableError,
)
from app.features.users.identity_normalisation import (
    normalise_date_of_birth,
    normalise_name,
)
from app.features.users.models import User
from app.features.users.repository import UserIdentity
from app.features.users.service import (
    RegistrationDecision,
    UsersRepository,
    decide_registration,
)
from tests.support.fake_users_repository import FakeUsersRepository
from tests.support.service_log_records import get_service_log_records

pytestmark = [allure.feature("users")]

DUPLICATE_CHECK_STORY = "PRD A-07"
REACTIVATION_STORY = "PRD A-10"
LOGGING_STORY = "RULES §8"
ERROR_CODES_STORY = "API_DESIGN §4.2"
SHARED_IDENTITY_STORY = "MEMORY D-375"

# 32 bytes, like the real key; only for these tests.
IDENTITY_HASH_KEY = SecretBytes(bytes([9]) * 32)

# The person who registers in every test.
REGISTRATION_EMAIL = "rahim@example.com"
REGISTRATION_IDENTITY = UserIdentity(
    first_name="Rahim", last_name="Uddin", date_of_birth=date(1990, 5, 14)
)
# Stored accounts use this email, so an identity test never hits the email
# check by accident.
OTHER_EMAIL = "other@example.com"
# The hash of a person who is not the one who registers.
OTHER_IDENTITY_HASH = "0" * 64

REGISTRATION_TIME = datetime(2026, 12, 30, 9, 0, tzinfo=UTC)
# The permission of the developer for the email of the registration.
OPEN_PERMISSION = {REGISTRATION_EMAIL: REGISTRATION_TIME + timedelta(seconds=1)}

# mypy checks that the real module matches the protocol (PEP 544), as the
# real caller passes it (RULES §4.1).
REAL_USERS_REPOSITORY: UsersRepository = repository


def _build_expected_identity_hash(identity: UserIdentity) -> str:
    # The hash as the service must build it: normalised parts, same key.
    return build_identity_hash(
        normalise_name(identity.first_name),
        normalise_name(identity.last_name),
        normalise_date_of_birth(identity.date_of_birth),
        IDENTITY_HASH_KEY.get_secret_value(),
    )


def _build_stored_user(
    account_status: AccountStatus,
    *,
    identity_hash: str | None = OTHER_IDENTITY_HASH,
    email: str | None = OTHER_EMAIL,
) -> User:
    # A transient account: never added to a database session.
    return User(
        id=uuid4(),
        email=email,
        identity_hash=identity_hash,
        account_status=account_status,
    )


async def _decide(
    stored_users: list[User],
    email: str = REGISTRATION_EMAIL,
    *,
    permissions: dict[str, datetime] | None = None,
) -> RegistrationDecision:
    # The session is never used: the fake repository needs no database.
    return await decide_registration(
        AsyncSession(),
        email,
        REGISTRATION_IDENTITY,
        users_repository=FakeUsersRepository(stored_users, permissions=permissions),
        identity_hash_key=IDENTITY_HASH_KEY,
        now=REGISTRATION_TIME,
    )


async def test_decide_registration_returns_decision_when_person_is_new() -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Arrange: one stored account with another identity and another email.
    stored_users = [_build_stored_user(AccountStatus.ACTIVE)]

    # Act
    decision = await _decide(stored_users)

    # Assert: a new person has no purged account to take over.
    assert decision.previous_user_id is None


async def test_decide_registration_returns_normalised_hash_when_allowed() -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Act
    decision = await _decide([])

    # Assert: "Rahim" and "Uddin" are normalised first (MEMORY D-123).
    assert decision.identity_hash == _build_expected_identity_hash(
        REGISTRATION_IDENTITY
    )


async def test_decide_registration_returns_lowercase_email_when_allowed() -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Act
    decision = await _decide([], email="Rahim@Example.com")

    # Assert
    assert decision.email == REGISTRATION_EMAIL


async def test_decide_registration_refuses_used_email_when_case_differs() -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Arrange: a stored email is always lowercase (MEMORY D-174).
    stored_users = [_build_stored_user(AccountStatus.ACTIVE, email=REGISTRATION_EMAIL)]

    # Act
    with pytest.raises(AppException) as raised_error:
        await _decide(stored_users, email="Rahim@Example.com")

    # Assert: the exact class, so a wrong error fails here (not as a crash).
    assert type(raised_error.value) is PossibleExistingAccountError


# The hash of the person who registers, as the service must build it.
REGISTRATION_IDENTITY_HASH = _build_expected_identity_hash(REGISTRATION_IDENTITY)


@pytest.mark.parametrize(
    "account_status",
    [AccountStatus.REGISTERED, AccountStatus.VERIFIED, AccountStatus.ACTIVE],
    ids=["registered", "verified", "active"],
)
async def test_decide_registration_refuses_identity_when_account_is_not_deleted(
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Arrange: the same person, with another email.
    stored_users = [
        _build_stored_user(account_status, identity_hash=REGISTRATION_IDENTITY_HASH)
    ]

    # Act
    with pytest.raises(AppException) as raised_error:
        await _decide(stored_users)

    # Assert
    assert type(raised_error.value) is PossibleExistingAccountError


async def test_decide_registration_refuses_identity_when_spelling_differs() -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Arrange: the stored account was registered as "RAHIM" / "  uddin ".
    stored_identity = UserIdentity(
        first_name="RAHIM", last_name="  uddin ", date_of_birth=date(1990, 5, 14)
    )
    stored_users = [
        _build_stored_user(
            AccountStatus.ACTIVE,
            identity_hash=_build_expected_identity_hash(stored_identity),
        )
    ]

    # Act
    with pytest.raises(AppException) as raised_error:
        await _decide(stored_users)

    # Assert
    assert type(raised_error.value) is PossibleExistingAccountError


async def test_decide_registration_offers_reactivation_when_match_is_deleted() -> None:
    allure.dynamic.story(REACTIVATION_STORY)

    # Arrange
    stored_users = [
        _build_stored_user(
            AccountStatus.DELETED, identity_hash=REGISTRATION_IDENTITY_HASH
        )
    ]

    # Act
    with pytest.raises(AppException) as raised_error:
        await _decide(stored_users)

    # Assert
    assert type(raised_error.value) is ReactivationAvailableError


async def test_decide_registration_checks_identity_first_when_both_match() -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Arrange: a deleted account keeps its email (DATA_MODEL §5), so it
    # matches by identity and by email.
    stored_users = [
        _build_stored_user(
            AccountStatus.DELETED,
            identity_hash=REGISTRATION_IDENTITY_HASH,
            email=REGISTRATION_EMAIL,
        )
    ]

    # Act
    with pytest.raises(AppException) as raised_error:
        await _decide(stored_users)

    # Assert: the reactivation offer wins (MEMORY D-186).
    assert type(raised_error.value) is ReactivationAvailableError


async def test_decide_registration_returns_purged_id_when_match_is_purged() -> None:
    allure.dynamic.story(REACTIVATION_STORY)

    # Arrange: a purged account has no email left (DATA_MODEL §5).
    purged_user = _build_stored_user(
        AccountStatus.PURGED, identity_hash=REGISTRATION_IDENTITY_HASH, email=None
    )

    # Act
    decision = await _decide([purged_user])

    # Assert
    assert decision.previous_user_id == purged_user.id


async def test_decide_registration_refuses_email_when_email_is_used() -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Arrange: another person uses the email.
    stored_users = [_build_stored_user(AccountStatus.ACTIVE, email=REGISTRATION_EMAIL)]

    # Act
    with pytest.raises(AppException) as raised_error:
        await _decide(stored_users)

    # Assert
    assert type(raised_error.value) is PossibleExistingAccountError


async def test_decide_registration_refuses_email_when_purged_identity_matches() -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Arrange: the identity matches a purged account, and another account
    # uses the email.
    stored_users = [
        _build_stored_user(
            AccountStatus.PURGED, identity_hash=REGISTRATION_IDENTITY_HASH, email=None
        ),
        _build_stored_user(AccountStatus.ACTIVE, email=REGISTRATION_EMAIL),
    ]

    # Act
    with pytest.raises(AppException) as raised_error:
        await _decide(stored_users)

    # Assert
    assert type(raised_error.value) is PossibleExistingAccountError


@pytest.mark.parametrize(
    "account_status",
    [status for status in AccountStatus if status != AccountStatus.PURGED],
)
async def test_an_open_permission_lets_a_person_share_an_identity(
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(SHARED_IDENTITY_STORY)
    stored_users = [
        _build_stored_user(account_status, identity_hash=REGISTRATION_IDENTITY_HASH)
    ]

    decision = await _decide(
        stored_users, "Rahim@Example.com", permissions=OPEN_PERMISSION
    )

    # The person is somebody else, so no old account is theirs.
    assert decision == RegistrationDecision(
        email=REGISTRATION_EMAIL,
        identity_hash=REGISTRATION_IDENTITY_HASH,
        previous_user_id=None,
        needs_shared_identity_permission=True,
    )


@pytest.mark.parametrize(
    "permissions",
    [
        {REGISTRATION_EMAIL: REGISTRATION_TIME},
        {OTHER_EMAIL: REGISTRATION_TIME + timedelta(days=1)},
    ],
    ids=["over", "of_another_email"],
)
async def test_a_wrong_permission_does_not_help(
    permissions: dict[str, datetime],
) -> None:
    allure.dynamic.story(SHARED_IDENTITY_STORY)
    stored_users = [
        _build_stored_user(
            AccountStatus.ACTIVE, identity_hash=REGISTRATION_IDENTITY_HASH
        )
    ]

    with pytest.raises(AppException) as raised_error:
        await _decide(stored_users, permissions=permissions)

    assert type(raised_error.value) is PossibleExistingAccountError


async def test_a_permission_is_not_needed_without_a_match() -> None:
    allure.dynamic.story(SHARED_IDENTITY_STORY)

    decision = await _decide([], permissions=OPEN_PERMISSION)

    assert decision.needs_shared_identity_permission is False


async def test_a_purged_match_keeps_its_rule_with_a_permission() -> None:
    allure.dynamic.story(SHARED_IDENTITY_STORY)
    purged_user = _build_stored_user(
        AccountStatus.PURGED, identity_hash=REGISTRATION_IDENTITY_HASH, email=None
    )

    decision = await _decide([purged_user], permissions=OPEN_PERMISSION)

    # No trial, and the permission stays open.
    assert decision.previous_user_id == purged_user.id
    assert decision.needs_shared_identity_permission is False


async def test_a_used_email_stays_refused_with_a_permission() -> None:
    allure.dynamic.story(SHARED_IDENTITY_STORY)
    stored_users = [
        _build_stored_user(
            AccountStatus.ACTIVE, identity_hash=REGISTRATION_IDENTITY_HASH
        ),
        _build_stored_user(AccountStatus.ACTIVE, email=REGISTRATION_EMAIL),
    ]

    with pytest.raises(AppException) as raised_error:
        await _decide(stored_users, permissions=OPEN_PERMISSION)

    assert type(raised_error.value) is PossibleExistingAccountError


@pytest.mark.parametrize("is_purged_first", [True, False])
async def test_one_open_account_blocks_beside_a_purged_one(
    *, is_purged_first: bool
) -> None:
    allure.dynamic.story(SHARED_IDENTITY_STORY)
    stored_users = [
        _build_stored_user(
            AccountStatus.PURGED, identity_hash=REGISTRATION_IDENTITY_HASH, email=None
        ),
        _build_stored_user(
            AccountStatus.ACTIVE, identity_hash=REGISTRATION_IDENTITY_HASH
        ),
    ]
    if not is_purged_first:
        stored_users.reverse()

    with pytest.raises(AppException) as raised_error:
        await _decide(stored_users)

    assert type(raised_error.value) is PossibleExistingAccountError


@pytest.mark.parametrize(
    ("deleted_email", "active_email", "expected_error"),
    [
        (REGISTRATION_EMAIL, OTHER_EMAIL, ReactivationAvailableError),
        (OTHER_EMAIL, REGISTRATION_EMAIL, PossibleExistingAccountError),
        (OTHER_EMAIL, "third@example.com", PossibleExistingAccountError),
    ],
    ids=["own_is_deleted", "own_is_active", "own_is_unknown"],
)
async def test_the_own_email_decides_between_two_people_with_one_identity(
    deleted_email: str, active_email: str, expected_error: type[AppException]
) -> None:
    allure.dynamic.story(SHARED_IDENTITY_STORY)
    stored_users = [
        _build_stored_user(
            status, identity_hash=REGISTRATION_IDENTITY_HASH, email=email
        )
        for status, email in (
            (AccountStatus.DELETED, deleted_email),
            (AccountStatus.ACTIVE, active_email),
        )
    ]

    with pytest.raises(AppException) as raised_error:
        await _decide(stored_users)

    assert type(raised_error.value) is expected_error


@pytest.mark.parametrize(
    ("stored_user", "refusal_reason"),
    [
        (
            _build_stored_user(
                AccountStatus.ACTIVE, identity_hash=REGISTRATION_IDENTITY_HASH
            ),
            RegistrationRefusalReason.IDENTITY_MATCHES_ACCOUNT,
        ),
        (
            _build_stored_user(
                AccountStatus.DELETED, identity_hash=REGISTRATION_IDENTITY_HASH
            ),
            RegistrationRefusalReason.IDENTITY_MATCHES_DELETED_ACCOUNT,
        ),
        (
            _build_stored_user(AccountStatus.ACTIVE, email=REGISTRATION_EMAIL),
            RegistrationRefusalReason.EMAIL_IS_USED,
        ),
    ],
    ids=["identity_matches_account", "identity_matches_deleted_account", "email"],
)
async def test_decide_registration_logs_reason_only_when_registration_is_refused(
    stored_user: User,
    refusal_reason: RegistrationRefusalReason,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Act
    with caplog.at_level(logging.INFO), pytest.raises(AppException):
        await _decide([stored_user])

    # Assert: one INFO line with the reason only (RULES §8, SECURITY §15).
    service_records = get_service_log_records(caplog)
    assert len(service_records) == 1
    assert service_records[0].levelno == logging.INFO
    assert service_records[0].getMessage() == "A registration was refused."
    assert service_records[0].__dict__["refusal_reason"] == refusal_reason
    # No name, email or hash in any field of the record.
    record_texts = [str(value) for value in vars(service_records[0]).values()]
    assert not any("rahim" in record_text.lower() for record_text in record_texts)
    assert not any(REGISTRATION_IDENTITY_HASH in text for text in record_texts)


async def test_decide_registration_writes_no_log_when_registration_is_allowed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Act
    with caplog.at_level(logging.DEBUG):
        await _decide([])

    # Assert
    assert get_service_log_records(caplog) == []


@pytest.mark.parametrize(
    ("error_class", "expected_code"),
    [
        (PossibleExistingAccountError, "possible_existing_account"),
        (ReactivationAvailableError, "reactivation_available"),
    ],
    ids=["possible_existing_account", "reactivation_available"],
)
def test_registration_error_has_documented_status_and_code(
    error_class: type[AppException], expected_code: str
) -> None:
    allure.dynamic.story(ERROR_CODES_STORY)

    # Act
    error = error_class()

    # Assert: the values of API_DESIGN §4.2, written out as text.
    assert (error.status, error.code) == (409, expected_code)
