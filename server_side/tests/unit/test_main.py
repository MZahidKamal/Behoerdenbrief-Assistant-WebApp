"""Unit tests for the app factory in `app/main.py`."""

import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, suppress

import allure
import pytest
from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

import app.core.config as config_module
import app.main as main_module
from app.core.config import InvalidSettingsError, get_settings
from app.core.date_and_time import SystemClock
from app.core.download_tokens import RedisDownloadTokenStore
from app.core.encryption import EncryptionKeys
from app.core.error_reports import ErrorReportMiddleware
from app.core.general_rate_limit_middleware import GeneralRateLimitMiddleware
from app.core.identity_data_retention import IdentityDataRetention
from app.core.logging import RequestIdMiddleware
from app.core.rate_limit import RateLimiter, RedisRateLimitCounterStore
from app.core.rate_limit_groups import build_rate_limit_groups
from app.core.security import SupabaseAccessTokenVerifier
from app.core.security_headers import SecurityHeadersMiddleware
from app.integrations import google_cloud
from app.integrations.authentication.supabase import SupabaseAuthenticationAdapter
from app.integrations.leaked_passwords.have_i_been_pwned import (
    HaveIBeenPwnedLeakedPasswordChecker,
)
from app.integrations.storage.supabase import SupabaseStorageAdapter
from app.main import create_app
from app.mcp_server.browser_block import McpBrowserBlockMiddleware
from tests.support.error_reports import build_settings_with_dsn
from tests.support.fake_google_cloud import (
    FakeTransport,
    build_access,
    create_fake_client,
)

# Allure groups the results by feature. The app factory belongs to no feature.
pytestmark = [allure.feature("server")]


class FakeEngine:
    """An engine that only counts how often it is closed."""

    def __init__(self) -> None:
        self.dispose_count = 0

    async def dispose(self) -> None:
        """Count the close."""
        self.dispose_count += 1


class FailingFakeEngine(FakeEngine):
    """An engine whose close fails, like a broken database connection."""

    async def dispose(self) -> None:
        """Count the close and fail."""
        await super().dispose()
        raise RuntimeError("The engine cannot be closed.")


class FakeRedisClient:
    """A Redis client that only counts how often it is closed."""

    def __init__(self) -> None:
        self.close_count = 0

    async def aclose(self) -> None:
        """Count the close."""
        self.close_count += 1


@pytest.fixture(autouse=True)
def clear_settings_cache() -> Iterator[None]:
    """Empty the settings cache before and after each test.

    So each test reads the settings of its own environment.

    Yields:
        Nothing. The test runs between the setup and the clean-up.
    """
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_create_app_returns_app_with_title_when_settings_are_valid() -> None:
    # Arrange: tests/conftest.py has set APP_ENV.

    # Act
    created_app = create_app()

    # Assert
    assert isinstance(created_app, FastAPI)
    assert created_app.title == "Behördenbrief Assistant API"


def test_create_app_returns_new_app_when_called_twice() -> None:
    # Arrange: tests/conftest.py has set APP_ENV.

    # Act
    first_app = create_app()
    second_app = create_app()

    # Assert
    assert first_app is not second_app


def test_create_app_raises_invalid_settings_error_when_app_env_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange: remove APP_ENV. `get_settings` must also skip the real `.env`
    # file, so we let it call `load_settings` without a file.
    monkeypatch.delenv("APP_ENV")
    original_load_settings = config_module.load_settings
    monkeypatch.setattr(
        config_module,
        "load_settings",
        lambda: original_load_settings(environment_file=None),
    )

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        create_app()

    # Assert
    assert "APP_ENV" in str(error_information.value)


def test_main_module_exposes_app_when_imported() -> None:
    # Arrange: the module was imported at the top of this file.

    # Act
    module_app = main_module.app

    # Assert
    assert isinstance(module_app, FastAPI)


def test_create_app_stores_one_clock_and_token_verifier_when_app_is_built() -> None:
    allure.dynamic.story("SECURITY §4.3")

    # Arrange: tests/conftest.py has set SUPABASE_URL and SUPABASE_JWT_ISSUER.
    settings = get_settings()

    # Act
    application = create_app()

    # Assert: the verifier uses the settings and the same clock as the app
    # state (MEMORY D-177). The private values are read only in this test.
    clock = application.state.clock
    access_token_verifier = application.state.access_token_verifier
    assert isinstance(clock, SystemClock)
    assert isinstance(access_token_verifier, SupabaseAccessTokenVerifier)
    assert access_token_verifier._issuer == settings.supabase_jwt_issuer
    assert access_token_verifier._clock is clock
    json_web_key_set_cache = access_token_verifier._json_web_key_set_cache
    assert json_web_key_set_cache._json_web_key_set_url == (
        "https://supabase.example.test/auth/v1/.well-known/jwks.json"
    )
    assert json_web_key_set_cache._clock is clock


def test_create_app_stores_supabase_authentication_adapter_when_app_is_built() -> None:
    allure.dynamic.story("SECURITY §4.2")

    # Arrange: tests/conftest.py has set SUPABASE_URL and the two Supabase keys.
    settings = get_settings()

    # Act
    application = create_app()

    # Assert: the adapter uses the settings and the real network (MEMORY
    # D-184). The private values are read only in this test.
    authentication_adapter = application.state.authentication_adapter
    assert isinstance(authentication_adapter, SupabaseAuthenticationAdapter)
    assert authentication_adapter._supabase_url == "https://supabase.example.test"
    assert authentication_adapter._publishable_key == settings.supabase_publishable_key
    assert authentication_adapter._secret_key == settings.supabase_secret_key
    assert authentication_adapter._http_transport is None


def test_create_app_stores_have_i_been_pwned_checker_in_state() -> None:
    allure.dynamic.story("SECURITY §4.1")

    # Act
    application = create_app()

    # Assert: the real checker; tests replace it with the fake (MEMORY
    # D-188). `getattr` makes a missing value fail on the assert.
    leaked_password_checker = getattr(
        application.state, "leaked_password_checker", None
    )
    assert isinstance(leaked_password_checker, HaveIBeenPwnedLeakedPasswordChecker)


def test_create_app_stores_supabase_storage_adapter_when_app_is_built() -> None:
    allure.dynamic.story("SECURITY §7")

    # Arrange: tests/conftest.py has set SUPABASE_URL and SUPABASE_SECRET_KEY.
    settings = get_settings()

    # Act
    application = create_app()

    # Assert: the adapter uses the settings and the real network. The private
    # values are read only in this test.
    storage_adapter = getattr(application.state, "storage_adapter", None)
    assert isinstance(storage_adapter, SupabaseStorageAdapter)
    assert storage_adapter._supabase_url == "https://supabase.example.test"
    assert storage_adapter._secret_key == settings.supabase_secret_key
    assert storage_adapter._http_transport is None


def test_create_app_stores_redis_token_store_with_the_shared_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("SECURITY §7")

    # Arrange: `create_app` gets a fake Redis client instead of a real one.
    fake_redis_client = FakeRedisClient()
    monkeypatch.setattr(
        main_module, "create_redis_client", lambda _url: fake_redis_client
    )

    # Act
    application = create_app()

    # Assert: the client that `create_app` also closes.
    download_token_store = getattr(application.state, "download_token_store", None)
    assert isinstance(download_token_store, RedisDownloadTokenStore)
    redis_client: object = download_token_store._redis_client
    assert redis_client is fake_redis_client


def test_create_app_stores_identity_hash_key_and_encryption_keys() -> None:
    allure.dynamic.story("SECURITY §13")

    # Arrange: tests/conftest.py has set the keys.
    settings = get_settings()

    # Act
    application = create_app()

    # Assert: the keys come from the settings (MEMORY D-121).
    state = application.state
    assert getattr(state, "identity_hash_key", None) == settings.identity_hash_key
    assert getattr(state, "encryption_keys", None) == EncryptionKeys.from_settings(
        settings
    )


def test_create_app_uses_the_two_settings_of_the_retention_period(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("SECURITY §16.4")

    # Arrange: not the default values, so fixed numbers in `create_app` fail.
    monkeypatch.setenv("IDENTITY_DATA_RETENTION_YEARS_AFTER_INVOICE", "11")
    monkeypatch.setenv("IDENTITY_DATA_RETENTION_DAYS_AFTER_DELETION", "33")

    # Act
    application = create_app()

    # Assert
    retention = getattr(application.state, "identity_data_retention", None)
    assert retention == IdentityDataRetention(
        years_after_invoice=11, days_after_deletion=33
    )


async def test_create_app_closes_database_engine_when_app_stops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange: `create_app` gets the fake engine instead of a real one.
    fake_engine = FakeEngine()
    monkeypatch.setattr(main_module, "create_database_engine", lambda _url: fake_engine)
    application = create_app()

    # Act: start and stop the app, as Uvicorn does.
    async with application.router.lifespan_context(application):
        assert fake_engine.dispose_count == 0

    # Assert
    assert fake_engine.dispose_count == 1


@pytest.mark.real_rate_limit_store
def test_create_app_stores_rate_limiter_when_app_is_built() -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange and act: tests/conftest.py has set REDIS_URL.
    application = create_app()

    # Assert: the limiter uses Redis and the same clock as the app state.
    # The private values are read only in this test.
    rate_limiter = application.state.rate_limiter
    assert isinstance(rate_limiter, RateLimiter)
    assert isinstance(rate_limiter._counter_store, RedisRateLimitCounterStore)
    assert rate_limiter._clock is application.state.clock


def test_create_app_stores_groups_and_client_settings_when_app_is_built() -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange: tests/conftest.py has set the environment.
    settings = get_settings()

    # Act
    application = create_app()

    # Assert: the groups come from the settings, and the client identification
    # gets the proxy count and the secret key as plain values. `getattr` makes
    # a missing value fail on the assert, not with an `AttributeError`.
    state = application.state
    assert getattr(state, "rate_limit_groups", None) == build_rate_limit_groups(
        settings
    )
    assert getattr(state, "trusted_proxy_count", None) == settings.trusted_proxy_count
    assert getattr(state, "rate_limit_ip_hash_key", None) == (
        settings.rate_limit_ip_hash_key.get_secret_value()
    )


def test_create_app_puts_rate_limit_middleware_inside_cors_and_request_id() -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange and act: `user_middleware` lists the outermost one first
    # (`add_middleware` inserts at index 0, Starlette builds the stack from
    # the end of the list).
    application = create_app()
    middleware_classes: list[object] = [
        entry.cls for entry in application.user_middleware
    ]

    # Assert: a preflight must not be counted (CORS is outside), and the log
    # lines of the middleware need the request id (RequestId is outside).
    rate_limit_position = middleware_classes.index(GeneralRateLimitMiddleware)
    assert middleware_classes.index(CORSMiddleware) < rate_limit_position
    assert middleware_classes.index(RequestIdMiddleware) < rate_limit_position


async def test_create_app_closes_redis_client_when_app_stops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange: `create_app` gets a fake Redis client instead of a real one.
    fake_redis_client = FakeRedisClient()
    monkeypatch.setattr(
        main_module, "create_redis_client", lambda _url: fake_redis_client
    )
    application = create_app()

    # Act: start and stop the app, as Uvicorn does.
    async with application.router.lifespan_context(application):
        assert fake_redis_client.close_count == 0

    # Assert
    assert fake_redis_client.close_count == 1


async def test_create_app_closes_redis_client_when_closing_database_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange: closing the database fails.
    fake_redis_client = FakeRedisClient()
    monkeypatch.setattr(
        main_module, "create_redis_client", lambda _url: fake_redis_client
    )
    monkeypatch.setattr(
        main_module, "create_database_engine", lambda _url: FailingFakeEngine()
    )
    application = create_app()

    # Act
    with pytest.raises(RuntimeError):
        async with application.router.lifespan_context(application):
            pass

    # Assert: Redis is closed anyway.
    assert fake_redis_client.close_count == 1


def test_create_app_puts_browser_block_between_headers_and_cors() -> None:
    allure.dynamic.story("SECURITY §10a.2")

    middleware_classes: list[object] = [
        entry.cls for entry in create_app().user_middleware
    ]

    # The first one is the outermost one. The error reports are outside of all,
    # so they also see an error in another middleware (SECURITY §15).
    assert middleware_classes[:4] == [
        ErrorReportMiddleware,
        SecurityHeadersMiddleware,
        McpBrowserBlockMiddleware,
        CORSMiddleware,
    ]


@pytest.mark.parametrize("closing_fails", [True, False])
async def test_error_reports_run_only_between_start_and_stop_of_app(
    monkeypatch: pytest.MonkeyPatch, *, closing_fails: bool
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange: a DSN is set, and closing the database can fail.
    monkeypatch.setattr(main_module, "get_settings", build_settings_with_dsn)
    fake_engine = FailingFakeEngine() if closing_fails else FakeEngine()
    monkeypatch.setattr(main_module, "create_database_engine", lambda _url: fake_engine)
    app_logger = logging.getLogger("app")
    handler_counts = [len(app_logger.handlers)]

    # Act: building the app alone starts nothing, because commands do it too.
    application = create_app()
    handler_counts.append(len(app_logger.handlers))
    with suppress(RuntimeError):
        async with application.router.lifespan_context(application):
            handler_counts.append(len(app_logger.handlers))
    handler_counts.append(len(app_logger.handlers))

    # Assert
    handlers_before = handler_counts[0]
    assert handler_counts == [
        handlers_before,
        handlers_before,
        handlers_before + 1,
        handlers_before,
    ]


async def test_app_warns_once_at_start_when_production_has_no_dsn(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange
    settings = build_settings_with_dsn(app_env="production", sentry_dsn=None)
    monkeypatch.setattr(main_module, "get_settings", lambda: settings)
    application = create_app()

    # Act
    with caplog.at_level(logging.WARNING, logger="app"):
        async with application.router.lifespan_context(application):
            pass

    # Assert
    assert [record.getMessage() for record in caplog.records] == [
        "Error reports are off, because SENTRY_DSN is not set",
        "Email is off, because the Mailjet settings are not set",
        "Payments are off, because STRIPE_SECRET_KEY is not set",
    ]


class FailingMcpEndpoint:
    """An MCP server that fails when it starts, or when it stops."""

    def __init__(self, *, fails_at_start: bool) -> None:
        self.fails_at_start = fails_at_start

    @asynccontextmanager
    async def run(self, _parts: object) -> AsyncIterator[None]:
        """Fail at the chosen moment."""
        if self.fails_at_start:
            raise RuntimeError("The MCP server failed.")
        yield
        raise RuntimeError("The MCP server failed.")


@pytest.mark.parametrize("fails_at_start", [True, False])
async def test_create_app_closes_connections_when_the_mcp_server_fails(
    monkeypatch: pytest.MonkeyPatch, *, fails_at_start: bool
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.12")
    fake_redis_client = FakeRedisClient()
    fake_engine = FakeEngine()
    monkeypatch.setattr(
        main_module, "create_redis_client", lambda _url: fake_redis_client
    )
    monkeypatch.setattr(main_module, "create_database_engine", lambda _url: fake_engine)
    application = create_app()
    application.state.mcp_http_endpoint = FailingMcpEndpoint(
        fails_at_start=fails_at_start
    )

    with pytest.raises(RuntimeError, match="The MCP server failed"):
        async with application.router.lifespan_context(application):
            pass

    assert fake_engine.dispose_count == 1
    assert fake_redis_client.close_count == 1


async def test_create_app_closes_google_cloud_client_when_app_stops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    # Arrange: a request of the app has opened a client.
    transport = FakeTransport()
    monkeypatch.setattr(
        google_cloud,
        "create_google_cloud_client",
        lambda _access: create_fake_client(transport),
    )
    application = create_app()

    # Act: start and stop the app, as Uvicorn does.
    async with application.router.lifespan_context(application):
        google_cloud.get_google_cloud_client(build_access())
        was_closed_too_early = transport.is_closed

    # Assert
    assert not was_closed_too_early
    assert transport.is_closed
