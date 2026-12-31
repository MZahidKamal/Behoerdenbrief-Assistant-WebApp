"""Shared fixtures for API tests (T-076, T-077, T-085, T-086).

The real app runs with all its error handlers. Its token verifier uses a fake
key server and a test signing key, so no network is used. Its authentication
adapter is the fake. Its sessions use
the TestDB, so the real query and the real `users` columns are checked
(API_DESIGN §2.2, §3.3).

The fixture `access_level_application` adds routes under `/test-only` to its
own app. Two tests in `test_current_user.py` prove that `create_app` never adds
them.

The fixtures `registration_application` and `registration_client` give the
real app for the public registration routes, with fakes for Supabase Auth,
the leaked-password check and Redis.
"""

from collections.abc import AsyncIterator

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_database_engine, create_session_factory
from app.core.dependencies import (
    ActiveUser,
    AdminUser,
    AuthenticatedUser,
    CurrentUser,
    PlanUser,
)
from app.core.rate_limit import RateLimiter
from app.core.security import (
    SupabaseAccessTokenVerifier,
    SupabaseJsonWebKeySetCache,
)
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from app.integrations.leaked_passwords.fake import FakeLeakedPasswordChecker
from app.main import create_app
from tests.support.access_tokens import (
    TEST_KEY_ID,
    FakeJsonWebKeySetServer,
    build_key_set,
    build_public_key_entry,
    create_test_signing_key,
)
from tests.support.admin_lists import AdminListTest, save_listed_admin
from tests.support.authenticated_requests import (
    ACTIVE_USER_ROUTE_PATH,
    ADMIN_USER_ROUTE_PATH,
    CURRENT_USER_ROUTE_PATH,
    NOW,
    PLAN_USER_ROUTE_PATH,
    TEST_ISSUER,
    TEST_JSON_WEB_KEY_SET_URL,
)
from tests.support.case_requests import CaseTestUser, save_case_test_user
from tests.support.database_cleanup import empty_application_tables
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.manual_clock import ManualClock
from tests.support.mfa_factors import empty_mfa_factors
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.recorded_task_sender import RecordedTaskSender


def _describe_authenticated_user(
    authenticated_user: AuthenticatedUser,
) -> dict[str, str]:
    # What every test-only route sends back: what its dependency gave it.
    return {
        "user_id": str(authenticated_user.user.id),
        "account_status": authenticated_user.user.account_status,
        "session_id": str(authenticated_user.access_token.session_id),
    }


@pytest.fixture
def signing_key() -> ec.EllipticCurvePrivateKey:
    """Give a new test signing key, made only for this test.

    Returns:
        An EC P-256 private key.
    """
    return create_test_signing_key()


@pytest.fixture
def key_server(signing_key: ec.EllipticCurvePrivateKey) -> FakeJsonWebKeySetServer:
    """Give a fake key server that knows the public key of `signing_key`.

    Args:
        signing_key: The test signing key.

    Returns:
        The fake server.
    """
    return FakeJsonWebKeySetServer(
        build_key_set(build_public_key_entry(signing_key, TEST_KEY_ID))
    )


@pytest.fixture
async def test_database_engine(
    migrated_test_database_url: SecretStr,
) -> AsyncIterator[AsyncEngine]:
    """Give an engine for the migrated TestDB, with all tables empty.

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.

    Yields:
        The engine. It is closed after the test.
    """
    engine = create_database_engine(migrated_test_database_url)
    try:
        async with engine.begin() as connection:
            await empty_application_tables(connection)
            await empty_mfa_factors(connection)
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
def rate_limit_counter_store() -> InMemoryRateLimitCounterStore:
    """Give an empty counter store in memory for the rate limiter of the app.

    Returns:
        The store. A test can read its counters and set `is_unavailable`.
    """
    return InMemoryRateLimitCounterStore()


@pytest.fixture
def fake_authentication_adapter() -> FakeAuthenticationAdapter:
    """Give an empty fake authentication adapter for the app.

    Returns:
        The fake. A test can read `revoked_sessions` and set `is_unavailable`.
    """
    return FakeAuthenticationAdapter()


@pytest.fixture
def fake_leaked_password_checker() -> FakeLeakedPasswordChecker:
    """Give a fake leaked-password checker that knows no leaked password.

    A test file can define its own fixture with this name to add some.

    Returns:
        The fake. A test can read `checked_password_count`.
    """
    return FakeLeakedPasswordChecker()


@pytest.fixture
def storage_adapter() -> ObservedStorageAdapter:
    """Give an empty file storage in memory for the app.

    Returns:
        The fake. A test can read its files and stop a request in the middle.
    """
    return ObservedStorageAdapter()


@pytest.fixture
def task_sender() -> RecordedTaskSender:
    """Give a task sender for the app that only remembers the tasks.

    Returns:
        The fake. A test can read `sent_tasks` and set `is_unavailable`.
    """
    return RecordedTaskSender()


@pytest.fixture
def registration_application(
    test_database_engine: AsyncEngine,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    fake_leaked_password_checker: FakeLeakedPasswordChecker,
) -> FastAPI:
    """Give the real app with the TestDB, a test clock and the fakes.

    Args:
        test_database_engine: The engine for the TestDB, with empty tables.
        rate_limit_counter_store: The counter store of the rate limiter.
        fake_authentication_adapter: Replaces Supabase Auth.
        fake_leaked_password_checker: Replaces Have I Been Pwned.

    Returns:
        The app. The keys stay the test keys from `tests/conftest.py`.
    """
    application = create_app()
    clock = ManualClock(NOW)
    application.state.clock = clock
    application.state.rate_limiter = RateLimiter(rate_limit_counter_store, clock)
    application.state.database_session_factory = create_session_factory(
        test_database_engine
    )
    application.state.authentication_adapter = fake_authentication_adapter
    application.state.leaked_password_checker = fake_leaked_password_checker
    return application


@pytest.fixture
async def registration_client(
    registration_application: FastAPI,
) -> AsyncIterator[httpx.AsyncClient]:
    """Give an HTTP client for the registration app.

    Args:
        registration_application: The app of the test.

    Yields:
        A client that talks to the app in memory.
    """
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=registration_application),
        base_url="http://test",
    ) as client:
        yield client


@pytest.fixture
def access_level_application(
    test_database_engine: AsyncEngine,
    key_server: FakeJsonWebKeySetServer,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    fake_leaked_password_checker: FakeLeakedPasswordChecker,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
) -> FastAPI:
    """Give the real app with the test-only routes.

    Args:
        test_database_engine: The engine for the TestDB.
        key_server: The fake key server.
        rate_limit_counter_store: The counter store of the rate limiter.
        fake_authentication_adapter: The fake that replaces the Supabase adapter.
        fake_leaked_password_checker: Replaces Have I Been Pwned.
        storage_adapter: The file storage in memory.
        task_sender: Replaces the queue in Redis.

    Returns:
        The app. A test can change its state, for example the rate limit groups.
    """
    # The real app, with a test clock, the TestDB and the fake key server.
    # The rate limiter uses the same clock, so a window never ends in a test.
    application = create_app()
    clock = ManualClock(NOW)
    application.state.clock = clock
    application.state.rate_limiter = RateLimiter(rate_limit_counter_store, clock)
    application.state.database_session_factory = create_session_factory(
        test_database_engine
    )
    application.state.access_token_verifier = SupabaseAccessTokenVerifier(
        SupabaseJsonWebKeySetCache(
            TEST_JSON_WEB_KEY_SET_URL, clock, http_transport=key_server.transport
        ),
        TEST_ISSUER,
        clock,
    )

    # The fake adapter ends no real session, so no test calls Supabase. A test
    # reads `revoked_sessions` to see which sessions would end.
    application.state.authentication_adapter = fake_authentication_adapter

    # The route `POST /api/v1/me/password` checks every new password (T-391).
    application.state.leaked_password_checker = fake_leaked_password_checker

    # The admin routes store and delete the PDFs of knowledge sources (T-173).
    application.state.storage_adapter = storage_adapter

    # The upload of a letter sends a background task (T-216).
    application.state.background_task_sender = task_sender

    # One route per access level. Each one shows what its dependency gave
    # it (API_DESIGN §2.2).
    @application.get(CURRENT_USER_ROUTE_PATH)
    async def get_current_user_for_test(current_user: CurrentUser) -> dict[str, str]:
        return _describe_authenticated_user(current_user)

    @application.get(ACTIVE_USER_ROUTE_PATH)
    async def get_active_user_for_test(active_user: ActiveUser) -> dict[str, str]:
        return _describe_authenticated_user(active_user)

    @application.get(PLAN_USER_ROUTE_PATH)
    async def get_plan_user_for_test(plan_user: PlanUser) -> dict[str, str]:
        return _describe_authenticated_user(plan_user)

    @application.get(ADMIN_USER_ROUTE_PATH)
    async def get_admin_user_for_test(admin_user: AdminUser) -> dict[str, str]:
        return _describe_authenticated_user(admin_user)

    return application


@pytest.fixture
async def access_level_client(
    access_level_application: FastAPI,
) -> AsyncIterator[httpx.AsyncClient]:
    """Give an HTTP client for the real app with the test-only routes.

    Args:
        access_level_application: The app of the test.

    Yields:
        A client that talks to the app in memory.
    """
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=access_level_application),
        base_url="http://test",
    ) as client:
        yield client


@pytest.fixture
async def server_error_client(
    access_level_application: FastAPI,
) -> AsyncIterator[httpx.AsyncClient]:
    """Build a client that gets a 500 answer instead of the app error.

    Args:
        access_level_application: The app under test.

    Yields:
        A client that talks to the app in memory.
    """
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=access_level_application, raise_app_exceptions=False
        ),
        base_url="http://test",
    ) as client:
        yield client


@pytest.fixture
def application_clock(access_level_application: FastAPI) -> ManualClock:
    """Give the clock of the app, so a test can let time pass.

    Args:
        access_level_application: The app under test.

    Returns:
        The clock. The request limits use it too.
    """
    clock = access_level_application.state.clock
    assert isinstance(clock, ManualClock)
    return clock


@pytest.fixture
async def case_test_user(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> CaseTestUser:
    """Give a logged-in user for the tests of the header and of the cases.

    Args:
        access_level_application: The app under test.
        server_error_client: A client that gets a 500 instead of the app error.
        test_database_engine: The engine for the TestDB.
        signing_key: The test signing key.

    Returns:
        The user, with an authority and without any letter.
    """
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    return await save_case_test_user(
        test_database_engine, signing_key, server_error_client
    )


@pytest.fixture
async def admin_list_test(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> AdminListTest:
    """Give a logged-in admin for the lists of the admin panel.

    Args:
        access_level_application: The app under test. It gets the keys that
            encrypt the names of the test accounts.
        server_error_client: Talks to the app in memory.
        test_database_engine: The engine for the TestDB, with empty tables.
        signing_key: Signs the access token.

    Returns:
        The admin with everything that a test needs to ask for a list.
    """
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    admin_user_id, header = await save_listed_admin(test_database_engine, signing_key)
    return AdminListTest(
        engine=test_database_engine,
        client=server_error_client,
        admin_user_id=admin_user_id,
        header=header,
    )
