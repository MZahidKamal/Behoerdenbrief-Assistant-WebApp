"""API tests: two requests at the same moment want the same account (D-378).

Both have passed the duplicate check, so only the database can stop the second
one. The first request stays open in its own session until the second one waits.
The database is real. Supabase Auth, the leaked-password check and Redis are
fakes. Every person is invented.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from datetime import date, timedelta
from uuid import NAMESPACE_DNS, UUID, uuid4, uuid5

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.command_line import allow_shared_identity_for_email
from app.core.database import create_session_factory, get_broken_constraint_name
from app.features.users import repository, service
from app.features.users.constants import AccountStatus
from app.features.users.models import SharedIdentityPermission, User
from app.features.users.repository import UserIdentity
from app.features.users.service import OwnIdentityChange
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from app.integrations.leaked_passwords.fake import FakeLeakedPasswordChecker
from tests.support.authenticated_requests import NOW
from tests.support.database_cleanup import empty_application_tables
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.manual_clock import ManualClock
from tests.support.own_account_requests import (
    request_own_account_change,
    save_encrypted_user,
)
from tests.support.problem_details import read_problem_code
from tests.support.service_log_records import get_service_log_records
from tests.support.sessions_at_once import run_second_while_first_is_open

pytestmark = [allure.feature("users"), allure.story("MEMORY D-378")]

REGISTRATIONS_PATH = "/api/v1/registrations"
PASSWORD = SecretStr("an-invented-long-passphrase-2026")
FIRST_EMAIL = "first.person@example.com"
SECOND_EMAIL = "second.person@example.com"
THIRD_EMAIL = "third.person@example.com"
CONFLICT = (409, "possible_existing_account")

# The email of the second request, its first name, and whether both logins have
# the same user id. Each id is the rule that this request breaks.
LOST_REGISTRATIONS = [
    pytest.param(FIRST_EMAIL, "Rahim", True, id="pk_users"),
    pytest.param(FIRST_EMAIL, "Karim", False, id="uq_users_email"),
    pytest.param(SECOND_EMAIL, "Rahim", False, id="uq_users_identity_hash"),
]


class SameIdAuthenticationAdapter(FakeAuthenticationAdapter):
    """Gives the same id for the same email, like Supabase Auth (MEMORY K-55)."""

    async def create_unconfirmed_user(self, email: str, password: SecretStr) -> UUID:
        """Return an id that depends only on the email.

        Args:
            email: The login email.
            password: Not used.

        Returns:
            The id.
        """
        return uuid5(NAMESPACE_DNS, email)


@pytest.fixture(autouse=True)
async def _leave_no_shared_hash(
    test_database_engine: AsyncEngine,
) -> AsyncIterator[None]:
    # Two accounts with one hash would stop a later downgrade test.
    yield
    async with test_database_engine.begin() as connection:
        await empty_application_tables(connection)


@pytest.fixture
def application(access_level_application: FastAPI) -> FastAPI:
    """Give the app of the test, with the keys of the encrypted test rows.

    Args:
        access_level_application: The real app with the TestDB and the fakes.

    Returns:
        The same app.
    """
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    return access_level_application


async def _post(
    client: httpx.AsyncClient, email: str, first_name: str = "Rahim"
) -> httpx.Response:
    return await client.post(
        REGISTRATIONS_PATH,
        json={
            "email": email,
            "password": PASSWORD.get_secret_value(),
            "first_name": first_name,
            "last_name": "Uddin",
            "date_of_birth": "1990-05-14",
            "disclaimer_accepted": True,
            "privacy_terms_accepted": True,
        },
    )


async def _register(
    session: AsyncSession,
    application: FastAPI,
    email: str,
    first_name: str = "Rahim",
    *,
    has_same_id: bool = False,
) -> None:
    await service.register_user(
        session,
        email,
        PASSWORD,
        UserIdentity(
            first_name=first_name, last_name="Uddin", date_of_birth=date(1990, 5, 14)
        ),
        users_repository=repository,
        authentication_adapter=(
            SameIdAuthenticationAdapter()
            if has_same_id
            else FakeAuthenticationAdapter()
        ),
        leaked_password_checker=FakeLeakedPasswordChecker(),
        identity_hash_key=application.state.identity_hash_key,
        encryption_keys=application.state.encryption_keys,
        clock=ManualClock(NOW),
    )


async def _list_users(engine: AsyncEngine) -> list[User]:
    async with create_session_factory(engine)() as session:
        return list(await session.scalars(select(User).order_by(User.email)))


@pytest.mark.parametrize(("email", "first_name", "has_same_id"), LOST_REGISTRATIONS)
async def test_the_later_of_two_registrations_gets_the_normal_refusal(
    application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    caplog: pytest.LogCaptureFixture,
    email: str,
    first_name: str,
    *,
    has_same_id: bool,
) -> None:
    if has_same_id:
        application.state.authentication_adapter = SameIdAuthenticationAdapter()

    with caplog.at_level(logging.DEBUG, logger="app"):
        async with create_session_factory(test_database_engine)() as first_session:
            await _register(
                first_session, application, FIRST_EMAIL, has_same_id=has_same_id
            )
            response, has_waited = await run_second_while_first_is_open(
                test_database_engine,
                first_session,
                _post(server_error_client, email, first_name),
                first_commits=True,
            )
    log_records = get_service_log_records(caplog)
    normal_refusal = await _post(server_error_client, email, first_name)

    assert has_waited is True
    assert (response.status_code, read_problem_code(response)) == CONFLICT
    # Nobody can see that the request lost a race.
    assert response.json() == normal_refusal.json()
    assert [user.email for user in await _list_users(test_database_engine)] == [
        FIRST_EMAIL
    ]
    assert [vars(record).get("refusal_reason") for record in log_records] == [
        "another_request_was_faster"
    ]
    logged_text = " ".join(
        str(value) for record in log_records for value in vars(record).values()
    ).lower()
    assert "person@example" not in logged_text


async def test_another_broken_rule_of_the_table_stays_an_error(
    application: FastAPI, test_database_engine: AsyncEngine
) -> None:
    new_user = repository.NewUser(
        id=uuid4(),
        # The text of the database error never decides, only its name field.
        email="uq_users_email@example.com",
        identity=UserIdentity(
            first_name="Rahim", last_name="Uddin", date_of_birth=date(1990, 5, 14)
        ),
        identity_hash="uq_users_identity_hash",
        # No account has this id.
        previous_user_id=uuid4(),
        account_status=AccountStatus.REGISTERED,
        disclaimer_accepted_at=NOW,
        privacy_terms_accepted_at=NOW,
    )

    async with create_session_factory(test_database_engine)() as session:
        with pytest.raises(IntegrityError) as caught:
            await repository.create_user(
                session, new_user, application.state.encryption_keys
            )

    assert get_broken_constraint_name(caught.value) == "fk_users_previous_user_id_users"


async def test_the_later_registration_wins_when_the_first_one_fails(
    application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
) -> None:
    application.state.authentication_adapter = SameIdAuthenticationAdapter()

    async with create_session_factory(test_database_engine)() as first_session:
        await _register(first_session, application, FIRST_EMAIL, has_same_id=True)
        response, has_waited = await run_second_while_first_is_open(
            test_database_engine,
            first_session,
            _post(server_error_client, FIRST_EMAIL),
            first_commits=False,
        )

    assert (response.status_code, has_waited) == (201, True)


async def test_two_registrations_at_once_give_one_account(
    application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
) -> None:
    application.state.authentication_adapter = SameIdAuthenticationAdapter()

    responses = await asyncio.gather(
        *(_post(server_error_client, FIRST_EMAIL) for _ in range(4))
    )

    assert sorted(response.status_code for response in responses) == [
        201,
        409,
        409,
        409,
    ]
    assert len(await _list_users(test_database_engine)) == 1


async def test_a_lost_registration_leaves_the_permission_open(
    application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
) -> None:
    await _post(server_error_client, FIRST_EMAIL)
    async with create_session_factory(test_database_engine)() as session:
        await allow_shared_identity_for_email(session, SECOND_EMAIL, NOW)

    # The first request has the same email, but its person needs no permission.
    async with create_session_factory(test_database_engine)() as first_session:
        await _register(first_session, application, SECOND_EMAIL, "Karim")
        response, has_waited = await run_second_while_first_is_open(
            test_database_engine,
            first_session,
            _post(server_error_client, SECOND_EMAIL),
            first_commits=True,
        )

    assert has_waited is True
    assert (response.status_code, read_problem_code(response)) == CONFLICT
    async with create_session_factory(test_database_engine)() as session:
        permission = (await session.scalars(select(SharedIdentityPermission))).one()
    assert permission.used_at is None


async def test_the_later_of_two_identity_changes_gets_the_normal_refusal(
    application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
) -> None:
    user_ids = [
        await save_encrypted_user(
            test_database_engine, AccountStatus.ACTIVE, email, with_address=True
        )
        for email in (FIRST_EMAIL, SECOND_EMAIL)
    ]
    new_identity: dict[str, object] = {
        "first_name": "Rahim",
        "last_name": "Uddin",
        "date_of_birth": "1990-05-14",
    }
    users_before = await _list_users(test_database_engine)

    with caplog.at_level(logging.DEBUG, logger="app"):
        async with create_session_factory(test_database_engine)() as first_session:
            await service.change_own_identity(
                first_session,
                user_ids[0],
                OwnIdentityChange(
                    first_name="Rahim",
                    last_name="Uddin",
                    date_of_birth=date(1990, 5, 14),
                ),
                TEST_ENCRYPTION_KEYS,
                users_repository=repository,
                identity_hash_key=application.state.identity_hash_key,
            )
            response, has_waited = await run_second_while_first_is_open(
                test_database_engine,
                first_session,
                request_own_account_change(
                    server_error_client, signing_key, user_ids[1], new_identity
                ),
                first_commits=True,
            )
    log_records = get_service_log_records(caplog)
    normal_refusal = await request_own_account_change(
        server_error_client, signing_key, user_ids[1], new_identity
    )

    assert has_waited is True
    assert (response.status_code, read_problem_code(response)) == CONFLICT
    assert response.json() == normal_refusal.json()
    users_after = await _list_users(test_database_engine)
    assert users_after[1].identity_hash == users_before[1].identity_hash
    assert users_after[1].first_name_encrypted == users_before[1].first_name_encrypted
    assert [vars(record).get("refusal_reason") for record in log_records] == [
        "another_request_was_faster"
    ]


async def test_the_old_account_without_a_distinguisher_gives_up_its_hash(
    application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
) -> None:
    # Two different people shared one identity, and both accounts are purged.
    await _post(server_error_client, FIRST_EMAIL)
    async with create_session_factory(test_database_engine)() as session:
        await allow_shared_identity_for_email(session, SECOND_EMAIL, NOW)
    await _post(server_error_client, SECOND_EMAIL)
    first_user, second_user = await _list_users(test_database_engine)
    async with create_session_factory(test_database_engine)() as session:
        # The one with the distinguisher is the older one, so the age alone
        # would choose the wrong account.
        await session.execute(
            update(User)
            .where(User.id == second_user.id)
            .values(created_at=first_user.created_at - timedelta(days=1))
        )
        await session.execute(
            update(User).values(
                account_status=AccountStatus.PURGED,
                email=None,
                first_name_encrypted=None,
                last_name_encrypted=None,
                date_of_birth_encrypted=None,
            )
        )
        await session.commit()

    response = await _post(server_error_client, THIRD_EMAIL)

    assert response.status_code == 201
    users_by_id = {user.id: user for user in await _list_users(test_database_engine)}
    old_first, old_second = users_by_id[first_user.id], users_by_id[second_user.id]
    new_user = next(user for user in users_by_id.values() if user.email == THIRD_EMAIL)
    assert new_user.previous_user_id == first_user.id
    assert new_user.identity_hash == second_user.identity_hash
    assert new_user.identity_distinguisher is None
    assert (old_first.identity_hash, old_first.identity_distinguisher) == (None, None)
    assert old_second.identity_hash == second_user.identity_hash
    assert old_second.identity_distinguisher == second_user.identity_distinguisher
