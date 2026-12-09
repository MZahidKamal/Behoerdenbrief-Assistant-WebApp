"""Unit tests for the shared dependencies in `app/core/dependencies.py`."""

from datetime import UTC, datetime

import allure
import pytest
from fastapi import FastAPI, Request

from app.core.dependencies import (
    get_access_token_verifier,
    get_clock,
    get_database_session_factory,
    get_rate_limiter,
)
from app.core.rate_limit import RateLimiter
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
