"""Unit tests for the shared dependencies in `app/core/dependencies.py`."""

import ipaddress
from datetime import UTC, datetime

import allure
import pytest
from fastapi import FastAPI, Request

from app.core.client_ip_address import build_client_ip_identifier
from app.core.config import load_settings
from app.core.dependencies import (
    get_access_token_verifier,
    get_authentication_adapter,
    get_client_identifier,
    get_clock,
    get_database_session_factory,
    get_rate_limit_groups,
    get_rate_limiter,
)
from app.core.rate_limit import RateLimiter
from app.core.rate_limit_groups import build_rate_limit_groups
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3, MEMORY D-119).
INJECTED_CLOCK_STORY = "RULES §10.2"


def test_get_database_session_factory_raises_runtime_error_when_app_has_none() -> None:
    # Arrange: an app that was not built with `create_app`.
    request = Request({"type": "http", "app": FastAPI()})

    # Act
    with pytest.raises(RuntimeError) as error_information:
        get_database_session_factory(request)

    # Assert
    assert "no database session factory" in str(error_information.value)


def test_get_clock_returns_clock_of_app_state_when_app_has_one() -> None:
    allure.dynamic.story(INJECTED_CLOCK_STORY)

    # Arrange
    application = FastAPI()
    clock = ManualClock(datetime(2026, 12, 5, 12, 0, tzinfo=UTC))
    application.state.clock = clock
    request = Request({"type": "http", "app": application})

    # Act
    returned_clock = get_clock(request)

    # Assert
    assert returned_clock is clock


@pytest.mark.parametrize(
    "stored_value",
    [None, "not a clock"],
    ids=["missing", "wrong_type"],
)
def test_get_clock_raises_runtime_error_when_app_has_no_clock(
    stored_value: object,
) -> None:
    allure.dynamic.story(INJECTED_CLOCK_STORY)

    # Arrange: an app that was not built with `create_app`.
    application = FastAPI()
    if stored_value is not None:
        application.state.clock = stored_value
    request = Request({"type": "http", "app": application})

    # Act
    with pytest.raises(RuntimeError) as error_information:
        get_clock(request)

    # Assert
    assert "no clock" in str(error_information.value)


def test_get_access_token_verifier_raises_runtime_error_when_app_has_none() -> None:
    allure.dynamic.story("SECURITY §4.3")

    # Arrange: an app that was not built with `create_app`.
    request = Request({"type": "http", "app": FastAPI()})

    # Act
    with pytest.raises(RuntimeError) as error_information:
        get_access_token_verifier(request)

    # Assert
    assert "no access token verifier" in str(error_information.value)


def test_get_authentication_adapter_returns_app_adapter_when_app_has_one() -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    # Arrange
    application = FastAPI()
    authentication_adapter = FakeAuthenticationAdapter()
    application.state.authentication_adapter = authentication_adapter
    request = Request({"type": "http", "app": application})

    # Act
    returned_adapter = get_authentication_adapter(request)

    # Assert
    assert returned_adapter is authentication_adapter


@pytest.mark.parametrize(
    "stored_value",
    [None, object()],
    ids=["missing", "object"],
)
def test_get_authentication_adapter_raises_runtime_error_when_app_has_none(
    stored_value: object,
) -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    # Arrange: an app that was not built with `create_app`. A plain object
    # has none of the adapter methods, so it is not an `AuthenticationAdapter`.
    application = FastAPI()
    if stored_value is not None:
        application.state.authentication_adapter = stored_value
    request = Request({"type": "http", "app": application})

    # Act
    with pytest.raises(RuntimeError) as error_information:
        get_authentication_adapter(request)

    # Assert
    assert "no authentication adapter" in str(error_information.value)


def test_get_rate_limiter_returns_app_rate_limiter_when_called() -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange
    application = FastAPI()
    clock = ManualClock(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    rate_limiter = RateLimiter(InMemoryRateLimitCounterStore(), clock)
    application.state.rate_limiter = rate_limiter
    request = Request({"type": "http", "app": application})

    # Act
    returned_rate_limiter = get_rate_limiter(request)

    # Assert
    assert returned_rate_limiter is rate_limiter


@pytest.mark.parametrize(
    "stored_value",
    [None, "not a rate limiter"],
    ids=["missing", "wrong_type"],
)
def test_get_rate_limiter_raises_runtime_error_when_app_has_no_rate_limiter(
    stored_value: object,
) -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange: an app that was not built with `create_app`.
    application = FastAPI()
    if stored_value is not None:
        application.state.rate_limiter = stored_value
    request = Request({"type": "http", "app": application})

    # Act
    with pytest.raises(RuntimeError) as error_information:
        get_rate_limiter(request)

    # Assert
    assert "no rate limiter" in str(error_information.value)


def test_get_rate_limit_groups_returns_app_groups_when_app_has_them() -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange
    application = FastAPI()
    groups = build_rate_limit_groups(load_settings(environment_file=None))
    application.state.rate_limit_groups = groups
    request = Request({"type": "http", "app": application})

    # Act
    returned_groups = get_rate_limit_groups(request)

    # Assert
    assert returned_groups is groups


@pytest.mark.parametrize(
    "stored_value",
    [None, "not rate limit groups"],
    ids=["missing", "wrong_type"],
)
def test_get_rate_limit_groups_raises_runtime_error_when_app_has_none(
    stored_value: object,
) -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange: an app that was not built with `create_app`.
    application = FastAPI()
    if stored_value is not None:
        application.state.rate_limit_groups = stored_value
    request = Request({"type": "http", "app": application})

    # Act
    with pytest.raises(RuntimeError) as error_information:
        get_rate_limit_groups(request)

    # Assert
    assert "no rate limit groups" in str(error_information.value)


def test_get_client_identifier_returns_hashed_address_when_app_has_settings() -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange: no proxy is trusted, so the connection address counts.
    application = FastAPI()
    hash_key = bytes([7]) * 32
    application.state.trusted_proxy_count = 0
    application.state.rate_limit_ip_hash_key = hash_key
    request = Request(
        {
            "type": "http",
            "app": application,
            "client": ("203.0.113.7", 50000),
            "headers": [],
        }
    )

    # Act
    identifier = get_client_identifier(request)

    # Assert
    assert identifier == build_client_ip_identifier(
        ipaddress.ip_address("203.0.113.7"), hash_key
    )


@pytest.mark.parametrize(
    ("trusted_proxy_count", "hash_key"),
    [
        (None, bytes([7]) * 32),
        (0, None),
        ("0", bytes([7]) * 32),
        (0, "not bytes"),
    ],
    ids=["no_count", "no_key", "count_wrong_type", "key_wrong_type"],
)
def test_get_client_identifier_raises_runtime_error_when_settings_are_missing(
    trusted_proxy_count: object, hash_key: object
) -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange: an app that was not built with `create_app`.
    application = FastAPI()
    if trusted_proxy_count is not None:
        application.state.trusted_proxy_count = trusted_proxy_count
    if hash_key is not None:
        application.state.rate_limit_ip_hash_key = hash_key
    request = Request(
        {
            "type": "http",
            "app": application,
            "client": ("203.0.113.7", 50000),
            "headers": [],
        }
    )

    # Act
    with pytest.raises(RuntimeError) as error_information:
        get_client_identifier(request)

    # Assert
    assert "no client identification settings" in str(error_information.value)
