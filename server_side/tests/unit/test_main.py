"""Unit tests for the app factory in `app/main.py`."""

from collections.abc import Iterator

import allure
import pytest
from fastapi import FastAPI

import app.core.config as config_module
import app.main as main_module
from app.core.config import InvalidSettingsError, get_settings
from app.core.date_and_time import SystemClock
from app.core.rate_limit import RateLimiter, RedisRateLimitCounterStore
from app.core.security import SupabaseAccessTokenVerifier
from app.main import create_app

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
