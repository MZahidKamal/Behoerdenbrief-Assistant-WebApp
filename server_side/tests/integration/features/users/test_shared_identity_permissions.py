"""Integration tests: `shared_identity_permissions` and the identity distinguisher.

A refused row must name its own constraint, so a test can never pass because of
another error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls `asyncio.run(...)`.
"""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from pydantic import SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.users.constants import AccountStatus
from app.features.users.models import SharedIdentityPermission, User
from app.features.users.repository import (
    NewUser,
    create_user,
    delete_ended_shared_identity_permissions,
    has_open_shared_identity_permission,
    save_shared_identity_permission,
    update_user_identity,
    use_shared_identity_permission,
)
from tests.factories.users import build_user
from tests.support.database_rows import add_and_flush
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.encrypted_account_rows import (
    FIRST_ADDRESS,
    FIRST_IDENTITY,
    TEST_ENCRYPTION_KEYS,
    build_user_with_encrypted_values,
)
from tests.support.migrations import (
    build_alembic_configuration_for_test_database,
    open_default_rights_at_revision,
)
from tests.support.table_catalog import (
    DENY_ALL_ROW_LEVEL_SECURITY,
    read_check_names,
    read_index_definitions,
    read_model_check_names,
    read_row_level_security,
)
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("users")]

TABLE_STORY = "DATA_MODEL §3.1"
RULE_STORY = "MEMORY D-375"
TABLE_NAME = "shared_identity_permissions"

# The migration just before `add_shared_identity_permissions`.
PREVIOUS_MIGRATION_REVISION_ID = "e2b7c94f1a58"

EMAIL = "second.person@example.test"
OTHER_EMAIL = "third.person@example.test"
NOW = datetime(2026, 12, 30, 9, 0, tzinfo=UTC)
ONE_SECOND = timedelta(seconds=1)
SHARED_HASH = "a" * 64


async def _read_permission(session: AsyncSession, email: str) -> tuple[object, ...]:
    row = await session.execute(
        select(
            SharedIdentityPermission.expires_at, SharedIdentityPermission.used_at
        ).where(SharedIdentityPermission.email == email)
    )
    return tuple(row.one())


async def test_a_permission_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    permission = SharedIdentityPermission(email=EMAIL, expires_at=NOW)
    await add_and_flush(test_database_session, permission)

    # `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(permission.id, UUID)
    assert permission.used_at is None
    assert (permission.created_at, permission.updated_at) == (
        current_time,
        current_time,
    )


@pytest.mark.parametrize(
    ("email", "check_name"),
    [
        ("Second.Person@example.test", "email_lowercase"),
        ("a" * 243 + "@example.com", "email_length"),
    ],
    ids=["capital_letters", "255_characters"],
)
async def test_a_permission_rejects_a_wrong_email(
    test_database_session: AsyncSession, email: str, check_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    with pytest.raises(IntegrityError, match=f'"ck_{TABLE_NAME}_{check_name}"'):
        await add_and_flush(
            test_database_session,
            SharedIdentityPermission(email=email, expires_at=NOW),
        )


async def test_the_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    assert await read_index_definitions(test_database_session, TABLE_NAME) == [
        "CREATE UNIQUE INDEX pk_shared_identity_permissions "
        "ON public.shared_identity_permissions USING btree (id)",
        "CREATE UNIQUE INDEX uq_shared_identity_permissions_email "
        "ON public.shared_identity_permissions USING btree (email)",
    ]


async def test_the_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    assert (
        await read_row_level_security(test_database_session, TABLE_NAME)
        == DENY_ALL_ROW_LEVEL_SECURITY
    )


async def test_the_check_names_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    database_check_names = await read_check_names(test_database_session, TABLE_NAME)

    assert len(database_check_names) == 2
    assert database_check_names == read_model_check_names(TABLE_NAME)


async def test_a_new_permission_renews_a_used_one(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RULE_STORY)
    await save_shared_identity_permission(test_database_session, EMAIL, NOW)
    await use_shared_identity_permission(test_database_session, EMAIL, NOW - ONE_SECOND)
    await save_shared_identity_permission(test_database_session, OTHER_EMAIL, NOW)

    new_end = NOW + timedelta(days=14)
    await save_shared_identity_permission(test_database_session, EMAIL, new_end)

    # One row for the email, and the other email keeps its own.
    assert await _read_permission(test_database_session, EMAIL) == (new_end, None)
    assert await _read_permission(test_database_session, OTHER_EMAIL) == (NOW, None)


async def test_a_permission_works_one_time(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RULE_STORY)
    end = NOW + ONE_SECOND
    await save_shared_identity_permission(test_database_session, EMAIL, end)
    await save_shared_identity_permission(test_database_session, OTHER_EMAIL, end)

    was_open = await has_open_shared_identity_permission(
        test_database_session, EMAIL, NOW
    )
    uses = [
        await use_shared_identity_permission(test_database_session, EMAIL, NOW)
        for _ in range(2)
    ]

    assert was_open is True
    assert uses == [True, False]
    assert not await has_open_shared_identity_permission(
        test_database_session, EMAIL, NOW
    )
    assert await _read_permission(test_database_session, EMAIL) == (end, NOW)
    assert await _read_permission(test_database_session, OTHER_EMAIL) == (end, None)


@pytest.mark.parametrize("email", [EMAIL, OTHER_EMAIL], ids=["over", "unknown"])
async def test_a_permission_that_is_over_or_unknown_does_not_work(
    test_database_session: AsyncSession, email: str
) -> None:
    allure.dynamic.story(RULE_STORY)
    await save_shared_identity_permission(test_database_session, EMAIL, NOW)

    assert not await has_open_shared_identity_permission(
        test_database_session, email, NOW
    )
    assert not await use_shared_identity_permission(test_database_session, email, NOW)


async def test_only_ended_permissions_are_deleted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.10")
    test_database_session.add_all(
        [
            SharedIdentityPermission(
                email="open@example.test", expires_at=NOW + ONE_SECOND
            ),
            SharedIdentityPermission(email="over@example.test", expires_at=NOW),
            SharedIdentityPermission(
                email="used@example.test", expires_at=NOW + ONE_SECOND, used_at=NOW
            ),
        ]
    )
    await test_database_session.flush()

    deleted_count = await delete_ended_shared_identity_permissions(
        test_database_session, NOW
    )

    left_emails = await test_database_session.scalars(
        select(SharedIdentityPermission.email)
    )
    assert deleted_count == 2
    assert left_emails.all() == ["open@example.test"]


async def test_a_hash_is_unique_without_a_distinguisher(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RULE_STORY)
    # Two people with a permission may share the hash of the first account.
    for distinguisher in (None, uuid4(), uuid4()):
        await add_and_flush(
            test_database_session,
            build_user(identity_hash=SHARED_HASH, identity_distinguisher=distinguisher),
        )

    with pytest.raises(IntegrityError, match='"uq_users_identity_hash"'):
        await add_and_flush(
            test_database_session, build_user(identity_hash=SHARED_HASH)
        )


async def test_a_distinguisher_never_stays_without_a_hash(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)
    purged_user = build_user(
        account_status=AccountStatus.PURGED.value,
        email=None,
        first_name_encrypted=None,
        last_name_encrypted=None,
        date_of_birth_encrypted=None,
        identity_hash=None,
        identity_distinguisher=uuid4(),
    )

    with pytest.raises(
        IntegrityError, match='"ck_users_identity_distinguisher_only_with_hash"'
    ):
        await add_and_flush(test_database_session, purged_user)


@pytest.mark.parametrize("identity_distinguisher", [None, uuid4()])
async def test_create_user_stores_the_distinguisher(
    test_database_session: AsyncSession, identity_distinguisher: UUID | None
) -> None:
    allure.dynamic.story(RULE_STORY)
    new_user = NewUser(
        id=uuid4(),
        email=EMAIL,
        identity=FIRST_IDENTITY,
        identity_hash=SHARED_HASH,
        previous_user_id=None,
        account_status=AccountStatus.REGISTERED,
        disclaimer_accepted_at=NOW,
        privacy_terms_accepted_at=NOW,
        identity_distinguisher=identity_distinguisher,
    )

    await create_user(test_database_session, new_user, TEST_ENCRYPTION_KEYS)

    stored_value = await test_database_session.scalar(
        select(User.identity_distinguisher).where(User.id == new_user.id)
    )
    assert stored_value == identity_distinguisher


@pytest.mark.parametrize(
    ("new_hash", "is_kept"),
    [(SHARED_HASH, True), ("b" * 64, False)],
    ids=["same_identity", "other_identity"],
)
async def test_the_distinguisher_goes_only_when_the_identity_changes(
    test_database_session: AsyncSession, new_hash: str, *, is_kept: bool
) -> None:
    allure.dynamic.story(RULE_STORY)
    distinguisher = uuid4()
    user = build_user_with_encrypted_values(FIRST_IDENTITY, FIRST_ADDRESS)
    user.identity_hash = SHARED_HASH
    user.identity_distinguisher = distinguisher
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.flush()

    await update_user_identity(
        test_database_session,
        user_id,
        replace(FIRST_IDENTITY, first_name="RAHIM"),
        new_hash,
        TEST_ENCRYPTION_KEYS,
    )

    row = await test_database_session.execute(
        select(User.identity_hash, User.identity_distinguisher).where(
            User.id == user_id
        )
    )
    assert tuple(row.one()) == (new_hash, distinguisher if is_kept else None)


def test_upgrade_revokes_the_rights_when_default_rights_are_open(
    emptied_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Without open default rights, this test would pass even if the migration
    # revoked nothing (MEMORY D-205).
    with open_default_rights_at_revision(
        emptied_database_url, PREVIOUS_MIGRATION_REVISION_ID
    ) as alembic_configuration:
        command.upgrade(alembic_configuration, "head")

        rights_by_role = asyncio.run(
            read_table_rights(emptied_database_url, f"public.{TABLE_NAME}")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


async def _read_hashes(session: AsyncSession) -> list[tuple[object, ...]]:
    rows = await session.execute(
        text("SELECT id, identity_hash FROM users ORDER BY identity_hash")
    )
    return [tuple(row) for row in rows]


async def _read_schema_parts(session: AsyncSession) -> tuple[bool, bool, str]:
    """Tell about the new table, the new column and the form of the unique rule."""
    row = await session.execute(
        text(
            "SELECT to_regclass('public.shared_identity_permissions') IS NOT NULL, "
            "EXISTS (SELECT 1 FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = 'users' "
            "AND column_name = 'identity_distinguisher'), "
            "pg_get_indexdef('public.uq_users_identity_hash'::regclass)"
        )
    )
    has_table, has_column, definition = row.one()
    return has_table, has_column, definition


OLD_SCHEMA_PARTS = (
    False,
    False,
    "CREATE UNIQUE INDEX uq_users_identity_hash ON public.users "
    "USING btree (identity_hash)",
)
NEW_SCHEMA_PARTS = (
    True,
    True,
    f"{OLD_SCHEMA_PARTS[2]} WHERE (identity_distinguisher IS NULL)",
)


def test_down_and_up_keep_every_account_and_hash(
    emptied_database_url: SecretStr,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    async def save_rows(session: AsyncSession) -> None:
        # One of them had a permission, but nobody shares the hash any more.
        session.add_all(
            [
                build_user(identity_hash=SHARED_HASH),
                build_user(identity_hash="b" * 64, identity_distinguisher=uuid4()),
            ]
        )
        await session.flush()

    asyncio.run(use_own_session(emptied_database_url, save_rows))
    rows_before = asyncio.run(use_own_session(emptied_database_url, _read_hashes))
    configuration = build_alembic_configuration_for_test_database(emptied_database_url)

    try:
        command.downgrade(configuration, PREVIOUS_MIGRATION_REVISION_ID)
        rows_below = asyncio.run(use_own_session(emptied_database_url, _read_hashes))
        parts_below = asyncio.run(
            use_own_session(emptied_database_url, _read_schema_parts)
        )
    finally:
        # The other tests need the newest version.
        command.upgrade(configuration, "head")

    assert len(rows_before) == 2
    assert rows_below == rows_before
    assert parts_below == OLD_SCHEMA_PARTS
    assert (
        asyncio.run(use_own_session(emptied_database_url, _read_hashes)) == rows_before
    )
    assert (
        asyncio.run(use_own_session(emptied_database_url, _read_schema_parts))
        == NEW_SCHEMA_PARTS
    )


def test_downgrade_stops_when_two_accounts_share_a_hash(
    emptied_database_url: SecretStr,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    async def save_rows(session: AsyncSession) -> None:
        session.add_all(
            [
                build_user(identity_hash=SHARED_HASH),
                build_user(identity_hash=SHARED_HASH, identity_distinguisher=uuid4()),
            ]
        )
        await session.flush()

    asyncio.run(use_own_session(emptied_database_url, save_rows))
    configuration = build_alembic_configuration_for_test_database(emptied_database_url)

    try:
        with pytest.raises(RuntimeError, match="Two accounts have the same identity"):
            command.downgrade(configuration, PREVIOUS_MIGRATION_REVISION_ID)
        rows_after = asyncio.run(use_own_session(emptied_database_url, _read_hashes))
        parts_after = asyncio.run(
            use_own_session(emptied_database_url, _read_schema_parts)
        )
    finally:
        command.upgrade(configuration, "head")

    # Nothing was changed: no account is lost and the rule is still there.
    assert [identity_hash for _, identity_hash in rows_after] == [SHARED_HASH] * 2
    assert parts_after == NEW_SCHEMA_PARTS
