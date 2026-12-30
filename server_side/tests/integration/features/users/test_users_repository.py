"""Integration tests: the queries of the users repository on the TestDB."""

import re
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import (
    DecryptionFailedError,
    EncryptionKeys,
    decrypt_text_column_value,
)
from app.features.users.constants import AccountStatus, UserRole
from app.features.users.models import ReactivationCode, User
from app.features.users.repository import (
    NewUser,
    UserAddress,
    UserIdentity,
    clear_identity_hash_of_purged_user,
    complete_user_profile,
    create_user,
    get_decrypted_user_by_id,
    get_reactivation_code_by_user_id,
    get_user_by_email,
    get_user_by_id,
    list_users_by_identity_hash,
    replace_reactivation_code,
    update_account_status,
    update_last_login_at,
    update_role_of_active_user,
    update_user_address,
    update_user_identity,
)
from tests.factories.reactivation_codes import build_reactivation_code
from tests.factories.users import build_user
from tests.support.encrypted_account_rows import (
    FIRST_ADDRESS,
    FIRST_IDENTITY,
    FIRST_TEST_KEY,
    TEST_ENCRYPTION_KEYS,
    USERS_TABLE_NAME,
    build_user_with_encrypted_values,
)

pytestmark = [allure.feature("users")]

# The rules these tests check (RULES §10.3, MEMORY D-119).
REPOSITORY_STORY = "RULES §4.1"
LAST_ACTIVITY_STORY = "API_DESIGN §2.5"
ENCRYPTION_STORY = "SECURITY §5.2"
KEY_CHANGE_STORY = "SECURITY §5.3"
DUPLICATE_CHECK_STORY = "PRD A-07"
PURGE_STORY = "DATA_MODEL §5"
VERIFICATION_STORY = "API_DESIGN §4.2"
PROFILE_COMPLETION_STORY = "DATA_MODEL §11"
ADMIN_ROLE_STORY = "ARCHITECTURE §7.7"

# Invented values of the account that a lookup must find. The factory gives
# every other account its own email and hash.
WANTED_IDENTITY_HASH = "a" * 64
WANTED_EMAIL = "wanted-user@example.test"

# An invented "now" and the limit one day before it. A stored value older
# than the limit is replaced; a value equal to it or newer is kept.
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
OUTDATED_BEFORE = NOW - timedelta(days=1)

# Invented keys (RULES §10.2). Version 2 is only for the key change test.
SECOND_TEST_KEY = bytes(reversed(range(32)))
ENCRYPTION_KEYS_AFTER_KEY_CHANGE = EncryptionKeys(
    keys_by_version={1: FIRST_TEST_KEY, 2: SECOND_TEST_KEY}, current_version=2
)

# Invented people and addresses (RULES §10.2, SECURITY §16a). The second
# values differ in every part, so an update that keeps an old value is seen.
SECOND_IDENTITY = UserIdentity(
    first_name="Karim", last_name="Hossain", date_of_birth=date(1985, 8, 23)
)
SECOND_ADDRESS = UserAddress(
    address_line="Beispielweg 7", postal_code="20095", city="Hamburg"
)

# Two different invented times, so a swap of the two columns is seen.
DISCLAIMER_ACCEPTED_AT = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
PRIVACY_TERMS_ACCEPTED_AT = datetime(2026, 1, 1, 9, 1, tzinfo=UTC)

# The form of `users.customer_number` (DATA_MODEL §3.1).
CUSTOMER_NUMBER_PATTERN = re.compile(r"C-[0-9]{6}")


def _build_new_user(previous_user_id: UUID | None = None) -> NewUser:
    # A new account with invented data. Each call gives a new id, email and
    # identity hash, so two accounts never clash on a unique column.
    user_id = uuid4()
    return NewUser(
        id=user_id,
        email=f"test-user-{user_id.hex}@example.test",
        identity=FIRST_IDENTITY,
        identity_hash=user_id.hex * 2,
        previous_user_id=previous_user_id,
        account_status=AccountStatus.REGISTERED,
        disclaimer_accepted_at=DISCLAIMER_ACCEPTED_AT,
        privacy_terms_accepted_at=PRIVACY_TERMS_ACCEPTED_AT,
    )


def _unlock_stored_value(
    encrypted_value: bytes | None, column_name: str, row_id: UUID
) -> str | None:
    # Unlock a raw column value with exactly this table, column and row id.
    # A wrong place gives None, so a test fails on its own assert, not on
    # an error.
    if encrypted_value is None:
        return None
    try:
        return decrypt_text_column_value(
            encrypted_value, USERS_TABLE_NAME, column_name, row_id, TEST_ENCRYPTION_KEYS
        )
    except DecryptionFailedError:
        return None


async def _read_stored_user(
    database_session: AsyncSession, user_id: UUID
) -> User | None:
    # Forget the loaded objects, so the query really reads the row.
    database_session.expunge_all()
    return await get_user_by_id(database_session, user_id)


async def _update_and_commit(database_session: AsyncSession, user_id: UUID) -> None:
    # Run the update and commit, like a request does at its end (RULES §4.2).
    await update_last_login_at(
        database_session,
        user_id,
        last_login_at=NOW,
        outdated_before=OUTDATED_BEFORE,
    )
    await database_session.commit()


async def _read_stored_last_login_at(
    database_session: AsyncSession, user_id: UUID
) -> datetime | None:
    # Forget the loaded objects, so the query really reads the row.
    database_session.expunge_all()
    user = await get_user_by_id(database_session, user_id)
    assert user is not None
    return user.last_login_at


def _build_purged_user_with_hash() -> User:
    # A purged account keeps its hash until a new account of the same person
    # takes it over (DATA_MODEL §5).
    return build_user(
        account_status=AccountStatus.PURGED.value,
        email=None,
        first_name_encrypted=None,
        last_name_encrypted=None,
        date_of_birth_encrypted=None,
        identity_hash=WANTED_IDENTITY_HASH,
    )


async def test_get_user_by_id_returns_user_when_row_exists(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REPOSITORY_STORY)

    # Arrange: two accounts, so the query must pick the right one.
    wanted_user = build_user()
    wanted_user_id = wanted_user.id
    other_user = build_user()
    test_database_session.add_all([wanted_user, other_user])
    await test_database_session.commit()
    # Forget the saved objects, so the query really reads the row.
    test_database_session.expunge_all()

    # Act
    loaded_user = await get_user_by_id(test_database_session, wanted_user_id)

    # Assert
    assert loaded_user is not None
    assert loaded_user.id == wanted_user_id


async def test_get_user_by_id_returns_none_when_row_does_not_exist(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REPOSITORY_STORY)

    # Arrange: one account with another id.
    test_database_session.add(build_user())
    await test_database_session.commit()

    # Act
    loaded_user = await get_user_by_id(test_database_session, uuid4())

    # Assert
    assert loaded_user is None


async def test_list_users_by_identity_hash_returns_every_account_with_the_hash(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Arrange: the account with a distinguisher is older, and still comes last.
    permitted_user = build_user(
        identity_hash=WANTED_IDENTITY_HASH,
        identity_distinguisher=uuid4(),
        created_at=NOW - timedelta(days=9),
    )
    first_user = build_user(identity_hash=WANTED_IDENTITY_HASH, created_at=NOW)
    wanted_ids = [first_user.id, permitted_user.id]
    # No commit: two accounts with one hash would stop a later downgrade test.
    test_database_session.add_all([permitted_user, first_user, build_user()])
    await test_database_session.flush()
    # Forget the saved objects, so the query really reads the row.
    test_database_session.expunge_all()

    # Act
    loaded_users = await list_users_by_identity_hash(
        test_database_session, WANTED_IDENTITY_HASH
    )

    # Assert
    assert [user.id for user in loaded_users] == wanted_ids


async def test_list_users_by_identity_hash_returns_nothing_for_an_unknown_hash(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Arrange: one account with another hash.
    test_database_session.add(build_user())
    await test_database_session.commit()

    # Act
    loaded_users = await list_users_by_identity_hash(
        test_database_session, WANTED_IDENTITY_HASH
    )

    # Assert
    assert loaded_users == []


async def test_get_user_by_email_returns_user_when_email_is_stored(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Arrange: two accounts, so the query must pick the right one.
    wanted_user = build_user(email=WANTED_EMAIL)
    wanted_user_id = wanted_user.id
    test_database_session.add_all([wanted_user, build_user()])
    await test_database_session.commit()
    # Forget the saved objects, so the query really reads the row.
    test_database_session.expunge_all()

    # Act
    loaded_user = await get_user_by_email(test_database_session, WANTED_EMAIL)

    # Assert
    assert loaded_user is not None
    assert loaded_user.id == wanted_user_id


async def test_get_user_by_email_returns_none_when_email_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(DUPLICATE_CHECK_STORY)

    # Arrange: one account with another email.
    test_database_session.add(build_user())
    await test_database_session.commit()

    # Act
    loaded_user = await get_user_by_email(test_database_session, WANTED_EMAIL)

    # Assert
    assert loaded_user is None


async def test_update_last_login_at_sets_value_when_value_is_empty(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange: an account without any recorded activity.
    user = build_user(last_login_at=None)
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    await _update_and_commit(test_database_session, user_id)

    # Assert
    assert await _read_stored_last_login_at(test_database_session, user_id) == NOW


async def test_update_last_login_at_sets_value_when_value_is_older_than_limit(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange: the stored value is one second older than the limit.
    user = build_user(last_login_at=OUTDATED_BEFORE - timedelta(seconds=1))
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    await _update_and_commit(test_database_session, user_id)

    # Assert
    assert await _read_stored_last_login_at(test_database_session, user_id) == NOW


async def test_update_last_login_at_keeps_value_when_value_equals_limit(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange: the stored value is exactly one day old, so it is still fresh.
    user = build_user(last_login_at=OUTDATED_BEFORE)
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    await _update_and_commit(test_database_session, user_id)

    # Assert
    stored_last_login_at = await _read_stored_last_login_at(
        test_database_session, user_id
    )
    assert stored_last_login_at == OUTDATED_BEFORE


async def test_update_last_login_at_changes_only_given_user(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange: two accounts without any recorded activity.
    wanted_user = build_user(last_login_at=None)
    wanted_user_id = wanted_user.id
    other_user = build_user(last_login_at=None)
    other_user_id = other_user.id
    test_database_session.add_all([wanted_user, other_user])
    await test_database_session.commit()

    # Act
    await _update_and_commit(test_database_session, wanted_user_id)

    # Assert
    wanted_last_login_at = await _read_stored_last_login_at(
        test_database_session, wanted_user_id
    )
    other_last_login_at = await _read_stored_last_login_at(
        test_database_session, other_user_id
    )
    assert wanted_last_login_at == NOW
    assert other_last_login_at is None


async def test_clear_identity_hash_sets_null_when_account_is_purged(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(PURGE_STORY)

    # Arrange: also with a distinguisher, which belongs to the hash (D-375).
    purged_user = _build_purged_user_with_hash()
    purged_user.identity_distinguisher = uuid4()
    purged_user_id = purged_user.id
    test_database_session.add(purged_user)
    await test_database_session.commit()

    # Act
    await clear_identity_hash_of_purged_user(test_database_session, purged_user_id)
    await test_database_session.commit()

    # Assert
    stored_user = await _read_stored_user(test_database_session, purged_user_id)
    assert stored_user is not None
    assert stored_user.identity_hash is None
    assert stored_user.identity_distinguisher is None


async def test_clear_identity_hash_keeps_hash_when_account_is_not_purged(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(PURGE_STORY)

    # Arrange: an account that is not purged must keep its hash; the CHECK
    # `identity_hash_present_when_not_purged` would refuse a NULL anyway.
    user = build_user(identity_hash=WANTED_IDENTITY_HASH)
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    await clear_identity_hash_of_purged_user(test_database_session, user_id)
    await test_database_session.commit()

    # Assert
    stored_user = await _read_stored_user(test_database_session, user_id)
    assert stored_user is not None
    assert stored_user.identity_hash == WANTED_IDENTITY_HASH


async def test_create_user_takes_over_hash_when_purged_hash_was_cleared_first(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(PURGE_STORY)

    # Arrange: the purged account of the same person still holds the hash.
    purged_user = _build_purged_user_with_hash()
    purged_user_id = purged_user.id
    test_database_session.add(purged_user)
    await test_database_session.commit()
    new_user = replace(
        _build_new_user(previous_user_id=purged_user_id),
        identity_hash=WANTED_IDENTITY_HASH,
    )

    # Act: both writes in one transaction, then one commit (RULES §4.2).
    await clear_identity_hash_of_purged_user(test_database_session, purged_user_id)
    await create_user(test_database_session, new_user, TEST_ENCRYPTION_KEYS)
    await test_database_session.commit()

    # Assert: the hash moved from the purged row to the new row.
    stored_new_user = await _read_stored_user(test_database_session, new_user.id)
    stored_purged_user = await _read_stored_user(test_database_session, purged_user_id)
    assert stored_new_user is not None
    assert stored_purged_user is not None
    assert stored_new_user.identity_hash == WANTED_IDENTITY_HASH
    assert stored_new_user.previous_user_id == purged_user_id
    assert stored_purged_user.identity_hash is None


async def test_update_account_status_changes_row_when_current_status_matches(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange: a new account that waits for its code.
    user = build_user(account_status=AccountStatus.REGISTERED.value)
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    was_changed = await update_account_status(
        test_database_session, user_id, AccountStatus.REGISTERED, AccountStatus.VERIFIED
    )
    await test_database_session.commit()

    # Assert: the result comes from RETURNING, the status from the row.
    stored_user = await _read_stored_user(test_database_session, user_id)
    assert was_changed is True
    assert stored_user is not None
    assert stored_user.account_status == "verified"


async def test_update_account_status_keeps_row_when_current_status_differs(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange: an active account, so a change to `verified` would be seen.
    user = build_user(account_status=AccountStatus.ACTIVE.value)
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    was_changed = await update_account_status(
        test_database_session, user_id, AccountStatus.REGISTERED, AccountStatus.VERIFIED
    )
    await test_database_session.commit()

    # Assert
    stored_user = await _read_stored_user(test_database_session, user_id)
    assert was_changed is False
    assert stored_user is not None
    assert stored_user.account_status == "active"


async def test_update_account_status_keeps_other_rows_when_one_row_changes(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange: two accounts that both wait for their code.
    wanted_user = build_user(account_status=AccountStatus.REGISTERED.value)
    wanted_user_id = wanted_user.id
    other_user = build_user(account_status=AccountStatus.REGISTERED.value)
    other_user_id = other_user.id
    test_database_session.add_all([wanted_user, other_user])
    await test_database_session.commit()

    # Act
    await update_account_status(
        test_database_session,
        wanted_user_id,
        AccountStatus.REGISTERED,
        AccountStatus.VERIFIED,
    )
    await test_database_session.commit()

    # Assert
    stored_wanted_user = await _read_stored_user(test_database_session, wanted_user_id)
    stored_other_user = await _read_stored_user(test_database_session, other_user_id)
    assert stored_wanted_user is not None
    assert stored_other_user is not None
    assert stored_wanted_user.account_status == "verified"
    assert stored_other_user.account_status == "registered"


async def test_update_role_of_active_user_sets_admin_when_account_is_active(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ADMIN_ROLE_STORY)

    # Arrange: an active account with the default role `user`.
    user = build_user(account_status=AccountStatus.ACTIVE.value)
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    was_changed = await update_role_of_active_user(
        test_database_session, user_id, UserRole.USER, UserRole.ADMIN
    )
    await test_database_session.commit()

    # Assert: the result comes from RETURNING, the role from the row.
    stored_user = await _read_stored_user(test_database_session, user_id)
    assert was_changed is True
    assert stored_user is not None
    assert stored_user.role == "admin"


async def test_update_role_of_active_user_returns_false_when_role_is_not_current(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ADMIN_ROLE_STORY)

    # Arrange: an active account that is an admin already.
    user = build_user(
        account_status=AccountStatus.ACTIVE.value, role=UserRole.ADMIN.value
    )
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()

    # Act: the row must have the role `user`, so nothing changes.
    was_changed = await update_role_of_active_user(
        test_database_session, user_id, UserRole.USER, UserRole.ADMIN
    )
    await test_database_session.commit()

    # Assert
    stored_user = await _read_stored_user(test_database_session, user_id)
    assert was_changed is False
    assert stored_user is not None
    assert stored_user.role == "admin"


@pytest.mark.parametrize(
    "account_status",
    [
        AccountStatus.REGISTERED,
        AccountStatus.VERIFIED,
        AccountStatus.DELETED,
        AccountStatus.PURGED,
    ],
)
async def test_update_role_of_active_user_returns_false_when_status_is_not_active(
    test_database_session: AsyncSession, account_status: AccountStatus
) -> None:
    allure.dynamic.story(ADMIN_ROLE_STORY)

    # Arrange: an account that is not active. A purged account needs its own
    # builder, because its email and name columns are empty.
    if account_status == AccountStatus.PURGED:
        user = _build_purged_user_with_hash()
    else:
        user = build_user(account_status=account_status.value)
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    was_changed = await update_role_of_active_user(
        test_database_session, user_id, UserRole.USER, UserRole.ADMIN
    )
    await test_database_session.commit()

    # Assert
    stored_user = await _read_stored_user(test_database_session, user_id)
    assert was_changed is False
    assert stored_user is not None
    assert stored_user.role == "user"


async def test_update_role_of_active_user_returns_false_when_user_id_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ADMIN_ROLE_STORY)

    # Arrange: one active account, so a missing id check would change it.
    user = build_user(account_status=AccountStatus.ACTIVE.value)
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    was_changed = await update_role_of_active_user(
        test_database_session, uuid4(), UserRole.USER, UserRole.ADMIN
    )
    await test_database_session.commit()

    # Assert
    stored_user = await _read_stored_user(test_database_session, user_id)
    assert was_changed is False
    assert stored_user is not None
    assert stored_user.role == "user"


async def test_update_role_of_active_user_keeps_other_rows_when_one_row_changes(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ADMIN_ROLE_STORY)

    # Arrange: two active accounts with the role `user`.
    wanted_user = build_user(account_status=AccountStatus.ACTIVE.value)
    wanted_user_id = wanted_user.id
    other_user = build_user(account_status=AccountStatus.ACTIVE.value)
    other_user_id = other_user.id
    test_database_session.add_all([wanted_user, other_user])
    await test_database_session.commit()

    # Act
    await update_role_of_active_user(
        test_database_session, wanted_user_id, UserRole.USER, UserRole.ADMIN
    )
    await test_database_session.commit()

    # Assert
    stored_wanted_user = await _read_stored_user(test_database_session, wanted_user_id)
    stored_other_user = await _read_stored_user(test_database_session, other_user_id)
    assert stored_wanted_user is not None
    assert stored_other_user is not None
    assert stored_wanted_user.role == "admin"
    assert stored_other_user.role == "user"


async def test_create_user_stores_encrypted_identity_when_user_is_new(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    new_user = _build_new_user()

    # Act
    await create_user(test_database_session, new_user, TEST_ENCRYPTION_KEYS)
    await test_database_session.commit()

    # Assert: the row has the caller's id, and each value unlocks only with
    # exactly this table, column and row id (MEMORY D-122).
    stored_user = await _read_stored_user(test_database_session, new_user.id)
    assert stored_user is not None
    assert stored_user.id == new_user.id
    unlocked_first_name = _unlock_stored_value(
        stored_user.first_name_encrypted, "first_name_encrypted", stored_user.id
    )
    unlocked_last_name = _unlock_stored_value(
        stored_user.last_name_encrypted, "last_name_encrypted", stored_user.id
    )
    unlocked_date_of_birth = _unlock_stored_value(
        stored_user.date_of_birth_encrypted, "date_of_birth_encrypted", stored_user.id
    )
    assert unlocked_first_name == "Rahim"
    assert unlocked_last_name == "Uddin"
    assert unlocked_date_of_birth == "1990-05-17"

    # Every value starts with the current key version and hides the text.
    for stored_value, plaintext in (
        (stored_user.first_name_encrypted, b"Rahim"),
        (stored_user.last_name_encrypted, b"Uddin"),
        (stored_user.date_of_birth_encrypted, b"1990-05-17"),
    ):
        assert stored_value is not None
        assert stored_value[0] == TEST_ENCRYPTION_KEYS.current_version
        assert plaintext not in stored_value


async def test_create_user_returns_database_defaults_when_user_is_new(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REPOSITORY_STORY)

    # Arrange
    new_user = _build_new_user()

    # Act
    decrypted_user = await create_user(
        test_database_session, new_user, TEST_ENCRYPTION_KEYS
    )

    # Assert: the values that the database sets, and the plain identity.
    assert decrypted_user.id == new_user.id
    assert CUSTOMER_NUMBER_PATTERN.fullmatch(decrypted_user.customer_number)
    assert decrypted_user.role == UserRole.USER
    assert decrypted_user.reminder_email_enabled is True
    assert decrypted_user.reminder_push_enabled is False
    assert decrypted_user.reminder_days_before_deadline == (7, 3, 1)
    assert decrypted_user.created_at.tzinfo is not None
    assert decrypted_user.first_name == "Rahim"
    assert decrypted_user.last_name == "Uddin"
    assert decrypted_user.date_of_birth == date(1990, 5, 17)
    assert decrypted_user.address_line is None
    assert decrypted_user.postal_code is None
    assert decrypted_user.city is None


async def test_create_user_stores_given_plain_columns_when_user_is_new(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REPOSITORY_STORY)

    # Arrange: a purged account of the same person (DATA_MODEL §5).
    purged_user = build_user(
        account_status=AccountStatus.PURGED.value,
        email=None,
        first_name_encrypted=None,
        last_name_encrypted=None,
        date_of_birth_encrypted=None,
        identity_hash=None,
    )
    purged_user_id = purged_user.id
    test_database_session.add(purged_user)
    await test_database_session.commit()
    new_user = _build_new_user(previous_user_id=purged_user_id)

    # Act
    await create_user(test_database_session, new_user, TEST_ENCRYPTION_KEYS)
    await test_database_session.commit()

    # Assert
    stored_user = await _read_stored_user(test_database_session, new_user.id)
    assert stored_user is not None
    assert stored_user.email == new_user.email
    assert stored_user.identity_hash == new_user.identity_hash
    assert stored_user.previous_user_id == purged_user_id
    assert stored_user.account_status == AccountStatus.REGISTERED
    assert stored_user.disclaimer_accepted_at == DISCLAIMER_ACCEPTED_AT
    assert stored_user.privacy_terms_accepted_at == PRIVACY_TERMS_ACCEPTED_AT


async def test_get_decrypted_user_by_id_returns_plain_values_when_row_exists(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: a row with identity and address, encrypted by the test.
    user = build_user_with_encrypted_values(FIRST_IDENTITY, FIRST_ADDRESS)
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()
    test_database_session.expunge_all()

    # Act
    decrypted_user = await get_decrypted_user_by_id(
        test_database_session, user_id, TEST_ENCRYPTION_KEYS
    )

    # Assert
    assert decrypted_user is not None
    assert decrypted_user.first_name == "Rahim"
    assert decrypted_user.last_name == "Uddin"
    assert decrypted_user.date_of_birth == date(1990, 5, 17)
    assert decrypted_user.address_line == "Musterstraße 1"
    assert decrypted_user.postal_code == "10115"
    assert decrypted_user.city == "Berlin"


async def test_get_decrypted_user_by_id_returns_none_when_row_does_not_exist(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REPOSITORY_STORY)

    # Arrange: one account with another id.
    test_database_session.add(build_user_with_encrypted_values(FIRST_IDENTITY, None))
    await test_database_session.commit()

    # Act
    decrypted_user = await get_decrypted_user_by_id(
        test_database_session, uuid4(), TEST_ENCRYPTION_KEYS
    )

    # Assert
    assert decrypted_user is None


async def test_get_decrypted_user_by_id_returns_empty_identity_when_account_is_purged(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange: a purged account keeps no identity data (DATA_MODEL §5).
    purged_user = build_user(
        account_status=AccountStatus.PURGED.value,
        email=None,
        first_name_encrypted=None,
        last_name_encrypted=None,
        date_of_birth_encrypted=None,
        identity_hash=None,
    )
    purged_user_id = purged_user.id
    test_database_session.add(purged_user)
    await test_database_session.commit()
    test_database_session.expunge_all()

    # Act
    decrypted_user = await get_decrypted_user_by_id(
        test_database_session, purged_user_id, TEST_ENCRYPTION_KEYS
    )

    # Assert
    assert decrypted_user is not None
    assert decrypted_user.first_name is None
    assert decrypted_user.last_name is None
    assert decrypted_user.date_of_birth is None
    assert decrypted_user.address_line is None
    assert decrypted_user.postal_code is None
    assert decrypted_user.city is None


async def test_get_decrypted_user_by_id_reads_old_key_version_when_current_key_changed(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(KEY_CHANGE_STORY)

    # Arrange: the row was written with key version 1.
    user = build_user_with_encrypted_values(
        FIRST_IDENTITY, FIRST_ADDRESS, TEST_ENCRYPTION_KEYS
    )
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()
    test_database_session.expunge_all()

    # Act: read after version 2 became the current key (DATA_MODEL §5).
    decrypted_user = await get_decrypted_user_by_id(
        test_database_session, user_id, ENCRYPTION_KEYS_AFTER_KEY_CHANGE
    )

    # Assert
    assert decrypted_user is not None
    assert decrypted_user.first_name == "Rahim"
    assert decrypted_user.city == "Berlin"


async def test_update_user_identity_stores_new_encrypted_values_when_row_exists(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    user = build_user_with_encrypted_values(FIRST_IDENTITY, FIRST_ADDRESS)
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()
    test_database_session.expunge_all()
    new_identity_hash = uuid4().hex * 2

    # Act
    decrypted_user = await update_user_identity(
        test_database_session,
        user_id,
        SECOND_IDENTITY,
        new_identity_hash,
        TEST_ENCRYPTION_KEYS,
    )
    await test_database_session.commit()

    # Assert: the result has the new identity and the old address.
    assert decrypted_user is not None
    assert decrypted_user.first_name == "Karim"
    assert decrypted_user.last_name == "Hossain"
    assert decrypted_user.date_of_birth == date(1985, 8, 23)
    assert decrypted_user.address_line == "Musterstraße 1"

    # Assert: the stored values unlock only with this table, column and row.
    stored_user = await _read_stored_user(test_database_session, user_id)
    assert stored_user is not None
    assert stored_user.identity_hash == new_identity_hash
    unlocked_first_name = _unlock_stored_value(
        stored_user.first_name_encrypted, "first_name_encrypted", stored_user.id
    )
    unlocked_last_name = _unlock_stored_value(
        stored_user.last_name_encrypted, "last_name_encrypted", stored_user.id
    )
    unlocked_date_of_birth = _unlock_stored_value(
        stored_user.date_of_birth_encrypted, "date_of_birth_encrypted", stored_user.id
    )
    assert unlocked_first_name == "Karim"
    assert unlocked_last_name == "Hossain"
    assert unlocked_date_of_birth == "1985-08-23"


async def test_update_user_identity_returns_none_when_row_does_not_exist(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REPOSITORY_STORY)

    # Act
    decrypted_user = await update_user_identity(
        test_database_session,
        uuid4(),
        SECOND_IDENTITY,
        uuid4().hex * 2,
        TEST_ENCRYPTION_KEYS,
    )

    # Assert
    assert decrypted_user is None


async def test_update_user_address_stores_encrypted_values_when_row_exists(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ENCRYPTION_STORY)

    # Arrange
    user = build_user_with_encrypted_values(FIRST_IDENTITY, FIRST_ADDRESS)
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()
    test_database_session.expunge_all()

    # Act
    decrypted_user = await update_user_address(
        test_database_session, user_id, SECOND_ADDRESS, TEST_ENCRYPTION_KEYS
    )
    await test_database_session.commit()

    # Assert: the result has the new address and the old identity.
    assert decrypted_user is not None
    assert decrypted_user.address_line == "Beispielweg 7"
    assert decrypted_user.postal_code == "20095"
    assert decrypted_user.city == "Hamburg"
    assert decrypted_user.first_name == "Rahim"

    # Assert: the stored values unlock only with this table, column and row.
    stored_user = await _read_stored_user(test_database_session, user_id)
    assert stored_user is not None
    unlocked_address_line = _unlock_stored_value(
        stored_user.address_line_encrypted, "address_line_encrypted", stored_user.id
    )
    unlocked_postal_code = _unlock_stored_value(
        stored_user.postal_code_encrypted, "postal_code_encrypted", stored_user.id
    )
    unlocked_city = _unlock_stored_value(
        stored_user.city_encrypted, "city_encrypted", stored_user.id
    )
    assert unlocked_address_line == "Beispielweg 7"
    assert unlocked_postal_code == "20095"
    assert unlocked_city == "Hamburg"


async def test_update_user_address_returns_none_when_row_does_not_exist(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REPOSITORY_STORY)

    # Act
    decrypted_user = await update_user_address(
        test_database_session, uuid4(), SECOND_ADDRESS, TEST_ENCRYPTION_KEYS
    )

    # Assert
    assert decrypted_user is None


async def _save_account_for_completion(
    test_database_session: AsyncSession,
    account_status: AccountStatus,
    address: UserAddress | None,
    profile_completed_at: datetime | None,
) -> UUID:
    user = build_user_with_encrypted_values(FIRST_IDENTITY, address)
    user.account_status = account_status.value
    user.profile_completed_at = profile_completed_at
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()
    return user_id


async def test_complete_user_profile_activates_verified_account(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(PROFILE_COMPLETION_STORY)

    # Arrange
    user_id = await _save_account_for_completion(
        test_database_session, AccountStatus.VERIFIED, None, None
    )
    test_database_session.expunge_all()

    # Act
    decrypted_user = await complete_user_profile(
        test_database_session, user_id, SECOND_ADDRESS, NOW, TEST_ENCRYPTION_KEYS
    )
    await test_database_session.commit()

    # Assert
    assert decrypted_user is not None
    assert decrypted_user.account_status == AccountStatus.ACTIVE
    assert decrypted_user.profile_completed_at == NOW
    stored_user = await _read_stored_user(test_database_session, user_id)
    assert stored_user is not None
    unlocked_address_line = _unlock_stored_value(
        stored_user.address_line_encrypted, "address_line_encrypted", stored_user.id
    )
    unlocked_postal_code = _unlock_stored_value(
        stored_user.postal_code_encrypted, "postal_code_encrypted", stored_user.id
    )
    unlocked_city = _unlock_stored_value(
        stored_user.city_encrypted, "city_encrypted", stored_user.id
    )
    assert unlocked_address_line == "Beispielweg 7"
    assert unlocked_postal_code == "20095"
    assert unlocked_city == "Hamburg"


async def test_complete_user_profile_returns_none_when_account_is_active(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(PROFILE_COMPLETION_STORY)

    # Arrange
    user_id = await _save_account_for_completion(
        test_database_session, AccountStatus.ACTIVE, FIRST_ADDRESS, OUTDATED_BEFORE
    )
    test_database_session.expunge_all()

    # Act
    decrypted_user = await complete_user_profile(
        test_database_session, user_id, SECOND_ADDRESS, NOW, TEST_ENCRYPTION_KEYS
    )
    await test_database_session.commit()

    # Assert
    assert decrypted_user is None
    stored_user = await _read_stored_user(test_database_session, user_id)
    assert stored_user is not None
    assert stored_user.account_status == AccountStatus.ACTIVE
    assert stored_user.profile_completed_at == OUTDATED_BEFORE
    unlocked_city = _unlock_stored_value(
        stored_user.city_encrypted, "city_encrypted", stored_user.id
    )
    assert unlocked_city == FIRST_ADDRESS.city


async def test_complete_user_profile_keeps_older_completion_time(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(PROFILE_COMPLETION_STORY)

    # Arrange
    user_id = await _save_account_for_completion(
        test_database_session, AccountStatus.VERIFIED, None, OUTDATED_BEFORE
    )
    test_database_session.expunge_all()

    # Act
    decrypted_user = await complete_user_profile(
        test_database_session, user_id, SECOND_ADDRESS, NOW, TEST_ENCRYPTION_KEYS
    )

    # Assert
    assert decrypted_user is not None
    assert decrypted_user.account_status == AccountStatus.ACTIVE
    assert decrypted_user.profile_completed_at == OUTDATED_BEFORE


async def test_complete_user_profile_returns_new_values_of_loaded_row(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(PROFILE_COMPLETION_STORY)

    # Arrange: the session already holds the row, as in `PATCH /me`.
    user_id = await _save_account_for_completion(
        test_database_session, AccountStatus.VERIFIED, None, None
    )
    loaded_user = await get_user_by_id(test_database_session, user_id)
    assert loaded_user is not None
    updated_at_before_call = loaded_user.updated_at

    # Act
    decrypted_user = await complete_user_profile(
        test_database_session, user_id, SECOND_ADDRESS, NOW, TEST_ENCRYPTION_KEYS
    )

    # Assert
    assert decrypted_user is not None
    assert decrypted_user.account_status == AccountStatus.ACTIVE
    assert decrypted_user.profile_completed_at == NOW
    assert decrypted_user.updated_at > updated_at_before_call
    assert loaded_user.account_status == AccountStatus.ACTIVE


async def test_replace_reactivation_code_inserts_row_when_user_has_no_code(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REPOSITORY_STORY)

    # Arrange
    user = build_user()
    test_database_session.add(user)
    await test_database_session.flush()
    expires_at = datetime.now(UTC) + timedelta(minutes=15)

    # Act
    reactivation_code = await replace_reactivation_code(
        test_database_session, user.id, "a" * 64, expires_at
    )

    # Assert
    assert reactivation_code.user_id == user.id
    assert reactivation_code.code_hash == "a" * 64
    assert reactivation_code.expires_at == expires_at
    assert reactivation_code.used_at is None
    assert reactivation_code.failed_attempt_count == 0


async def test_replace_reactivation_code_resets_used_at_and_count_of_old_code(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REPOSITORY_STORY)

    # Arrange: an old code that was used and has failed attempts.
    user = build_user()
    test_database_session.add(user)
    await test_database_session.flush()
    old_reactivation_code = build_reactivation_code(
        user.id,
        code_hash="b" * 64,
        used_at=datetime.now(UTC),
        failed_attempt_count=3,
    )
    test_database_session.add(old_reactivation_code)
    await test_database_session.flush()
    new_expires_at = datetime.now(UTC) + timedelta(minutes=30)

    # Act
    reactivation_code = await replace_reactivation_code(
        test_database_session, user.id, "a" * 64, new_expires_at
    )

    # Assert: the same row, with every value of the new code.
    row_count = await test_database_session.scalar(
        select(func.count())
        .select_from(ReactivationCode)
        .where(ReactivationCode.user_id == user.id)
    )
    assert row_count == 1
    assert reactivation_code.id == old_reactivation_code.id
    assert reactivation_code.code_hash == "a" * 64
    assert reactivation_code.expires_at == new_expires_at
    assert reactivation_code.used_at is None
    assert reactivation_code.failed_attempt_count == 0


async def test_get_reactivation_code_by_user_id_returns_none_for_other_users_code(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REPOSITORY_STORY)

    # Arrange: only the owner has a code.
    owner = build_user()
    other_user = build_user()
    test_database_session.add_all([owner, other_user])
    await test_database_session.flush()
    test_database_session.add(build_reactivation_code(owner.id))
    await test_database_session.flush()

    # Act
    reactivation_code = await get_reactivation_code_by_user_id(
        test_database_session, other_user.id
    )

    # Assert
    assert reactivation_code is None


async def test_get_reactivation_code_by_user_id_returns_code_when_user_has_one(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REPOSITORY_STORY)

    # Arrange
    user = build_user()
    test_database_session.add(user)
    await test_database_session.flush()
    stored_reactivation_code = build_reactivation_code(user.id)
    test_database_session.add(stored_reactivation_code)
    await test_database_session.flush()

    # Act
    reactivation_code = await get_reactivation_code_by_user_id(
        test_database_session, user.id
    )

    # Assert
    assert reactivation_code is not None
    assert reactivation_code.id == stored_reactivation_code.id
