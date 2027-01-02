"""API tests: `DELETE /api/v1/me` (API_DESIGN §4.3, PRD H-05)."""

import asyncio
import logging
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.core.identity_data_retention import IdentityDataRetention
from app.features.billing.constants import InvoiceStatus, SubscriptionStatus
from app.features.letters.models import Letter
from app.features.transactions.models import Transaction
from app.features.users.constants import AccountStatus, DataExportStatus, UserRole
from app.features.users.models import DataExport, User
from app.features.users.repository import UserAddress, UserIdentity
from app.integrations.authentication.base import SessionRevocationScope
from app.integrations.authentication.fake import (
    FakeAuthenticationAdapter,
    FakeAuthenticationUser,
)
from tests.factories.billing import build_invoice
from tests.factories.data_exports import build_data_export
from tests.support.authenticated_requests import (
    NOW,
    assert_problem,
    build_bearer_header,
    save_user_and_sign_admin_token,
    sign_token_with_authentications,
)
from tests.support.database_rows import save_and_commit_rows, save_subscription_of_user
from tests.support.encrypted_account_rows import build_user_with_encrypted_values
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.letter_requests import save_letter
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.pending_files import read_pending_files
from tests.support.problem_details import read_field_errors, read_problem_code
from tests.support.recorded_task_sender import RecordedTaskSender

pytestmark = [allure.feature("users")]

DELETION_STORY = "PRD H-05"
IDENTITY_PERIOD_STORY = "SECURITY §16.4"
RECENT_LOGIN_STORY = "API_DESIGN §2.4"
OUTAGE_STORY = "ARCHITECTURE §7.10"

ME_PATH = "/api/v1/me"
CONFIRMATION = {"confirmation": "delete_my_account"}
DELETE_FILES_TASK_NAME = "app.features.file_deletion.tasks.delete_pending_files"
END_PAYMENTS_TASK_NAME = "app.features.billing.tasks.end_payments_of_deleted_accounts"

# 90 days after the Berlin day of `NOW`, 2026-12-05.
LAST_DAY_WITHOUT_INVOICE = date(2027, 3, 5)

IDENTITY = UserIdentity(
    first_name="Rahima", last_name="Begum", date_of_birth=date(1988, 3, 4)
)
ADDRESS = UserAddress(address_line="Musterweg 3", postal_code="10115", city="Berlin")


async def _save_account(
    engine: AsyncEngine, account_status: AccountStatus = AccountStatus.ACTIVE
) -> UUID:
    user = build_user_with_encrypted_values(IDENTITY, ADDRESS)
    user.account_status = account_status
    user_id = user.id
    await save_and_commit_rows(engine, user)
    return user_id


def _sign_header(
    user_id: UUID,
    signing_key: ec.EllipticCurvePrivateKey,
    method: str = "password",
    age: timedelta = timedelta(minutes=1),
) -> dict[str, str]:
    return build_bearer_header(
        sign_token_with_authentications(user_id, signing_key, [(method, NOW - age)])
    )


def _add_login(adapter: FakeAuthenticationAdapter, user_id: UUID) -> None:
    adapter.users[user_id] = FakeAuthenticationUser(
        email=f"{user_id}@example.test",
        password=SecretStr("an invented password"),
        is_email_confirmed=True,
        is_enabled=True,
    )


async def _send_deletion(
    client: httpx.AsyncClient, header: dict[str, str], body: object = CONFIRMATION
) -> httpx.Response:
    # httpx has no body for `delete`, so it is a general request.
    return await client.request("DELETE", ME_PATH, json=body, headers=header)


async def _read_user(engine: AsyncEngine, user_id: UUID) -> User:
    async with create_session_factory(engine)() as session:
        return await session.get_one(User, user_id)


async def _list_letter_owners(engine: AsyncEngine) -> set[UUID]:
    async with create_session_factory(engine)() as session:
        return set(await session.scalars(select(Letter.user_id)))


@pytest.mark.parametrize("account_status", [AccountStatus.VERIFIED, "active"])
@pytest.mark.parametrize("is_read_only", [False, True], ids=["paying", "read_only"])
async def test_delete_account_removes_letters_and_address(
    account_status: AccountStatus,
    is_read_only: bool,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(DELETION_STORY)

    # Arrange: two letters, and another user with a letter.
    user_id = await _save_account(test_database_engine, account_status)
    other_user_id = await _save_account(test_database_engine)
    await save_subscription_of_user(
        test_database_engine,
        user_id,
        SubscriptionStatus.TRIALING,
        current_period_start=NOW - timedelta(days=20),
        current_period_end=NOW + timedelta(days=-1 if is_read_only else 5),
    )
    for owner_id in (user_id, user_id, other_user_id):
        await save_letter(test_database_engine, owner_id)
    _add_login(fake_authentication_adapter, user_id)
    header = _sign_header(user_id, signing_key)
    old_user = await _read_user(test_database_engine, user_id)
    old_other_user = await _read_user(test_database_engine, other_user_id)

    # Act
    response = await _send_deletion(access_level_client, header)

    # Assert: the account is only marked, and its address is gone.
    assert response.status_code == 204
    assert response.content == b""
    user = await _read_user(test_database_engine, user_id)
    assert user.account_status == "deleted"
    assert user.deleted_at == NOW
    assert user.login_disabled_at == NOW
    assert user.address_line_encrypted is None
    assert user.postal_code_encrypted is None
    assert user.city_encrypted is None
    # A trial has no invoice, so only the 90 days count.
    assert user.identity_data_retained_until == LAST_DAY_WITHOUT_INVOICE
    kept_columns = (
        "email",
        "customer_number",
        "first_name_encrypted",
        "last_name_encrypted",
        "date_of_birth_encrypted",
        "identity_hash",
        "profile_completed_at",
    )
    for column_name in kept_columns:
        assert getattr(user, column_name) == getattr(old_user, column_name)

    # The letters are gone, their records stay, and the other user is as before.
    assert await _list_letter_owners(test_database_engine) == {other_user_id}
    async with create_session_factory(test_database_engine)() as session:
        transactions = (
            await session.scalars(
                select(Transaction).where(Transaction.user_id == user_id)
            )
        ).all()
    assert [transaction.letter_id for transaction in transactions] == [None, None]
    assert len(await read_pending_files(test_database_engine)) == 2
    other_user = await _read_user(test_database_engine, other_user_id)
    assert other_user.account_status == old_other_user.account_status
    assert other_user.address_line_encrypted == old_other_user.address_line_encrypted

    # Nobody can log in with this account any more.
    raw_token = header["Authorization"].removeprefix("Bearer ")
    assert fake_authentication_adapter.revoked_sessions == [
        (raw_token, SessionRevocationScope.ALL_SESSIONS)
    ]
    assert not fake_authentication_adapter.users[user_id].is_enabled
    assert task_sender.sent_tasks == [
        (DELETE_FILES_TASK_NAME, None),
        (END_PAYMENTS_TASK_NAME, None),
    ]


async def _read_user_columns(engine: AsyncEngine, user_id: UUID) -> dict[str, object]:
    async with create_session_factory(engine)() as session:
        result = await session.execute(
            select(*User.__table__.columns).where(User.id == user_id)
        )
        return dict(result.mappings().one())


def _issue_at(year: int, month: int, day: int = 1, hour: int = 12) -> datetime:
    return datetime(year, month, day, hour, tzinfo=UTC)


@pytest.mark.parametrize(
    ("invoices", "expected_last_day"),
    [
        pytest.param(
            [
                (InvoiceStatus.PAID, _issue_at(2025, 3)),
                # Already 2026 in Berlin, so this one is the newest year.
                (InvoiceStatus.OPEN, _issue_at(2025, 12, 31, 23)),
                (InvoiceStatus.PAID, _issue_at(2024, 6)),
            ],
            date(2034, 12, 31),
            id="several_invoices",
        ),
        pytest.param(
            [(InvoiceStatus.DRAFT, None)], LAST_DAY_WITHOUT_INVOICE, id="only_a_draft"
        ),
        # The database allows a date on a draft, but nobody got this invoice.
        pytest.param(
            [
                (InvoiceStatus.PAID, _issue_at(2023, 5)),
                (InvoiceStatus.DRAFT, _issue_at(2026, 11)),
            ],
            date(2031, 12, 31),
            id="draft_with_a_date_after_an_invoice",
        ),
        pytest.param(
            [
                (InvoiceStatus.PAID, _issue_at(2022, 5)),
                (InvoiceStatus.VOID, _issue_at(2025, 5)),
            ],
            date(2033, 12, 31),
            id="void_invoice_counts",
        ),
        pytest.param(
            [(InvoiceStatus.UNCOLLECTIBLE, _issue_at(2024, 5))],
            date(2032, 12, 31),
            id="uncollectible_invoice_counts",
        ),
        pytest.param(
            [(InvoiceStatus.PAID, _issue_at(2018, 5))],
            LAST_DAY_WITHOUT_INVOICE,
            id="old_invoice_keeps_the_90_days",
        ),
    ],
)
async def test_delete_account_saves_how_long_the_identity_stays(
    invoices: list[tuple[InvoiceStatus, datetime | None]],
    expected_last_day: date,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(IDENTITY_PERIOD_STORY)

    # Arrange: another user has the newest invoice of all.
    user_id = await _save_account(test_database_engine)
    other_user_id = await _save_account(test_database_engine)
    for owner_id, owner_invoices in (
        (user_id, invoices),
        (other_user_id, [(InvoiceStatus.PAID, _issue_at(2026, 12))]),
    ):
        subscription_id = await save_subscription_of_user(
            test_database_engine, owner_id, SubscriptionStatus.ACTIVE
        )
        await save_and_commit_rows(
            test_database_engine,
            *(
                build_invoice(owner_id, subscription_id, status, issued_at=issued_at)
                for status, issued_at in owner_invoices
            ),
        )
    old_other_user = await _read_user_columns(test_database_engine, other_user_id)

    # Act
    response = await _send_deletion(
        access_level_client, _sign_header(user_id, signing_key)
    )

    # Assert
    assert response.status_code == 204
    user = await _read_user_columns(test_database_engine, user_id)
    assert user["identity_data_retained_until"] == expected_last_day
    other_user = await _read_user_columns(test_database_engine, other_user_id)
    assert other_user == old_other_user


async def test_delete_account_uses_the_periods_of_the_app(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(IDENTITY_PERIOD_STORY)

    # Arrange
    user_id = await _save_account(test_database_engine)
    access_level_application.state.identity_data_retention = IdentityDataRetention(
        years_after_invoice=9, days_after_deletion=30
    )

    # Act
    response = await _send_deletion(
        access_level_client, _sign_header(user_id, signing_key)
    )

    # Assert
    assert response.status_code == 204
    user = await _read_user(test_database_engine, user_id)
    assert user.identity_data_retained_until == date(2027, 1, 4)


async def test_delete_account_ends_the_data_exports(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(DELETION_STORY)

    # Arrange
    user_id = await _save_account(test_database_engine)
    other_user_id = await _save_account(test_database_engine)
    await save_and_commit_rows(
        test_database_engine,
        build_data_export(user_id, DataExportStatus.PROCESSING),
        build_data_export(user_id, DataExportStatus.READY),
        build_data_export(other_user_id, DataExportStatus.READY),
    )

    # Act
    response = await _send_deletion(
        access_level_client, _sign_header(user_id, signing_key)
    )

    # Assert
    assert response.status_code == 204
    async with create_session_factory(test_database_engine)() as session:
        rows = await session.execute(
            select(DataExport.user_id, DataExport.export_status)
        )
        statuses = sorted((row.user_id == user_id, row.export_status) for row in rows)
    assert statuses == [(False, "ready"), (True, "expired"), (True, "expired")]


async def test_deleted_account_gets_403_for_every_later_request(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    # Arrange
    user_id = await _save_account(test_database_engine)
    header = _sign_header(user_id, signing_key)
    first_response = await _send_deletion(access_level_client, header)
    assert first_response.status_code == 204
    deleted_user = await _read_user(test_database_engine, user_id)

    # Act
    responses = [
        await access_level_client.get(ME_PATH, headers=header),
        await _send_deletion(access_level_client, header),
    ]

    # Assert
    for response in responses:
        assert_problem(response, 403, "account_deleted", "Account deleted")
    user = await _read_user(test_database_engine, user_id)
    assert user.updated_at == deleted_user.updated_at


async def test_delete_account_refuses_an_admin(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story("PRD AD-12")

    # Arrange: an admin with 2FA and a new login, so only the role can stop it.
    user_id, access_token = await save_user_and_sign_admin_token(
        test_database_engine,
        signing_key,
        UserRole.ADMIN,
        "aal2",
        NOW - timedelta(minutes=2),
    )

    # Act
    response = await _send_deletion(
        access_level_client, build_bearer_header(access_token)
    )

    # Assert
    assert_problem(response, 403, "forbidden", "Forbidden")
    user = await _read_user(test_database_engine, user_id)
    assert user.account_status == "active"
    assert fake_authentication_adapter.revoked_sessions == []


@pytest.mark.parametrize(
    ("method", "age"),
    [
        ("password", timedelta(minutes=5)),
        # The reset link proves only the access to the mailbox.
        ("otp", timedelta(minutes=1)),
    ],
    ids=["password_too_old", "reset_link"],
)
async def test_delete_account_needs_a_new_password_login(
    method: str,
    age: timedelta,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange
    user_id = await _save_account(test_database_engine)
    await save_letter(test_database_engine, user_id)

    # Act
    response = await _send_deletion(
        access_level_client, _sign_header(user_id, signing_key, method, age)
    )

    # Assert
    assert response.status_code == 403
    assert read_problem_code(response) == "recent_login_required"
    user = await _read_user(test_database_engine, user_id)
    assert user.account_status == "active"
    assert await _list_letter_owners(test_database_engine) == {user_id}


@pytest.mark.parametrize(
    ("body", "expected_field_errors"),
    [
        ({}, [("/confirmation", "required")]),
        ({"confirmation": "DELETE_MY_ACCOUNT"}, [("/confirmation", "invalid_format")]),
        ({"confirmation": True}, [("/confirmation", "invalid_format")]),
        (CONFIRMATION | {"user_id": "1"}, [("/user_id", "invalid_format")]),
    ],
    ids=["missing", "other_text", "wrong_type", "unknown_field"],
)
async def test_delete_account_returns_422_without_the_confirmation(
    body: dict[str, object],
    expected_field_errors: list[tuple[str, str]],
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §4.3")

    user_id = await _save_account(test_database_engine)

    response = await _send_deletion(
        access_level_client, _sign_header(user_id, signing_key), body
    )

    assert response.status_code == 422
    assert read_field_errors(response) == expected_field_errors
    user = await _read_user(test_database_engine, user_id)
    assert user.account_status == "active"


async def test_delete_account_returns_401_without_a_login(
    access_level_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    response = await _send_deletion(access_level_client, {})

    assert response.status_code == 401


async def test_delete_account_changes_nothing_when_redis_is_down(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange: the limit of logins and passwords never opens without Redis.
    user_id = await _save_account(test_database_engine)
    rate_limit_counter_store.is_unavailable = True

    # Act
    response = await _send_deletion(
        access_level_client, _sign_header(user_id, signing_key)
    )

    # Assert
    assert response.status_code == 503
    user = await _read_user(test_database_engine, user_id)
    assert user.account_status == "active"


async def test_delete_account_works_when_every_outside_service_is_down(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(OUTAGE_STORY)

    # Arrange
    user_id = await _save_account(test_database_engine)
    await save_letter(test_database_engine, user_id)
    header = _sign_header(user_id, signing_key)
    fake_authentication_adapter.is_unavailable = True
    storage_adapter.is_delete_failing = True
    task_sender.is_unavailable = True

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        response = await _send_deletion(access_level_client, header)

    # Assert: the deletion is done, and the rows say what is still open.
    assert response.status_code == 204
    user = await _read_user(test_database_engine, user_id)
    assert user.account_status == "deleted"
    assert user.login_disabled_at is None
    pending_files = await read_pending_files(test_database_engine)
    assert len(pending_files) == 1

    # No line has the id of the user, the token or a path (SECURITY §15).
    logged_values = "".join(str(vars(record)) for record in caplog.records)
    assert "could not be disabled yet" in logged_values
    assert "could not be ended" in logged_values
    assert str(user_id) not in logged_values
    assert header["Authorization"].removeprefix("Bearer ") not in logged_values
    assert not any(path in logged_values for _, path in pending_files)


async def test_delete_account_counts_a_missing_login_as_done(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OUTAGE_STORY)

    # The fake Supabase Auth has no user at all.
    user_id = await _save_account(test_database_engine)

    response = await _send_deletion(
        access_level_client, _sign_header(user_id, signing_key)
    )

    assert response.status_code == 204
    user = await _read_user(test_database_engine, user_id)
    assert user.login_disabled_at == NOW


async def test_delete_account_twice_at_once_deletes_it_only_once(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story("MEMORY D-228")

    # Arrange
    user_id = await _save_account(test_database_engine)
    await save_letter(test_database_engine, user_id)
    header = _sign_header(user_id, signing_key)

    # Act
    responses = await asyncio.gather(
        *(_send_deletion(access_level_client, header) for _ in range(2))
    )

    # Assert
    answers = sorted(
        (response.status_code, response.json().get("code") if response.content else "")
        for response in responses
    )
    assert answers == [(204, ""), (403, "account_deleted")]
    assert len(fake_authentication_adapter.revoked_sessions) == 1
    assert len(await read_pending_files(test_database_engine)) == 1
    user = await _read_user(test_database_engine, user_id)
    assert user.identity_data_retained_until == LAST_DAY_WITHOUT_INVOICE


async def test_delete_account_answers_401_when_the_row_is_gone(
    access_level_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    response = await _send_deletion(
        access_level_client, _sign_header(uuid4(), signing_key)
    )

    assert response.status_code == 401
