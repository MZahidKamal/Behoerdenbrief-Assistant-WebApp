"""Shared setup and fixtures for all backend tests."""

import asyncio
import os
from collections.abc import AsyncIterator, Iterator

import pytest
from alembic import command
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

# Importing `app.main` builds the app, and that needs the required settings.
# pytest loads this file before any test module, so every test runs with
# these values, also on a computer or CI runner without a `.env` file.
# The address is invented; tests check error links against it.
TEST_FRONTEND_BASE_URL = "https://app.example.test"
os.environ["APP_ENV"] = "test"
os.environ["FRONTEND_BASE_URL"] = TEST_FRONTEND_BASE_URL
os.environ["CORS_ALLOWED_ORIGINS"] = TEST_FRONTEND_BASE_URL

# DATABASE_URL is required. This address can never connect (nothing listens
# on port 1), so no test can reach the development database by mistake. Only
# the integration tests connect, and they use TEST_DATABASE_URL.
UNREACHABLE_DATABASE_URL = (
    "postgresql://test_user:test_password@127.0.0.1:1/no_database"
)
os.environ["DATABASE_URL"] = UNREACHABLE_DATABASE_URL

# REDIS_URL is required (SECURITY §11). Like the database address above, this
# one can never connect (nothing listens on port 1), so no test that builds the
# app can reach the development Redis by mistake. Only the tests of the Redis
# store connect, and they use TEST_REDIS_URL.
UNREACHABLE_REDIS_URL = "redis://127.0.0.1:1/0"
os.environ["REDIS_URL"] = UNREACHABLE_REDIS_URL

# The two Redis URLs of the Celery tasks are required too. They point to the
# same unreachable port, with the databases 1 and 2 of the local values, so no
# test sends a task to the development Redis by mistake.
UNREACHABLE_TASK_QUEUE_REDIS_URL = "redis://127.0.0.1:1/1"
UNREACHABLE_TASK_RESULT_REDIS_URL = "redis://127.0.0.1:1/2"
os.environ["TASK_QUEUE_REDIS_URL"] = UNREACHABLE_TASK_QUEUE_REDIS_URL
os.environ["TASK_RESULT_REDIS_URL"] = UNREACHABLE_TASK_RESULT_REDIS_URL

# ENCRYPTION_KEYS and ENCRYPTION_KEY_CURRENT_VERSION are required (MEMORY
# D-121). This key is invented and public: it is the bytes 0, 1, 2, … 31 in
# base64. It is only for tests and must never be used anywhere else.
TEST_ENCRYPTION_KEYS = "1:AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="
os.environ["ENCRYPTION_KEYS"] = TEST_ENCRYPTION_KEYS
os.environ["ENCRYPTION_KEY_CURRENT_VERSION"] = "1"

# IDENTITY_HASH_KEY is required (MEMORY D-124). This key is invented and
# public: it is the bytes 32, 33, 34, … 63 in base64, so it is never equal
# to the test encryption key above. It is only for tests.
TEST_IDENTITY_HASH_KEY = "ICEiIyQlJicoKSorLC0uLzAxMjM0NTY3ODk6Ozw9Pj8="
os.environ["IDENTITY_HASH_KEY"] = TEST_IDENTITY_HASH_KEY

# RATE_LIMIT_IP_HASH_KEY is required (MEMORY D-181). This key is invented and
# public: it is the bytes 64, 65, 66, … 95 in base64, so it is never equal to
# the other test keys. It is only for tests.
TEST_RATE_LIMIT_IP_HASH_KEY = "QEFCQ0RFRkdISUpLTE1OT1BRUlNUVVZXWFlaW1xdXl8="
os.environ["RATE_LIMIT_IP_HASH_KEY"] = TEST_RATE_LIMIT_IP_HASH_KEY

# REACTIVATION_CODE_HASH_KEY is required (MEMORY D-196). This key is invented
# and public: it is the bytes 96, 97, 98, … 127 in base64, so it is never equal
# to the other test keys. It is only for tests.
TEST_REACTIVATION_CODE_HASH_KEY = "YGFiY2RlZmdoaWprbG1ub3BxcnN0dXZ3eHl6e3x9fn8="
os.environ["REACTIVATION_CODE_HASH_KEY"] = TEST_REACTIVATION_CODE_HASH_KEY

# CASE_REFERENCE_HASH_KEY is required (MEMORY D-382). This key is invented and
# public: it is the bytes 128, 129, 130, … 159 in base64, so it is never equal
# to the other test keys. It is only for tests.
TEST_CASE_REFERENCE_HASH_KEY = "gIGCg4SFhoeIiYqLjI2Oj5CRkpOUlZaXmJmam5ydnp8="
os.environ["CASE_REFERENCE_HASH_KEY"] = TEST_CASE_REFERENCE_HASH_KEY

# SUPABASE_URL and SUPABASE_JWT_ISSUER are required (SECURITY §4.3). These
# addresses are invented; nothing connects to them. The token tests use their
# own fake key server instead of the network.
TEST_SUPABASE_URL = "https://supabase.example.test"
TEST_SUPABASE_JWT_ISSUER = f"{TEST_SUPABASE_URL}/auth/v1"
os.environ["SUPABASE_URL"] = TEST_SUPABASE_URL
os.environ["SUPABASE_JWT_ISSUER"] = TEST_SUPABASE_JWT_ISSUER

# SUPABASE_SECRET_KEY and SUPABASE_PUBLISHABLE_KEY are required (MEMORY
# D-052). These keys are invented and public: they have only the right prefix.
# Nothing connects with them. The adapter tests use a fake transport.
TEST_SUPABASE_SECRET_KEY = "sb_secret_invented_test_key"  # noqa: S105  (invented)
TEST_SUPABASE_PUBLISHABLE_KEY = "sb_publishable_invented_test_key"
os.environ["SUPABASE_SECRET_KEY"] = TEST_SUPABASE_SECRET_KEY
os.environ["SUPABASE_PUBLISHABLE_KEY"] = TEST_SUPABASE_PUBLISHABLE_KEY

# SENTRY_DSN is optional, and no test may ever send a report. Only spaces mean
# "off". An empty text would not be enough: then a value from a local `.env`
# file would be used.
os.environ["SENTRY_DSN"] = " "

# The same for the key of Stripe: no test may ever call Stripe with the key of a
# local `.env` file.
os.environ["STRIPE_SECRET_KEY"] = " "  # noqa: S105  (it means "off")

# These imports come after the settings above (APP_ENV must be set first).
from app.core.config import load_settings  # noqa: E402
from app.core.database import (  # noqa: E402
    create_database_engine,
    create_session_factory,
)
from app.core.redis_client import create_redis_client  # noqa: E402
from app.main import create_app  # noqa: E402
from app.worker.task_base import (  # noqa: E402
    start_worker_runtime,
    stop_worker_runtime,
)
from tests.support.database_cleanup import empty_application_tables  # noqa: E402
from tests.support.default_rights import execute_statements  # noqa: E402
from tests.support.in_memory_rate_limit_counter_store import (  # noqa: E402
    InMemoryRateLimitCounterStoreForApp,
)
from tests.support.mfa_factors import (  # noqa: E402
    CREATE_MFA_FACTORS_STATEMENTS,
    empty_mfa_factors,
)
from tests.support.migrations import (  # noqa: E402
    build_alembic_configuration_for_test_database,
)
from tests.support.redis_test_database import (  # noqa: E402
    empty_test_redis_database,
)
from tests.support.report_parameters import (  # noqa: E402
    refuse_parameters_that_the_report_cannot_store,
)
from tests.support.worker_runtime import empty_test_database  # noqa: E402

# Adds the option `--shard`, with which the CI divides the tests (MEMORY D-163).
pytest_plugins = ["tests.support.suite_shards"]

# The name from T-033 and ARCHITECTURE §9.2.
TEST_DATABASE_NAME = "behoerdenbrief_assistant_webapp_testdb"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Stop before the first test when the report cannot store a parameter.

    pytest calls this function after it has collected the tests.

    Args:
        items: The collected tests.
    """
    refuse_parameters_that_the_report_cannot_store(items)


async def _read_current_database_name(database_url: SecretStr) -> str | None:
    engine = create_database_engine(database_url)
    try:
        async with engine.connect() as connection:
            database_name: str | None = await connection.scalar(
                select(func.current_database())
            )
            return database_name
    finally:
        await engine.dispose()


@pytest.fixture(autouse=True)
def use_in_memory_rate_limit_counter_store(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Make every app of a test count its requests in memory, not in Redis.

    `create_app` builds a Redis store, and `REDIS_URL` in this file points to
    a port where nothing listens. With the general limits, every request
    would try to reach Redis and write a warning. So each `create_app` gets a
    new store in memory, and no test needs Redis, unless it asks for it.

    A test that checks the real store (the marker `real_rate_limit_store`)
    keeps it. The Redis tests are not affected: they import the store from
    `app.core.rate_limit`, and this fixture changes only the name in
    `app.main`.

    Args:
        request: The running test, to find its markers.
        monkeypatch: Replaces the store class for this test only.
    """
    if request.node.get_closest_marker("real_rate_limit_store") is not None:
        return

    monkeypatch.setattr(
        "app.main.RedisRateLimitCounterStore", InMemoryRateLimitCounterStoreForApp
    )


@pytest.fixture
async def api_client() -> AsyncIterator[AsyncClient]:
    """Give an HTTP client that talks to a new app in memory.

    `ASGITransport` sends each request straight into the app. So no server
    and no network are needed, but the request still passes through all of
    FastAPI (routing, validation, responses).

    Yields:
        A client. Use paths like `/health`; the host name is not important.
    """
    async with AsyncClient(
        transport=ASGITransport(app=create_app()),
        base_url="http://test",
    ) as client:
        yield client


@pytest.fixture(scope="session")
def test_database_url() -> SecretStr:
    """Give the URL of the TestDB, after a check that it really is the TestDB.

    Tests that change the schema (migrations) must never run on another
    database, even when `TEST_DATABASE_URL` is set wrong. The check runs once
    per test run.

    Returns:
        The connection string as a secret, so it is never printed.
    """
    # The TestDB URL comes from the environment (CI) or server_side/.env.
    settings = load_settings()
    if settings.test_database_url is None:
        pytest.fail(
            "TEST_DATABASE_URL is not set. Start the local Supabase, create the "
            "TestDB (README) and set TEST_DATABASE_URL in server_side/.env."
        )

    # Safety: ask Postgres which database the URL really points to.
    current_database_name = asyncio.run(
        _read_current_database_name(settings.test_database_url)
    )
    if current_database_name != TEST_DATABASE_NAME:
        pytest.fail(
            f"TEST_DATABASE_URL points to {current_database_name!r}, "
            f"not to {TEST_DATABASE_NAME!r}. No test was run on it."
        )
    return settings.test_database_url


@pytest.fixture(scope="session")
def migrated_test_database_url(test_database_url: SecretStr) -> SecretStr:
    """Give the TestDB URL after all migrations ran once for this test run.

    Between two tests the TestDB is always at `head`; migration tests that
    go down to `base` bring it back up at their end (ARCHITECTURE §9.2).

    Args:
        test_database_url: The checked TestDB URL.

    Returns:
        The same URL, now with all tables in place.
    """
    command.upgrade(
        build_alembic_configuration_for_test_database(test_database_url), "head"
    )
    # Supabase Auth owns this table, so no migration of ours creates it
    # (MEMORY D-211).
    asyncio.run(
        execute_statements(test_database_url, list(CREATE_MFA_FACTORS_STATEMENTS))
    )
    return test_database_url


@pytest.fixture
async def test_database_session(
    migrated_test_database_url: SecretStr,
) -> AsyncIterator[AsyncSession]:
    """Give a real session on the migrated TestDB, with all tables empty.

    The tables are emptied before the test, not after it, so rows left by an
    earlier test run that crashed are removed too (ARCHITECTURE §9.2).

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.

    Yields:
        A session. The test decides when to commit; nothing is rolled back
        for it.
    """
    engine = create_database_engine(migrated_test_database_url)
    try:
        # Empty all tables in its own short transaction, committed at once.
        async with engine.begin() as connection:
            await empty_application_tables(connection)
            await empty_mfa_factors(connection)

        async with create_session_factory(engine)() as session:
            yield session
    finally:
        await engine.dispose()


@pytest.fixture
def worker_runtime_on_test_database(
    migrated_test_database_url: SecretStr,
) -> Iterator[SecretStr]:
    """Start the runtime of a worker process on the TestDB, with empty tables.

    It is the same start as in a real worker process, only with another
    database (ARCHITECTURE §9.2). It works for synchronous tests.

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.

    Yields:
        The TestDB URL, to check the saved rows from another connection.
    """
    empty_test_database(migrated_test_database_url)
    start_worker_runtime(migrated_test_database_url)
    try:
        yield migrated_test_database_url
    finally:
        stop_worker_runtime()


@pytest.fixture(scope="session")
def test_redis_url() -> SecretStr:
    """Give the URL of the Redis test database.

    The URL was already checked when the settings were read: it names a
    database from 1 to 15, never the database of `REDIS_URL`
    (`app/core/config.py`).

    Returns:
        The address as a secret, so it is never printed.
    """
    # The URL comes from the environment (CI) or server_side/.env.
    settings = load_settings()
    if settings.test_redis_url is None:
        pytest.fail(
            "TEST_REDIS_URL is not set. Start Redis (docker compose up -d redis) "
            "and set TEST_REDIS_URL in server_side/.env (README)."
        )
    return settings.test_redis_url


@pytest.fixture
async def test_redis_client(test_redis_url: SecretStr) -> AsyncIterator[Redis]:
    """Give a Redis client on the test database, with all keys deleted.

    The keys are deleted before the test, not after it, so keys left by an
    earlier test run that crashed are removed too. A new client is made for
    each test, because each test has its own event loop.

    Args:
        test_redis_url: The URL of the Redis test database.

    Yields:
        The client. It is closed after the test.
    """
    redis_client = create_redis_client(test_redis_url)
    try:
        try:
            await empty_test_redis_database(redis_client)
        except RedisError:
            pytest.fail(
                "TEST_REDIS_URL cannot be reached. Start Redis "
                "(docker compose up -d redis)."
            )
        yield redis_client
    finally:
        await redis_client.aclose()
