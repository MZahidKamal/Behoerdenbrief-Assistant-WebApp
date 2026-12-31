"""Integration tests: the full-stack clean-up on the migrated TestDB.

The rows of other users must stay exactly as they are, so the tests compare
the number and the fingerprint of the rows of every table (TASKS T-358).
"""

import json
from datetime import UTC, datetime
from uuid import UUID

import allure
import pytest
from sqlalchemy import text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.admin.constants import AdminAuditActionType
from app.features.admin.models import AdminAuditLog
from app.features.billing.constants import PlanType, SubscriptionStatus
from app.features.billing.models import Plan
from app.features.letters.constants import LetterKind, LetterProcessingStatus
from app.features.letters.models import Letter
from app.features.transactions.constants import ToolCallerType
from app.features.transactions.models import LlmToolCall
from app.features.users.models import SharedIdentityPermission, User
from scripts.full_stack_clean_up import (
    CleanUpRefusedError,
    count_accounts_of_address,
    count_all_rows,
    count_push_devices_of_address,
    delete_auth_log_entries_of_test_users,
    delete_rows_of_test_users,
    read_trial_duration_days,
)
from tests.factories.billing import build_invoice, build_plan
from tests.factories.letters import build_letter, build_letter_page
from tests.factories.mcp_access_tokens import build_mcp_access_token
from tests.factories.reactivation_codes import build_reactivation_code
from tests.factories.transactions import (
    build_llm_tool_call_column_values,
    build_token_usage,
    build_transaction,
)
from tests.factories.users import build_user
from tests.support.database_rows import (
    add_and_flush,
    add_subscription_of_user,
    count_rows,
)
from tests.support.push_subscription_rows import (
    build_browser_target,
    build_push_subscription,
)

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3).
CLEAN_UP_STORY = "ARCHITECTURE §9.3"

FIRST_RESERVED_ADDRESS = "e2e-0123456789ab-1@full-stack-tests.example.com"
SECOND_RESERVED_ADDRESS = "e2e-0123456789ab-2@full-stack-tests.example.com"
# It starts like a reserved address, but it is none.
FOREIGN_ADDRESS = "e2e-someone@full-stack-tests.example.com"

# The clean-up keeps the plans and prices that the test itself makes.
PLAN_TABLES = {"public.plans", "public.plan_prices"}


async def _save_account_with_all_rows(session: AsyncSession, email: str) -> UUID:
    # At least one row in every table that points to a user.
    user = build_user(email=email)
    await add_and_flush(session, user)
    letter = build_letter(user.id, LetterKind.UPLOADED, LetterProcessingStatus.QUEUED)
    await add_and_flush(session, letter)
    transaction = build_transaction(user.id, letter_id=letter.id)
    await add_and_flush(session, transaction)
    access_token = build_mcp_access_token(user.id)
    await add_and_flush(session, access_token)
    subscription = await add_subscription_of_user(
        session, user.id, SubscriptionStatus.ACTIVE
    )
    session.add_all(
        [
            build_token_usage(transaction.id),
            *(
                LlmToolCall(
                    **build_llm_tool_call_column_values(
                        caller_type,
                        transaction_id=transaction.id,
                        mcp_access_token_id=access_token.id,
                    )
                )
                for caller_type in (
                    ToolCallerType.APPLICATION,
                    ToolCallerType.MCP_HTTP,
                )
            ),
            AdminAuditLog(
                admin_user_id=user.id,
                action_type=AdminAuditActionType.VIEW,
                target_table="users",
            ),
            build_invoice(user.id, subscription.id),
            build_reactivation_code(user.id),
            build_push_subscription(user.id, build_browser_target(user.id.hex)),
            SharedIdentityPermission(
                email=email, expires_at=datetime(2099, 1, 1, tzinfo=UTC)
            ),
        ]
    )
    await session.flush()
    return user.id


async def _count_rows_without_plans(session: AsyncSession) -> dict[str, str]:
    counts = await count_all_rows(session)
    return {name: count for name, count in counts.items() if name not in PLAN_TABLES}


async def test_clean_up_deletes_only_the_rows_of_the_test_users(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)
    session = test_database_session
    await _save_account_with_all_rows(session, FOREIGN_ADDRESS)
    counts_before = await _count_rows_without_plans(session)
    first_user_id = await _save_account_with_all_rows(session, FIRST_RESERVED_ADDRESS)
    second_user_id = await _save_account_with_all_rows(session, SECOND_RESERVED_ADDRESS)
    # A new account can point to the deleted one before it.
    await session.execute(
        update(User)
        .where(User.id == second_user_id)
        .values(previous_user_id=first_user_id)
    )
    counts_with_test_users = await _count_rows_without_plans(session)

    deleted_users = await delete_rows_of_test_users(session)

    assert deleted_users == 2
    assert counts_with_test_users != counts_before
    assert await _count_rows_without_plans(session) == counts_before


async def test_clean_up_turns_the_triggers_on_again(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)
    session = test_database_session
    await _save_account_with_all_rows(session, FOREIGN_ADDRESS)
    await _save_account_with_all_rows(session, FIRST_RESERVED_ADDRESS)

    await delete_rows_of_test_users(session)

    # The same transaction refuses a delete again.
    with pytest.raises(DBAPIError):
        await session.execute(text("DELETE FROM transactions"))


async def test_clean_up_refuses_a_test_user_with_a_stored_file(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)
    session = test_database_session
    user_id = await _save_account_with_all_rows(session, FIRST_RESERVED_ADDRESS)
    letter = build_letter(user_id, LetterKind.UPLOADED, LetterProcessingStatus.QUEUED)
    await add_and_flush(session, letter)
    await add_and_flush(session, build_letter_page(letter.id))

    with pytest.raises(CleanUpRefusedError, match="letter_pages"):
        await delete_rows_of_test_users(session)

    assert await count_rows(session, Letter) == 2


async def test_clean_up_without_a_test_user_changes_nothing(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)
    session = test_database_session
    await _save_account_with_all_rows(session, FOREIGN_ADDRESS)
    counts_before = await count_all_rows(session)

    assert await delete_rows_of_test_users(session) == 0

    assert await count_all_rows(session) == counts_before


async def test_clean_up_deletes_only_auth_log_entries_of_test_users(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)
    session = test_database_session
    # The TestDB has no log of Supabase Auth. This table is rolled back.
    await session.execute(text("CREATE SCHEMA IF NOT EXISTS auth"))
    await session.execute(
        text("CREATE TABLE auth.audit_log_entries (id integer, payload json)")
    )
    payloads = [
        {"actor_username": FIRST_RESERVED_ADDRESS, "action": "login"},
        # The secret key deletes a user, so the user is only in the traits.
        {"actor_username": "service", "traits": {"user_email": FIRST_RESERVED_ADDRESS}},
        {"actor_username": FOREIGN_ADDRESS, "action": FIRST_RESERVED_ADDRESS},
        {"actor_username": f"x{FIRST_RESERVED_ADDRESS}"},
        {},
    ]
    for entry_id, payload in enumerate(payloads):
        await session.execute(
            text("INSERT INTO auth.audit_log_entries VALUES (:entry_id, :payload)"),
            {"entry_id": entry_id, "payload": json.dumps(payload)},
        )

    deleted_count = await delete_auth_log_entries_of_test_users(session)

    remaining_ids = await session.scalars(
        text("SELECT id FROM auth.audit_log_entries ORDER BY id")
    )
    assert remaining_ids.all() == [2, 3, 4]
    assert deleted_count == 2


async def test_trial_days_come_only_from_the_active_trial_plan(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)
    session = test_database_session
    assert await read_trial_duration_days(session) is None

    await add_and_flush(session, build_plan(PlanType.TRIAL, trial_duration_days=9))

    assert await read_trial_duration_days(session) == 9
    await session.execute(update(Plan).values(is_active=False))
    assert await read_trial_duration_days(session) is None


async def test_accounts_are_counted_only_for_the_one_reserved_address(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)
    session = test_database_session
    # The TestDB has no logins of Supabase Auth. This table is rolled back.
    await session.execute(text("CREATE SCHEMA IF NOT EXISTS auth"))
    await session.execute(text("CREATE TABLE auth.users (email text)"))
    await session.execute(
        text("INSERT INTO auth.users VALUES (:first), (:first), (:second)"),
        {"first": FIRST_RESERVED_ADDRESS, "second": SECOND_RESERVED_ADDRESS},
    )
    await add_and_flush(session, build_user(email=FIRST_RESERVED_ADDRESS))

    first_counts = await count_accounts_of_address(session, FIRST_RESERVED_ADDRESS)
    second_counts = await count_accounts_of_address(session, SECOND_RESERVED_ADDRESS)

    assert first_counts == {"users": 1, "logins": 2}
    assert second_counts == {"users": 0, "logins": 1}
    with pytest.raises(CleanUpRefusedError, match="no address of the tests"):
        await count_accounts_of_address(session, FOREIGN_ADDRESS)


async def test_push_devices_are_counted_only_for_the_one_reserved_address(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)
    session = test_database_session
    first_user = build_user(email=FIRST_RESERVED_ADDRESS)
    await add_and_flush(session, first_user)
    await add_and_flush(session, build_user(email=SECOND_RESERVED_ADDRESS))
    for device_name in ("first", "second"):
        await add_and_flush(
            session,
            build_push_subscription(first_user.id, build_browser_target(device_name)),
        )

    first_count = await count_push_devices_of_address(session, FIRST_RESERVED_ADDRESS)
    second_count = await count_push_devices_of_address(session, SECOND_RESERVED_ADDRESS)

    assert first_count == {"push_devices": 2}
    assert second_count == {"push_devices": 0}
    with pytest.raises(CleanUpRefusedError, match="no address of the tests"):
        await count_push_devices_of_address(session, FOREIGN_ADDRESS)


async def test_fingerprint_shows_a_changed_row(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)
    session = test_database_session
    user_id = await _save_account_with_all_rows(session, FOREIGN_ADDRESS)
    counts_before = await count_all_rows(session)

    await session.execute(
        update(User).where(User.id == user_id).values(email="changed@example.test")
    )

    # The number of rows is the same, so only the fingerprint can show it.
    changed_tables = {
        name
        for name, count in (await count_all_rows(session)).items()
        if count != counts_before[name]
    }
    assert changed_tables == {"public.users"}
