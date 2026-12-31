"""Unit tests for the shared dependencies in `app/core/dependencies.py`."""

import ipaddress
from collections.abc import Callable
from datetime import UTC, datetime

import allure
import pytest
from fastapi import FastAPI, Request
from pydantic import SecretBytes

from app.core.client_ip_address import build_client_ip_identifier
from app.core.config import load_settings
from app.core.dependencies import (
    get_access_token_verifier,
    get_authentication_adapter,
    get_background_task_sender,
    get_case_reference_hash_key,
    get_client_identifier,
    get_clock,
    get_database_session_factory,
    get_download_token_store,
    get_encryption_keys,
    get_identity_data_retention,
    get_identity_hash_key,
    get_leaked_password_checker,
    get_letter_usage_limit,
    get_rate_limit_groups,
    get_rate_limit_hash_key,
    get_rate_limiter,
    get_storage_adapter,
    get_upload_places,
)
from app.core.encryption import EncryptionKeys
from app.core.identity_data_retention import IdentityDataRetention
from app.core.letter_usage_limit import LetterUsageLimit
from app.core.rate_limit import RateLimiter
from app.core.rate_limit_groups import build_rate_limit_groups
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from app.integrations.leaked_passwords.fake import FakeLeakedPasswordChecker
from app.integrations.storage.fake import FakeStorageAdapter
from tests.support.in_memory_download_token_store import InMemoryDownloadTokenStore
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.manual_clock import ManualClock
from tests.support.recorded_task_sender import RecordedTaskSender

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


# Invented keys, only for these tests; 32 bytes like the real ones.
TEST_IDENTITY_HASH_KEY = SecretBytes(bytes([9]) * 32)
TEST_ENCRYPTION_KEYS = EncryptionKeys(
    keys_by_version={1: bytes(range(32))}, current_version=1
)


@pytest.mark.parametrize(
    ("getter", "state_name", "stored_value"),
    [
        pytest.param(
            get_leaked_password_checker,
            "leaked_password_checker",
            FakeLeakedPasswordChecker(),
            id="leaked_password_checker",
        ),
        pytest.param(
            get_storage_adapter,
            "storage_adapter",
            FakeStorageAdapter(),
            id="storage_adapter",
        ),
        pytest.param(
            get_background_task_sender,
            "background_task_sender",
            RecordedTaskSender(),
            id="background_task_sender",
        ),
        pytest.param(
            get_download_token_store,
            "download_token_store",
            InMemoryDownloadTokenStore(),
            id="download_token_store",
        ),
        pytest.param(
            get_identity_hash_key,
            "identity_hash_key",
            TEST_IDENTITY_HASH_KEY,
            id="identity_hash_key",
        ),
        pytest.param(
            get_encryption_keys,
            "encryption_keys",
            TEST_ENCRYPTION_KEYS,
            id="encryption_keys",
        ),
        pytest.param(
            get_letter_usage_limit,
            "letter_usage_limit",
            LetterUsageLimit(max_units=2, assumed_units_per_unclear_call=1),
            id="letter_usage_limit",
        ),
        pytest.param(
            get_identity_data_retention,
            "identity_data_retention",
            IdentityDataRetention(years_after_invoice=9, days_after_deletion=30),
            id="identity_data_retention",
        ),
    ],
)
def test_app_state_getter_returns_value_when_app_state_has_it(
    getter: Callable[[Request], object], state_name: str, stored_value: object
) -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    # Arrange
    application = FastAPI()
    setattr(application.state, state_name, stored_value)
    request = Request({"type": "http", "app": application})

    # Act
    returned_value = getter(request)

    # Assert
    assert returned_value is stored_value


@pytest.mark.parametrize(
    ("getter", "state_name", "stored_value", "expected_message"),
    [
        pytest.param(
            get_leaked_password_checker,
            "leaked_password_checker",
            None,
            "no leaked-password checker",
            id="checker_missing",
        ),
        pytest.param(
            get_leaked_password_checker,
            "leaked_password_checker",
            object(),
            "no leaked-password checker",
            id="checker_object",
        ),
        pytest.param(
            get_storage_adapter,
            "storage_adapter",
            None,
            "no storage adapter",
            id="storage_missing",
        ),
        pytest.param(
            get_storage_adapter,
            "storage_adapter",
            object(),
            "no storage adapter",
            id="storage_object",
        ),
        pytest.param(
            get_background_task_sender,
            "background_task_sender",
            None,
            "no background task sender",
            id="task_sender_missing",
        ),
        pytest.param(
            get_background_task_sender,
            "background_task_sender",
            object(),
            "no background task sender",
            id="task_sender_object",
        ),
        pytest.param(
            get_download_token_store,
            "download_token_store",
            None,
            "no download token store",
            id="token_store_missing",
        ),
        pytest.param(
            get_download_token_store,
            "download_token_store",
            object(),
            "no download token store",
            id="token_store_object",
        ),
        pytest.param(
            get_upload_places,
            "upload_places",
            None,
            "no upload places",
            id="upload_places_missing",
        ),
        pytest.param(
            get_identity_hash_key,
            "identity_hash_key",
            None,
            "no identity hash key",
            id="key_missing",
        ),
        pytest.param(
            get_identity_hash_key,
            "identity_hash_key",
            bytes([9]) * 32,
            "no identity hash key",
            id="key_plain_bytes",
        ),
        pytest.param(
            get_encryption_keys,
            "encryption_keys",
            None,
            "no encryption keys",
            id="keys_missing",
        ),
        pytest.param(
            get_encryption_keys,
            "encryption_keys",
            {1: bytes(range(32))},
            "no encryption keys",
            id="keys_plain_dictionary",
        ),
        pytest.param(
            get_letter_usage_limit,
            "letter_usage_limit",
            None,
            "no usage limit for letters",
            id="usage_limit_missing",
        ),
        pytest.param(
            get_identity_data_retention,
            "identity_data_retention",
            None,
            "no retention for identity data",
            id="retention_missing",
        ),
    ],
)
def test_app_state_getter_raises_runtime_error_when_value_is_wrong(
    getter: Callable[[Request], object],
    state_name: str,
    stored_value: object,
    expected_message: str,
) -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    # Arrange: an app that was not built with `create_app`, or one with a
    # value of the wrong type. A plain object has no `is_password_leaked`.
    application = FastAPI()
    if stored_value is not None:
        setattr(application.state, state_name, stored_value)
    request = Request({"type": "http", "app": application})

    # Act
    with pytest.raises(RuntimeError) as error_information:
        getter(request)

    # Assert
    assert expected_message in str(error_information.value)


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


def test_get_rate_limit_hash_key_returns_app_key_when_app_has_it() -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange: an invented key.
    application = FastAPI()
    rate_limit_hash_key = bytes(range(32))
    application.state.rate_limit_ip_hash_key = rate_limit_hash_key
    request = Request({"type": "http", "app": application})

    # Act
    returned_key = get_rate_limit_hash_key(request)

    # Assert
    assert returned_key is rate_limit_hash_key


@pytest.mark.parametrize(
    "stored_value",
    [None, "not bytes"],
    ids=["missing", "wrong_type"],
)
def test_get_rate_limit_hash_key_raises_runtime_error_when_app_has_none(
    stored_value: object,
) -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange: an app that was not built with `create_app`.
    application = FastAPI()
    if stored_value is not None:
        application.state.rate_limit_ip_hash_key = stored_value
    request = Request({"type": "http", "app": application})

    # Act
    with pytest.raises(RuntimeError) as error_information:
        get_rate_limit_hash_key(request)

    # Assert
    assert "no rate limit hash key" in str(error_information.value)


def test_get_case_reference_hash_key_returns_the_key_of_the_app() -> None:
    allure.dynamic.story("SECURITY §5.6")
    application = FastAPI()
    case_reference_hash_key = SecretBytes(bytes(range(32)))
    application.state.case_reference_hash_key = case_reference_hash_key

    returned_key = get_case_reference_hash_key(
        Request({"type": "http", "app": application})
    )

    assert returned_key is case_reference_hash_key


@pytest.mark.parametrize(
    "stored_value", [None, bytes(range(32))], ids=["missing", "key_that_can_be_printed"]
)
def test_get_case_reference_hash_key_fails_without_a_hidden_key(
    stored_value: object,
) -> None:
    allure.dynamic.story("SECURITY §5.6")
    application = FastAPI()
    if stored_value is not None:
        application.state.case_reference_hash_key = stored_value

    with pytest.raises(RuntimeError, match="no case reference hash key"):
        get_case_reference_hash_key(Request({"type": "http", "app": application}))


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
