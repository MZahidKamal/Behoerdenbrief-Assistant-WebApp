"""API tests: a second real person with the identity of another account (T-397).

The developer gives a permission for one email (MEMORY D-375). The database is
real, also for the requests at the same moment. Supabase Auth, the
leaked-password check and Redis are fakes. Every person is invented.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta

import allure
import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.command_line import allow_shared_identity_for_email
from app.core.database import create_session_factory
from app.features.users import repository, service
from app.features.users.exceptions import PossibleExistingAccountError
from app.features.users.models import SharedIdentityPermission, User
from app.features.users.repository import UserIdentity
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from app.integrations.leaked_passwords.fake import FakeLeakedPasswordChecker
from tests.support.authenticated_requests import NOW
from tests.support.database_cleanup import empty_application_tables
from tests.support.manual_clock import ManualClock
from tests.support.problem_details import read_problem_code
from tests.support.sessions_at_once import run_second_while_first_is_open

pytestmark = [allure.feature("users"), allure.story("MEMORY D-375")]

REGISTRATIONS_PATH = "/api/v1/registrations"
PASSWORD = SecretStr("an-invented-long-passphrase-2026")
FIRST_EMAIL = "first.person@example.com"
SECOND_EMAIL = "second.person@example.com"
THIRD_EMAIL = "third.person@example.com"
IDENTITY = UserIdentity(
    first_name="Rahim", last_name="Uddin", date_of_birth=date(1990, 5, 14)
)


@pytest.fixture(autouse=True)
async def _leave_no_shared_hash(
    test_database_engine: AsyncEngine,
) -> AsyncIterator[None]:
    # Two accounts with one hash would stop a later downgrade test.
    yield
    async with test_database_engine.begin() as connection:
        await empty_application_tables(connection)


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


async def _allow(engine: AsyncEngine, email: str, now: datetime = NOW) -> int:
    async with create_session_factory(engine)() as session:
        return await allow_shared_identity_for_email(session, email, now)


async def _list_users(engine: AsyncEngine) -> list[User]:
    async with create_session_factory(engine)() as session:
        return list(await session.scalars(select(User).order_by(User.email)))


async def _read_used_at(engine: AsyncEngine, email: str) -> datetime | None:
    async with create_session_factory(engine)() as session:
        result = await session.execute(
            select(SharedIdentityPermission.used_at).where(
                SharedIdentityPermission.email == email
            )
        )
        return result.scalar_one()


async def test_a_permitted_person_gets_an_own_account(
    registration_client: httpx.AsyncClient, test_database_engine: AsyncEngine
) -> None:
    assert (await _post(registration_client, FIRST_EMAIL)).status_code == 201
    first_user_before = (await _list_users(test_database_engine))[0]
    refused = await _post(registration_client, SECOND_EMAIL)
    assert await _allow(test_database_engine, "Second.Person@Example.com") == 0

    allowed = await _post(registration_client, SECOND_EMAIL)

    assert (refused.status_code, read_problem_code(refused)) == (
        409,
        "possible_existing_account",
    )
    assert allowed.status_code == 201
    assert allowed.json() == {"next_step": "enter_verification_code"}
    first_user, second_user = await _list_users(test_database_engine)
    assert second_user.identity_hash == first_user.identity_hash
    assert second_user.identity_distinguisher is not None
    # A new person: no old account, so the normal trial.
    assert second_user.previous_user_id is None
    assert await _read_used_at(test_database_engine, SECOND_EMAIL) == NOW
    # The first person notices nothing.
    assert first_user.identity_distinguisher is None
    assert first_user.updated_at == first_user_before.updated_at


async def test_a_third_person_stays_blocked_with_the_same_answer(
    registration_client: httpx.AsyncClient, test_database_engine: AsyncEngine
) -> None:
    await _post(registration_client, FIRST_EMAIL)
    answer_before = await _post(registration_client, THIRD_EMAIL)
    await _allow(test_database_engine, SECOND_EMAIL)
    await _post(registration_client, SECOND_EMAIL)

    answer_after = await _post(registration_client, THIRD_EMAIL)

    assert answer_after.status_code == 409
    # Only the id of the request differs.
    parts_before, parts_after = answer_before.json(), answer_after.json()
    assert {
        name for name in parts_after if parts_after[name] != parts_before[name]
    } <= {"request_id"}
    assert len(await _list_users(test_database_engine)) == 2


async def test_a_permission_that_is_over_does_not_help(
    registration_client: httpx.AsyncClient, test_database_engine: AsyncEngine
) -> None:
    await _post(registration_client, FIRST_EMAIL)
    await _allow(test_database_engine, SECOND_EMAIL, NOW - timedelta(days=14))

    response = await _post(registration_client, SECOND_EMAIL)

    assert response.status_code == 409


async def test_a_registration_without_a_match_leaves_the_permission_open(
    registration_client: httpx.AsyncClient, test_database_engine: AsyncEngine
) -> None:
    await _post(registration_client, FIRST_EMAIL)
    await _allow(test_database_engine, SECOND_EMAIL)

    response = await _post(registration_client, SECOND_EMAIL, first_name="Karim")

    assert response.status_code == 201
    assert await _read_used_at(test_database_engine, SECOND_EMAIL) is None


async def test_a_failed_registration_leaves_the_permission_open(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    await _post(registration_client, FIRST_EMAIL)
    await _allow(test_database_engine, SECOND_EMAIL)
    fake_authentication_adapter.is_unavailable = True

    failed = await _post(registration_client, SECOND_EMAIL)
    used_at_after_failure = await _read_used_at(test_database_engine, SECOND_EMAIL)
    fake_authentication_adapter.is_unavailable = False
    repeated = await _post(registration_client, SECOND_EMAIL)

    assert failed.status_code == 503
    assert used_at_after_failure is None
    assert repeated.status_code == 201


async def test_two_requests_at_once_give_one_account(
    registration_client: httpx.AsyncClient, test_database_engine: AsyncEngine
) -> None:
    await _post(registration_client, FIRST_EMAIL)
    await _allow(test_database_engine, SECOND_EMAIL)

    responses = await asyncio.gather(
        _post(registration_client, SECOND_EMAIL),
        _post(registration_client, SECOND_EMAIL),
    )

    assert sorted(response.status_code for response in responses) == [201, 409]
    assert len(await _list_users(test_database_engine)) == 2


async def test_no_log_line_shows_the_permitted_person(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await _post(registration_client, FIRST_EMAIL)

    with caplog.at_level(logging.DEBUG, logger="app"):
        await _post(registration_client, SECOND_EMAIL)
        await _allow(test_database_engine, SECOND_EMAIL)
        await _post(registration_client, SECOND_EMAIL)

    app_records = [record for record in caplog.records if record.name[:3] == "app"]
    assert app_records
    logged_text = " ".join(
        str(value) for record in app_records for value in vars(record).values()
    ).lower()
    for secret_text in ("person@example", "rahim", "uddin", "1990"):
        assert secret_text not in logged_text


async def _register(session: AsyncSession, application: FastAPI) -> None:
    # Each call has its own login service, so both reach the database. The real
    # service would refuse the second email, but the rule must not need that.
    await service.register_user(
        session,
        SECOND_EMAIL,
        PASSWORD,
        IDENTITY,
        users_repository=repository,
        authentication_adapter=FakeAuthenticationAdapter(),
        leaked_password_checker=FakeLeakedPasswordChecker(),
        identity_hash_key=application.state.identity_hash_key,
        encryption_keys=application.state.encryption_keys,
        clock=ManualClock(NOW),
    )


async def _register_and_commit(engine: AsyncEngine, application: FastAPI) -> bool:
    async with create_session_factory(engine)() as session:
        try:
            await _register(session, application)
        except PossibleExistingAccountError:
            return False
        await session.commit()
        return True


@pytest.mark.parametrize("first_commits", [True, False])
async def test_the_second_registration_waits_for_the_permission(
    registration_client: httpx.AsyncClient,
    registration_application: FastAPI,
    test_database_engine: AsyncEngine,
    *,
    first_commits: bool,
) -> None:
    await _post(registration_client, FIRST_EMAIL)
    await _allow(test_database_engine, SECOND_EMAIL)

    async with create_session_factory(test_database_engine)() as first_session:
        await _register(first_session, registration_application)
        was_second_saved, has_waited = await run_second_while_first_is_open(
            test_database_engine,
            first_session,
            _register_and_commit(test_database_engine, registration_application),
            first_commits=first_commits,
        )

    # Exactly one of the two gets the permission.
    assert has_waited is True
    assert was_second_saved is not first_commits
    assert len(await _list_users(test_database_engine)) == 2
    assert await _read_used_at(test_database_engine, SECOND_EMAIL) == NOW


@pytest.mark.parametrize("registration_commits", [True, False])
async def test_the_command_waits_for_a_registration(
    registration_client: httpx.AsyncClient,
    registration_application: FastAPI,
    test_database_engine: AsyncEngine,
    *,
    registration_commits: bool,
) -> None:
    await _post(registration_client, FIRST_EMAIL)
    await _allow(test_database_engine, SECOND_EMAIL)

    async with create_session_factory(test_database_engine)() as first_session:
        await _register(first_session, registration_application)
        exit_code, has_waited = await run_second_while_first_is_open(
            test_database_engine,
            first_session,
            _allow(test_database_engine, SECOND_EMAIL),
            first_commits=registration_commits,
        )

    # A saved account means: refused, and the used permission stays used.
    assert has_waited is True
    assert exit_code == (1 if registration_commits else 0)
    used_at = await _read_used_at(test_database_engine, SECOND_EMAIL)
    assert used_at == (NOW if registration_commits else None)


async def test_a_registration_waits_for_the_command(
    registration_client: httpx.AsyncClient,
    registration_application: FastAPI,
    test_database_engine: AsyncEngine,
) -> None:
    await _post(registration_client, FIRST_EMAIL)
    await _allow(test_database_engine, SECOND_EMAIL)

    async with create_session_factory(test_database_engine)() as command_session:
        await repository.save_shared_identity_permission(
            command_session, SECOND_EMAIL, NOW + timedelta(days=14)
        )
        was_saved, has_waited = await run_second_while_first_is_open(
            test_database_engine,
            command_session,
            _register_and_commit(test_database_engine, registration_application),
            first_commits=True,
        )

    # The renewed permission is used up, so none is left for later.
    assert (was_saved, has_waited) == (True, True)
    assert await _read_used_at(test_database_engine, SECOND_EMAIL) == NOW
