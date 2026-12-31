"""Unit tests for reading the app settings in `app/core/config.py`."""

import base64
import json
import traceback
from collections.abc import Iterator
from pathlib import Path

import allure
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    load_pem_private_key,
)

from app.core.client_ip_address import RATE_LIMIT_IP_HASH_KEY_LENGTH_IN_BYTES
from app.core.config import (
    InvalidSettingsError,
    Settings,
    get_settings,
    load_settings,
)
from app.core.encryption import (
    CASE_REFERENCE_HASH_KEY_LENGTH_IN_BYTES,
    IDENTITY_HASH_KEY_LENGTH_IN_BYTES,
    KEY_LENGTH_IN_BYTES,
    REACTIVATION_CODE_HASH_KEY_LENGTH_IN_BYTES,
)
from app.core.identity_data_retention import IdentityDataRetention
from app.core.letter_usage_limit import LetterUsageLimit

# Allure groups the results by feature. Settings belong to no single feature.
pytestmark = [allure.feature("server")]

# The environment variables that these tests set and remove.
SETTING_NAMES = [
    "APP_ENV",
    "LOG_LEVEL",
    "FRONTEND_BASE_URL",
    "CORS_ALLOWED_ORIGINS",
    "MAX_UPLOAD_REQUEST_MB",
    "DATABASE_URL",
    "TEST_DATABASE_URL",
    "TEST_REDIS_URL",
    "RATE_LIMIT_PER_MINUTE_IP",
    "RATE_LIMIT_PER_MINUTE_USER",
    "RATE_LIMIT_AUTHENTICATION_PER_15_MINUTES_IP",
    "RATE_LIMIT_VERIFICATION_CODE_PER_15_MINUTES_EMAIL",
    "RATE_LIMIT_VERIFICATION_CODE_RESEND_PER_15_MINUTES_EMAIL",
    "RATE_LIMIT_PASSWORD_RESET_PER_15_MINUTES_EMAIL",
    "RATE_LIMIT_UPLOADS_PER_HOUR_USER",
    "RATE_LIMIT_CHAT_PER_MINUTE_USER",
    "RATE_LIMIT_EXPORTS_PER_DAY_USER",
    "RATE_LIMIT_MCP_PER_MINUTE_TOKEN",
    "RATE_LIMIT_MCP_PER_DAY_TOKEN",
    "TRUSTED_PROXY_COUNT",
    "LLM_PROVIDER",
    "LLM_MODEL_VISION",
    "LLM_MODEL_TEXT",
    "LLM_FALLBACK_PROVIDER",
    "LLM_FALLBACK_MODEL_VISION",
    "LLM_FALLBACK_MODEL_TEXT",
    "EMBEDDING_MODEL",
    "EMBEDDING_LOCATION",
    "LLM_TIMEOUT_SECONDS",
    "LLM_MAX_TOOL_ROUNDS",
    "GOOGLE_CLOUD_PROJECT",
    "GOOGLE_CLOUD_LOCATION",
    "GOOGLE_CLOUD_CREDENTIALS_JSON",
    "CRAWLER_USER_AGENT",
    "CRAWLER_TIMEOUT_SECONDS",
    "CHUNK_TARGET_TOKENS",
    "CHUNK_MAX_TOKENS",
    "CHUNK_OVERLAP_TOKENS",
    "RETRIEVAL_TOP_K",
    "RETRIEVAL_CANDIDATES_PER_METHOD",
    "RRF_K",
    "RETRIEVAL_MIN_SIMILARITY",
    "TOOL_SEARCH_RESULTS_LIMIT",
    "PROMPT_VERSION_LETTER_READING",
    "PROMPT_VERSION_TRANSLATION",
    "PROMPT_VERSION_AUTHORITY_RECOGNITION",
    "PROMPT_VERSION_EXPLANATION",
    "PROMPT_VERSION_REPLY_PREVIEW",
    "PROMPT_VERSION_REPLY_CHAT_ANSWER",
    "PROMPT_VERSION_EXPLANATION_CHAT",
    "PROMPT_VERSION_GERMAN_LETTER",
    "PROMPT_VERSION_MCP_EXPLAIN_OFFICIAL_TOPIC",
    "REPLY_CHAT_HISTORY_MESSAGES",
    "LETTER_USAGE_LIMIT_UNITS",
    "LETTER_USAGE_ASSUMED_UNITS_PER_UNCLEAR_CALL",
]

# Every setting with the version of a prompt file (RAG §7.1).
PROMPT_VERSION_SETTINGS = [
    name for name in SETTING_NAMES if name.startswith("PROMPT_VERSION_")
]

# An invented address for the required FRONTEND_BASE_URL.
EXAMPLE_FRONTEND_BASE_URL = "https://app.example.test"

# An invented connection string for the required DATABASE_URL. Its password
# lets the tests check that a value is never shown.
EXAMPLE_DATABASE_URL = (
    "postgresql://example_user:example_password"
    "@database.example.test:5432/example_database"
)

# The rule the encryption setting tests check (RULES §10.3, MEMORY D-119).
ENCRYPTION_SETTINGS_STORY = "ARCHITECTURE §11"

# Invented keys for the encryption settings (MEMORY D-121). The base64 text
# is made here from known bytes, so no key is typed by hand.
EXAMPLE_ENCRYPTION_KEY = bytes([1]) * KEY_LENGTH_IN_BYTES
OTHER_EXAMPLE_ENCRYPTION_KEY = bytes([2]) * KEY_LENGTH_IN_BYTES
EXAMPLE_ENCRYPTION_KEY_TEXT = base64.b64encode(EXAMPLE_ENCRYPTION_KEY).decode()
OTHER_EXAMPLE_ENCRYPTION_KEY_TEXT = base64.b64encode(
    OTHER_EXAMPLE_ENCRYPTION_KEY
).decode()
SHORT_ENCRYPTION_KEY_TEXT = base64.b64encode(bytes(16)).decode()

# The rule the "own key" test checks (SECURITY §5.4, MEMORY D-124).
IDENTITY_HASH_KEY_STORY = "SECURITY §5.4"

# An invented identity hash key (MEMORY D-124). Its bytes differ from both
# example encryption keys and from the key in `tests/conftest.py`.
EXAMPLE_IDENTITY_HASH_KEY = bytes([3]) * IDENTITY_HASH_KEY_LENGTH_IN_BYTES
EXAMPLE_IDENTITY_HASH_KEY_TEXT = base64.b64encode(EXAMPLE_IDENTITY_HASH_KEY).decode()

# The rule the Supabase setting tests check (token verification).
SUPABASE_SETTINGS_STORY = "SECURITY §4.3"

# The rule the Supabase API key tests check (secrets, MEMORY D-052).
SUPABASE_API_KEY_STORY = "SECURITY §13"

# Invented keys with the right prefix, and an invented key in the form of a
# legacy key (a JWT). Each test puts one of them in the wrong variable.
EXAMPLE_SUPABASE_SECRET_KEY = "sb_secret_invented_example_key"  # noqa: S105  (invented)
EXAMPLE_SUPABASE_PUBLISHABLE_KEY = "sb_publishable_invented_example_key"
EXAMPLE_LEGACY_SUPABASE_KEY = "eyJhbGciOiJIUzI1NiJ9.invented.legacy"

# The rule the Redis setting tests check (the settings table).
REDIS_SETTINGS_STORY = "ARCHITECTURE §11"

# An invented Redis password. It lets the tests check that a value is never
# shown.
EXAMPLE_REDIS_PASSWORD = "example_redis_password"  # noqa: S105  (invented)

# The two Redis settings of the Celery tasks. Like `REDIS_URL`, they come from
# `tests/conftest.py` unless a test sets or removes them.
TASK_REDIS_URL_SETTING_NAMES = ["TASK_QUEUE_REDIS_URL", "TASK_RESULT_REDIS_URL"]

# The rule the rate limit setting tests check (SECURITY §11, MEMORY D-181).
RATE_LIMIT_SETTINGS_STORY = "SECURITY §11"

# The nine settings with a number of requests. Each must be larger than 0.
RATE_LIMIT_COUNT_SETTING_NAMES = [
    "RATE_LIMIT_PER_MINUTE_IP",
    "RATE_LIMIT_PER_MINUTE_USER",
    "RATE_LIMIT_AUTHENTICATION_PER_15_MINUTES_IP",
    "RATE_LIMIT_VERIFICATION_CODE_PER_15_MINUTES_EMAIL",
    "RATE_LIMIT_VERIFICATION_CODE_RESEND_PER_15_MINUTES_EMAIL",
    "RATE_LIMIT_PASSWORD_RESET_PER_15_MINUTES_EMAIL",
    "RATE_LIMIT_UPLOADS_PER_HOUR_USER",
    "RATE_LIMIT_CHAT_PER_MINUTE_USER",
    "RATE_LIMIT_EXPORTS_PER_DAY_USER",
    "RATE_LIMIT_MCP_PER_MINUTE_TOKEN",
    "RATE_LIMIT_MCP_PER_DAY_TOKEN",
]

# An invented rate limit IP hash key. Its bytes differ from the example keys
# above and from the key in `tests/conftest.py`.
EXAMPLE_RATE_LIMIT_IP_HASH_KEY = bytes([4]) * RATE_LIMIT_IP_HASH_KEY_LENGTH_IN_BYTES
EXAMPLE_RATE_LIMIT_IP_HASH_KEY_TEXT = base64.b64encode(
    EXAMPLE_RATE_LIMIT_IP_HASH_KEY
).decode()

# The rule for the address of the malware scanner.
MALWARE_SCANNER_SETTINGS_STORY = "ARCHITECTURE §11"

# The rule for the settings of the crawler.
CRAWLER_SETTINGS_STORY = "ARCHITECTURE §11"

# The rule for the sizes of the chunks.
CHUNK_SETTINGS_STORY = "RAG §5.2"

# The story in the Allure report for the settings of the search.
RETRIEVAL_SETTINGS_STORY = "RAG §6.1"

# The rule for the settings of the AI model.
LLM_SETTINGS_STORY = "ARCHITECTURE §11"

# The rules for the place of the processing and for the credentials.
LLM_LOCATION_STORY = "SECURITY §9.2"
# Text models and embedding model run in different places.
LOCATION_SETTING_NAMES = ("GOOGLE_CLOUD_LOCATION", "EMBEDDING_LOCATION")
GOOGLE_CLOUD_CREDENTIALS_STORY = "SECURITY §13"

# A part of every invented Google Cloud value. No error may ever show it.
INVENTED_VALUE_MARKER = "invented-marker"

# REACTIVATION_CODE_HASH_KEY: an invented key, different from every other
# example key (MEMORY D-196).
REACTIVATION_CODE_HASH_KEY_STORY = "SECURITY §5.5"
EXAMPLE_REACTIVATION_CODE_HASH_KEY = (
    bytes([5]) * REACTIVATION_CODE_HASH_KEY_LENGTH_IN_BYTES
)
EXAMPLE_REACTIVATION_CODE_HASH_KEY_TEXT = base64.b64encode(
    EXAMPLE_REACTIVATION_CODE_HASH_KEY
).decode()

# CASE_REFERENCE_HASH_KEY: an invented key, different from every other example
# key (MEMORY D-382).
CASE_REFERENCE_HASH_KEY_STORY = "SECURITY §5.6"
EXAMPLE_CASE_REFERENCE_HASH_KEY = bytes([6]) * CASE_REFERENCE_HASH_KEY_LENGTH_IN_BYTES
EXAMPLE_CASE_REFERENCE_HASH_KEY_TEXT = base64.b64encode(
    EXAMPLE_CASE_REFERENCE_HASH_KEY
).decode()


@pytest.fixture(autouse=True)
def clean_settings_environment(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Remove our settings from the environment and empty the settings cache.

    So the computer's own environment cannot change the test results.

    Args:
        monkeypatch: Changes the environment only for one test.

    Yields:
        Nothing. The test runs between the setup and the clean-up.
    """
    # Remove the real values of this computer. Each test sets only what it needs.
    for setting_name in SETTING_NAMES:
        monkeypatch.delenv(setting_name, raising=False)

    # `get_settings` keeps its first result. Empty the cache before and after
    # the test, so no test sees settings that another test has read.
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _set_other_required_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    # The required settings that are not about keys. The encryption
    # settings, the identity hash key and the Supabase settings come from
    # `tests/conftest.py`, unless a test sets or removes them itself.
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("DATABASE_URL", EXAMPLE_DATABASE_URL)


def _set_redis_settings(
    monkeypatch: pytest.MonkeyPatch,
    redis_url: str | None = None,
    test_redis_url: str | None = None,
) -> None:
    # `REDIS_URL` comes from `tests/conftest.py` (an address that never
    # connects) unless a test gives its own. `TEST_REDIS_URL` is removed by the
    # fixture above, so only a test that gives one has it.
    _set_other_required_settings(monkeypatch)
    if redis_url is not None:
        monkeypatch.setenv("REDIS_URL", redis_url)
    if test_redis_url is not None:
        monkeypatch.setenv("TEST_REDIS_URL", test_redis_url)


def test_load_settings_returns_values_when_environment_is_valid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("DATABASE_URL", EXAMPLE_DATABASE_URL)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.app_env == "production"
    assert settings.log_level == "WARNING"
    assert str(settings.frontend_base_url) == f"{EXAMPLE_FRONTEND_BASE_URL}/"


def test_load_settings_uses_info_log_level_when_log_level_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("DATABASE_URL", EXAMPLE_DATABASE_URL)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.log_level == "INFO"


def test_load_settings_uses_info_log_level_when_log_level_is_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("LOG_LEVEL", "")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("DATABASE_URL", EXAMPLE_DATABASE_URL)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.log_level == "INFO"


def test_load_settings_raises_invalid_settings_error_when_app_env_is_missing() -> None:
    # Arrange: the fixture has removed APP_ENV.

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert "APP_ENV" in str(error_information.value)
    assert "required" in str(error_information.value)


def test_load_settings_raises_invalid_settings_error_when_app_env_is_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    monkeypatch.setenv("APP_ENV", "")

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert "APP_ENV" in str(error_information.value)


def test_load_settings_raises_invalid_settings_error_when_app_env_is_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    monkeypatch.setenv("APP_ENV", "staging")

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert "APP_ENV" in str(error_information.value)


def test_load_settings_hides_value_in_error_message_when_value_is_invalid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange: this stands for a secret value that must never be shown.
    value_to_hide = "do-not-show-this-value"
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("LOG_LEVEL", value_to_hide)
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: neither our message nor the chained Pydantic error shows the value.
    assert "LOG_LEVEL" in str(error_information.value)
    assert value_to_hide not in str(error_information.value)
    assert value_to_hide not in str(error_information.value.__cause__)


def test_load_settings_reads_values_when_environment_file_exists(
    tmp_path: Path,
) -> None:
    # Arrange
    environment_file = tmp_path / ".env"
    environment_file.write_text(
        "APP_ENV=test\nLOG_LEVEL=DEBUG\n"
        f"FRONTEND_BASE_URL={EXAMPLE_FRONTEND_BASE_URL}\n"
        f"CORS_ALLOWED_ORIGINS={EXAMPLE_FRONTEND_BASE_URL}\n"
        f"DATABASE_URL={EXAMPLE_DATABASE_URL}\n",
        encoding="utf-8",
    )

    # Act
    settings = load_settings(environment_file=environment_file)

    # Assert
    assert settings.app_env == "test"
    assert settings.log_level == "DEBUG"


def test_load_settings_prefers_environment_variable_when_file_has_same_setting(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # Arrange
    environment_file = tmp_path / ".env"
    environment_file.write_text("APP_ENV=test\n", encoding="utf-8")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("DATABASE_URL", EXAMPLE_DATABASE_URL)

    # Act
    settings = load_settings(environment_file=environment_file)

    # Assert
    assert settings.app_env == "production"


def test_get_settings_returns_same_object_when_called_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange: set all values, so a local `.env` file cannot change the result.
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("DATABASE_URL", EXAMPLE_DATABASE_URL)

    # Act
    first_settings = get_settings()
    second_settings = get_settings()

    # Assert
    assert first_settings is second_settings
    assert first_settings.app_env == "test"


def test_load_settings_raises_invalid_settings_error_when_frontend_url_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange: the fixture has removed FRONTEND_BASE_URL.
    monkeypatch.setenv("APP_ENV", "development")

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert "FRONTEND_BASE_URL" in str(error_information.value)
    assert "required" in str(error_information.value)


def test_load_settings_raises_invalid_settings_error_when_frontend_url_is_not_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FRONTEND_BASE_URL", "not a url")

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert "FRONTEND_BASE_URL" in str(error_information.value)


def test_load_settings_splits_cors_origins_when_value_has_commas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange: spaces and an empty entry, as a person might type it.
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv(
        "CORS_ALLOWED_ORIGINS", " http://localhost:3000 , https://app.example.test,"
    )
    monkeypatch.setenv("DATABASE_URL", EXAMPLE_DATABASE_URL)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.cors_allowed_origins == (
        "http://localhost:3000",
        "https://app.example.test",
    )


def test_load_settings_uses_30_mb_upload_limit_when_limit_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("DATABASE_URL", EXAMPLE_DATABASE_URL)

    # Act
    settings = load_settings(environment_file=None)

    # Assert: the value of API_DESIGN §1.8.
    assert settings.max_upload_request_mb == 30


def test_load_settings_reads_upload_limit_when_limit_is_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("MAX_UPLOAD_REQUEST_MB", "5")
    monkeypatch.setenv("DATABASE_URL", EXAMPLE_DATABASE_URL)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.max_upload_request_mb == 5


@pytest.mark.parametrize("wrong_limit", ["0", "-1", "thirty"])
def test_load_settings_raises_invalid_settings_error_when_upload_limit_is_wrong(
    monkeypatch: pytest.MonkeyPatch, wrong_limit: str
) -> None:
    # Arrange
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("MAX_UPLOAD_REQUEST_MB", wrong_limit)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert "MAX_UPLOAD_REQUEST_MB" in str(error_information.value)


def test_settings_keeps_cors_origins_when_value_is_already_list() -> None:
    # Arrange and act: code that builds the settings directly, not from text.
    settings = Settings(
        app_env="test",
        frontend_base_url=EXAMPLE_FRONTEND_BASE_URL,
        cors_allowed_origins=["http://localhost:3000"],
        database_url=EXAMPLE_DATABASE_URL,
    )

    # Assert
    assert settings.cors_allowed_origins == ("http://localhost:3000",)


def test_load_settings_raises_invalid_settings_error_when_cors_origins_are_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange: the fixture has removed CORS_ALLOWED_ORIGINS.
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert "CORS_ALLOWED_ORIGINS" in str(error_information.value)
    assert "required" in str(error_information.value)


@pytest.mark.parametrize(
    "wrong_origins",
    [
        " , ",
        "*",
        "https://*.example.test",
        "https://app.example.test/",
        "https://app.example.test/path",
        "app.example.test",
        "ftp://app.example.test",
        "https://user@app.example.test",
        "http://localhost:3000,https://app.example.test?x=1",
    ],
)
def test_load_settings_raises_invalid_settings_error_when_cors_origin_is_wrong(
    monkeypatch: pytest.MonkeyPatch, wrong_origins: str
) -> None:
    # Arrange
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", wrong_origins)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the value.
    assert "CORS_ALLOWED_ORIGINS" in str(error_information.value)
    assert "app.example.test" not in str(error_information.value)


def test_load_settings_hides_database_urls_when_settings_are_printed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("DATABASE_URL", EXAMPLE_DATABASE_URL)
    monkeypatch.setenv("TEST_DATABASE_URL", EXAMPLE_DATABASE_URL)

    # Act
    settings = load_settings(environment_file=None)

    # Assert: the values are kept, but printing never shows the password.
    assert settings.database_url.get_secret_value() == EXAMPLE_DATABASE_URL
    assert settings.test_database_url is not None
    assert settings.test_database_url.get_secret_value() == EXAMPLE_DATABASE_URL
    assert "example_password" not in repr(settings)


def test_load_settings_leaves_test_database_url_empty_when_it_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("DATABASE_URL", EXAMPLE_DATABASE_URL)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.test_database_url is None


def test_load_settings_raises_invalid_settings_error_when_database_url_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange: the fixture has removed DATABASE_URL.
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert "DATABASE_URL" in str(error_information.value)
    assert "required" in str(error_information.value)


@pytest.mark.parametrize("setting_name", ["DATABASE_URL", "TEST_DATABASE_URL"])
@pytest.mark.parametrize(
    "wrong_database_url",
    [
        "postgres://example_user:example_password@database.example.test/db",
        "postgresql+asyncpg://example_user:example_password@database.example.test/db",
        "postgresql://example_user:example_password@database.example.test",
        "postgresql://example_user:example_password@database.example.test/",
        "postgresql:///db?password=example_password",
        "example_password",
    ],
)
def test_load_settings_raises_invalid_settings_error_when_database_url_is_wrong(
    monkeypatch: pytest.MonkeyPatch, setting_name: str, wrong_database_url: str
) -> None:
    # Arrange: a valid DATABASE_URL first, then one setting gets the wrong value.
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("DATABASE_URL", EXAMPLE_DATABASE_URL)
    monkeypatch.setenv(setting_name, wrong_database_url)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the password.
    assert setting_name in str(error_information.value)
    assert "example_password" not in str(error_information.value)
    assert "example_password" not in str(error_information.value.__cause__)


def test_load_settings_reads_encryption_keys_when_two_versions_are_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(ENCRYPTION_SETTINGS_STORY)

    # Arrange: spaces around entries and a last comma are allowed.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(
        "ENCRYPTION_KEYS",
        f" 1:{EXAMPLE_ENCRYPTION_KEY_TEXT} , 2:{OTHER_EXAMPLE_ENCRYPTION_KEY_TEXT} ,",
    )
    monkeypatch.setenv("ENCRYPTION_KEY_CURRENT_VERSION", "2")

    # Act
    settings = load_settings(environment_file=None)

    # Assert: the keys are decoded from base64 and kept by version.
    keys_by_version = {
        version: key.get_secret_value()
        for version, key in settings.encryption_keys.items()
    }
    assert keys_by_version == {
        1: EXAMPLE_ENCRYPTION_KEY,
        2: OTHER_EXAMPLE_ENCRYPTION_KEY,
    }
    assert settings.encryption_key_current_version == 2


def test_load_settings_hides_encryption_keys_when_settings_are_printed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(ENCRYPTION_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("ENCRYPTION_KEYS", f"1:{EXAMPLE_ENCRYPTION_KEY_TEXT}")
    monkeypatch.setenv("ENCRYPTION_KEY_CURRENT_VERSION", "1")

    # Act
    printed_settings = repr(load_settings(environment_file=None))

    # Assert: neither the base64 text nor the raw bytes are shown.
    assert EXAMPLE_ENCRYPTION_KEY_TEXT not in printed_settings
    assert repr(EXAMPLE_ENCRYPTION_KEY) not in printed_settings
    assert "**********" in printed_settings


@pytest.mark.parametrize(
    "missing_setting_name",
    ["ENCRYPTION_KEYS", "ENCRYPTION_KEY_CURRENT_VERSION"],
)
def test_load_settings_raises_invalid_settings_error_when_encryption_setting_is_missing(
    monkeypatch: pytest.MonkeyPatch,
    missing_setting_name: str,
) -> None:
    allure.dynamic.story(ENCRYPTION_SETTINGS_STORY)

    # Arrange: both settings are required (MEMORY D-121).
    _set_other_required_settings(monkeypatch)
    monkeypatch.delenv(missing_setting_name)

    # Act and assert
    with pytest.raises(InvalidSettingsError, match=missing_setting_name):
        load_settings(environment_file=None)


@pytest.mark.parametrize(
    ("encryption_keys_value", "expected_reason"),
    [
        (EXAMPLE_ENCRYPTION_KEY_TEXT, "each entry must look like"),
        (f"one:{EXAMPLE_ENCRYPTION_KEY_TEXT}", "each entry must look like"),
        (f"²:{EXAMPLE_ENCRYPTION_KEY_TEXT}", "each entry must look like"),
        (
            f"1:{EXAMPLE_ENCRYPTION_KEY_TEXT},1:{OTHER_EXAMPLE_ENCRYPTION_KEY_TEXT}",
            "only once",
        ),
        ("1:not-base64!", "valid base64"),
        (f"1:{SHORT_ENCRYPTION_KEY_TEXT}", "32 bytes"),
        (f"0:{EXAMPLE_ENCRYPTION_KEY_TEXT}", "from 1 to 255"),
        (f"256:{EXAMPLE_ENCRYPTION_KEY_TEXT}", "from 1 to 255"),
        (",", "at least one key"),
    ],
    ids=[
        "no_version",
        "version_not_a_number",
        "version_not_ascii_digit",
        "version_twice",
        "key_not_base64",
        "key_too_short",
        "version_zero",
        "version_too_large",
        "no_entry",
    ],
)
def test_load_settings_raises_invalid_settings_error_when_encryption_keys_are_wrong(
    monkeypatch: pytest.MonkeyPatch,
    encryption_keys_value: str,
    expected_reason: str,
) -> None:
    allure.dynamic.story(ENCRYPTION_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("ENCRYPTION_KEYS", encryption_keys_value)
    monkeypatch.setenv("ENCRYPTION_KEY_CURRENT_VERSION", "1")

    # Act
    with pytest.raises(
        InvalidSettingsError, match=expected_reason
    ) as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows a key.
    # Pydantic's own error is kept as the cause, so it is checked too.
    message = str(error_information.value)
    cause_message = str(error_information.value.__cause__)
    assert "ENCRYPTION_KEYS" in message
    assert EXAMPLE_ENCRYPTION_KEY_TEXT not in message
    assert OTHER_EXAMPLE_ENCRYPTION_KEY_TEXT not in message
    assert EXAMPLE_ENCRYPTION_KEY_TEXT not in cause_message
    assert OTHER_EXAMPLE_ENCRYPTION_KEY_TEXT not in cause_message


@pytest.mark.parametrize(
    "current_version_value",
    ["2", "latest"],
    ids=["version_without_key", "not_a_number"],
)
def test_load_settings_raises_invalid_settings_error_when_current_version_is_wrong(
    monkeypatch: pytest.MonkeyPatch,
    current_version_value: str,
) -> None:
    allure.dynamic.story(ENCRYPTION_SETTINGS_STORY)

    # Arrange: only version 1 has a key.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("ENCRYPTION_KEYS", f"1:{EXAMPLE_ENCRYPTION_KEY_TEXT}")
    monkeypatch.setenv("ENCRYPTION_KEY_CURRENT_VERSION", current_version_value)

    # Act and assert
    with pytest.raises(InvalidSettingsError, match="ENCRYPTION_KEY_CURRENT_VERSION"):
        load_settings(environment_file=None)


def test_settings_keeps_encryption_keys_when_value_is_already_dict() -> None:
    allure.dynamic.story(ENCRYPTION_SETTINGS_STORY)

    # Arrange and act: code that builds the settings directly, not from text.
    settings = Settings(
        app_env="test",
        frontend_base_url=EXAMPLE_FRONTEND_BASE_URL,
        cors_allowed_origins=["http://localhost:3000"],
        database_url=EXAMPLE_DATABASE_URL,
        encryption_keys={1: EXAMPLE_ENCRYPTION_KEY},
        encryption_key_current_version=1,
    )

    # Assert
    assert settings.encryption_keys[1].get_secret_value() == EXAMPLE_ENCRYPTION_KEY


def test_load_settings_reads_identity_hash_key_when_base64_key_is_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(ENCRYPTION_SETTINGS_STORY)

    # Arrange: spaces around the text are allowed.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("IDENTITY_HASH_KEY", f" {EXAMPLE_IDENTITY_HASH_KEY_TEXT} ")

    # Act
    settings = load_settings(environment_file=None)

    # Assert: the key is decoded from base64.
    assert settings.identity_hash_key.get_secret_value() == EXAMPLE_IDENTITY_HASH_KEY


def test_load_settings_hides_identity_hash_key_when_settings_are_printed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(ENCRYPTION_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("IDENTITY_HASH_KEY", EXAMPLE_IDENTITY_HASH_KEY_TEXT)

    # Act
    printed_settings = repr(load_settings(environment_file=None))

    # Assert: neither the base64 text nor the raw bytes are shown.
    assert EXAMPLE_IDENTITY_HASH_KEY_TEXT not in printed_settings
    assert repr(EXAMPLE_IDENTITY_HASH_KEY) not in printed_settings


@pytest.mark.parametrize("missing_kind", ["removed", "empty"])
def test_load_settings_raises_invalid_settings_error_when_identity_hash_key_is_missing(
    monkeypatch: pytest.MonkeyPatch,
    missing_kind: str,
) -> None:
    allure.dynamic.story(ENCRYPTION_SETTINGS_STORY)

    # Arrange: the key is required (MEMORY D-124). An empty value counts as
    # missing, like in a copied `.env.example`.
    _set_other_required_settings(monkeypatch)
    if missing_kind == "removed":
        monkeypatch.delenv("IDENTITY_HASH_KEY")
    else:
        monkeypatch.setenv("IDENTITY_HASH_KEY", "")

    # Act and assert
    with pytest.raises(InvalidSettingsError, match="IDENTITY_HASH_KEY"):
        load_settings(environment_file=None)


@pytest.mark.parametrize(
    ("identity_hash_key_value", "expected_reason"),
    [
        ("not-base64!", "valid base64"),
        (base64.b64encode(bytes(31)).decode(), "32 bytes"),
        (base64.b64encode(bytes(33)).decode(), "32 bytes"),
    ],
    ids=["not_base64", "one_byte_too_short", "one_byte_too_long"],
)
def test_load_settings_raises_invalid_settings_error_when_identity_hash_key_is_wrong(
    monkeypatch: pytest.MonkeyPatch,
    identity_hash_key_value: str,
    expected_reason: str,
) -> None:
    allure.dynamic.story(ENCRYPTION_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("IDENTITY_HASH_KEY", identity_hash_key_value)

    # Act
    with pytest.raises(
        InvalidSettingsError, match=expected_reason
    ) as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the key.
    message = str(error_information.value)
    cause_message = str(error_information.value.__cause__)
    assert "IDENTITY_HASH_KEY" in message
    assert identity_hash_key_value not in message
    assert identity_hash_key_value not in cause_message


@pytest.mark.parametrize(
    "equal_encryption_key_text",
    [OTHER_EXAMPLE_ENCRYPTION_KEY_TEXT, EXAMPLE_ENCRYPTION_KEY_TEXT],
    ids=["current_version", "old_version"],
)
def test_load_settings_raises_error_when_identity_hash_key_equals_encryption_key(
    monkeypatch: pytest.MonkeyPatch,
    equal_encryption_key_text: str,
) -> None:
    allure.dynamic.story(IDENTITY_HASH_KEY_STORY)

    # Arrange: version 2 is current, version 1 is old. Both must be checked,
    # because an old key can still decrypt data.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(
        "ENCRYPTION_KEYS",
        f"1:{EXAMPLE_ENCRYPTION_KEY_TEXT},2:{OTHER_EXAMPLE_ENCRYPTION_KEY_TEXT}",
    )
    monkeypatch.setenv("ENCRYPTION_KEY_CURRENT_VERSION", "2")
    monkeypatch.setenv("IDENTITY_HASH_KEY", equal_encryption_key_text)

    # Act
    with pytest.raises(
        InvalidSettingsError, match="must not be equal"
    ) as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the key.
    message = str(error_information.value)
    assert "IDENTITY_HASH_KEY" in message
    assert equal_encryption_key_text not in message


def test_load_settings_reports_only_encryption_keys_when_both_settings_are_wrong(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(IDENTITY_HASH_KEY_STORY)

    # Arrange: wrong encryption keys, but a valid identity hash key.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("ENCRYPTION_KEYS", "1:not-base64!")
    monkeypatch.setenv("IDENTITY_HASH_KEY", EXAMPLE_IDENTITY_HASH_KEY_TEXT)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: the "own key" check is skipped, so only the real problem is
    # named. One clear error is enough.
    message = str(error_information.value)
    assert "ENCRYPTION_KEYS" in message
    assert "IDENTITY_HASH_KEY" not in message


def test_settings_keeps_identity_hash_key_when_value_is_already_bytes() -> None:
    allure.dynamic.story(ENCRYPTION_SETTINGS_STORY)

    # Arrange and act: code that builds the settings directly, not from text.
    settings = Settings(
        app_env="test",
        frontend_base_url=EXAMPLE_FRONTEND_BASE_URL,
        cors_allowed_origins=["http://localhost:3000"],
        database_url=EXAMPLE_DATABASE_URL,
        encryption_keys={1: EXAMPLE_ENCRYPTION_KEY},
        encryption_key_current_version=1,
        identity_hash_key=EXAMPLE_IDENTITY_HASH_KEY,
    )

    # Assert
    assert settings.identity_hash_key.get_secret_value() == EXAMPLE_IDENTITY_HASH_KEY


def test_load_settings_reads_supabase_settings_when_values_are_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(SUPABASE_SETTINGS_STORY)

    # Arrange: the local values (T-071, MEMORY K-39).
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:54321")
    monkeypatch.setenv("SUPABASE_JWT_ISSUER", "http://127.0.0.1:54321/auth/v1")

    # Act
    settings = load_settings(environment_file=None)

    # Assert: Pydantic adds "/" to a URL without a path; the issuer stays
    # exactly as given, because it is compared exactly with the token.
    assert str(settings.supabase_url) == "http://127.0.0.1:54321/"
    assert settings.supabase_jwt_issuer == "http://127.0.0.1:54321/auth/v1"


@pytest.mark.parametrize("setting_name", ["SUPABASE_URL", "SUPABASE_JWT_ISSUER"])
@pytest.mark.parametrize("missing_kind", ["removed", "empty"])
def test_load_settings_raises_invalid_settings_error_when_supabase_setting_is_missing(
    monkeypatch: pytest.MonkeyPatch,
    setting_name: str,
    missing_kind: str,
) -> None:
    allure.dynamic.story(SUPABASE_SETTINGS_STORY)

    # Arrange: both are required. An empty value counts as missing.
    _set_other_required_settings(monkeypatch)
    if missing_kind == "removed":
        monkeypatch.delenv(setting_name)
    else:
        monkeypatch.setenv(setting_name, "")

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: only this setting is named.
    message = str(error_information.value)
    assert f"{setting_name} (Field required)" in message
    assert message.count("(") == 2


@pytest.mark.parametrize(
    "wrong_supabase_url",
    [
        "not a url",
        "ftp://supabase.example.test",
        "https://supabase.example.test/auth/v1",
        "https://user@supabase.example.test",
        "https://user:password@supabase.example.test",
        "https://supabase.example.test?x=1",
        "https://supabase.example.test#x",
        "http://127.0.0.1:abc",
    ],
    ids=[
        "not_url",
        "not_http",
        "with_path",
        "with_user",
        "with_password",
        "with_query",
        "with_fragment",
        "port_not_number",
    ],
)
def test_load_settings_raises_invalid_settings_error_when_supabase_url_is_wrong(
    monkeypatch: pytest.MonkeyPatch, wrong_supabase_url: str
) -> None:
    allure.dynamic.story(SUPABASE_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", wrong_supabase_url)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the value.
    message = str(error_information.value)
    assert "SUPABASE_URL" in message
    assert "SUPABASE_JWT_ISSUER" not in message
    assert wrong_supabase_url not in message


@pytest.mark.parametrize(
    "wrong_issuer",
    [
        "https://supabase.example.test",
        "https://supabase.example.test/",
        "https://supabase.example.test/auth",
        "https://supabase.example.test/auth/v1/",
        "ftp://supabase.example.test/auth/v1",
        "supabase.example.test/auth/v1",
        "https:///auth/v1",
        "https://user@supabase.example.test/auth/v1",
        "https://supabase.example.test/auth/v1?",
        "https://supabase.example.test/auth/v1#",
        " https://supabase.example.test/auth/v1",
        "https://supabase.example.test/auth/v1 ",
        "http://127.0.0.1:abc/auth/v1",
        "http://127.0.0.1:65536/auth/v1",
        "http://127.0.0.1:0/auth/v1",
        "http://127.0.0.1:/auth/v1",
    ],
    ids=[
        "no_path",
        "root_path",
        "short_path",
        "trailing_slash",
        "not_http",
        "no_scheme",
        "no_host",
        "with_user",
        "with_query_mark",
        "with_fragment_mark",
        "leading_space",
        "trailing_space",
        "port_not_number",
        "port_too_large",
        "port_zero",
        "port_empty",
    ],
)
def test_load_settings_raises_invalid_settings_error_when_supabase_issuer_is_wrong(
    monkeypatch: pytest.MonkeyPatch, wrong_issuer: str
) -> None:
    allure.dynamic.story(SUPABASE_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("SUPABASE_JWT_ISSUER", wrong_issuer)

    # Act
    with pytest.raises(
        InvalidSettingsError, match="must look like https://host/auth/v1"
    ) as error_information:
        load_settings(environment_file=None)

    # Assert: the message names only this setting, never the value.
    message = str(error_information.value)
    assert "SUPABASE_JWT_ISSUER" in message
    assert "SUPABASE_URL" not in message
    assert wrong_issuer.strip() not in message


@pytest.mark.parametrize(
    "wrong_secret_key",
    [EXAMPLE_SUPABASE_PUBLISHABLE_KEY, EXAMPLE_LEGACY_SUPABASE_KEY],
    ids=["publishable_key", "legacy_key"],
)
def test_supabase_secret_key_needs_sb_secret_prefix(
    monkeypatch: pytest.MonkeyPatch, wrong_secret_key: str
) -> None:
    allure.dynamic.story(SUPABASE_API_KEY_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("SUPABASE_SECRET_KEY", wrong_secret_key)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: only this setting is named, and the key is never shown.
    message = str(error_information.value)
    assert "SUPABASE_SECRET_KEY (Value error, must start with sb_secret_)" in message
    assert "SUPABASE_PUBLISHABLE_KEY" not in message
    assert wrong_secret_key not in message


@pytest.mark.parametrize(
    "wrong_publishable_key",
    [EXAMPLE_SUPABASE_SECRET_KEY, EXAMPLE_LEGACY_SUPABASE_KEY],
    ids=["secret_key", "legacy_key"],
)
def test_supabase_publishable_key_needs_sb_publishable_prefix(
    monkeypatch: pytest.MonkeyPatch, wrong_publishable_key: str
) -> None:
    allure.dynamic.story(SUPABASE_API_KEY_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", wrong_publishable_key)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: only this setting is named, and the key is never shown.
    message = str(error_information.value)
    assert (
        "SUPABASE_PUBLISHABLE_KEY (Value error, must start with sb_publishable_)"
        in message
    )
    assert "SUPABASE_SECRET_KEY" not in message
    assert wrong_publishable_key not in message


@pytest.mark.parametrize(
    "setting_name", ["SUPABASE_SECRET_KEY", "SUPABASE_PUBLISHABLE_KEY"]
)
def test_supabase_keys_are_required(
    monkeypatch: pytest.MonkeyPatch, setting_name: str
) -> None:
    allure.dynamic.story(SUPABASE_API_KEY_STORY)

    # Arrange: `tests/conftest.py` set both keys; this test removes one.
    _set_other_required_settings(monkeypatch)
    monkeypatch.delenv(setting_name)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: only this setting is named.
    message = str(error_information.value)
    assert f"{setting_name} (Field required)" in message
    assert message.count("(") == 2


def test_load_settings_raises_error_when_redis_url_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange
    _set_redis_settings(monkeypatch)
    monkeypatch.delenv("REDIS_URL")

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert "REDIS_URL" in str(error_information.value)
    assert "required" in str(error_information.value)


@pytest.mark.parametrize(
    "setting_name", ["REDIS_URL", *TASK_REDIS_URL_SETTING_NAMES, "TEST_REDIS_URL"]
)
@pytest.mark.parametrize(
    "wrong_redis_url",
    [
        "http://redis.example.test:6379/0",
        "redis:///0",
        f"redis://:{EXAMPLE_REDIS_PASSWORD}@/0",
        f"redis+tls://:{EXAMPLE_REDIS_PASSWORD}@redis.example.test:6379/0",
        EXAMPLE_REDIS_PASSWORD,
    ],
)
def test_load_settings_raises_error_when_redis_url_is_wrong(
    monkeypatch: pytest.MonkeyPatch, setting_name: str, wrong_redis_url: str
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange: one setting gets a wrong form.
    _set_redis_settings(monkeypatch)
    monkeypatch.setenv(setting_name, wrong_redis_url)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the password.
    assert setting_name in str(error_information.value)
    assert EXAMPLE_REDIS_PASSWORD not in str(error_information.value)
    assert EXAMPLE_REDIS_PASSWORD not in str(error_information.value.__cause__)


@pytest.mark.parametrize(
    "redis_url",
    [
        "redis://127.0.0.1:6379/0",
        f"rediss://:{EXAMPLE_REDIS_PASSWORD}@redis.example.test:6380/0",
    ],
    ids=["redis", "rediss"],
)
def test_load_settings_keeps_redis_url_secret_when_form_is_valid(
    monkeypatch: pytest.MonkeyPatch, redis_url: str
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange
    _set_redis_settings(monkeypatch, redis_url=redis_url)

    # Act
    settings = load_settings(environment_file=None)

    # Assert: the value is kept, but printing never shows the password.
    assert settings.redis_url.get_secret_value() == redis_url
    assert EXAMPLE_REDIS_PASSWORD not in repr(settings)


@pytest.mark.parametrize("database_number", [1, 15])
def test_load_settings_accepts_test_redis_url_when_database_is_1_or_15(
    monkeypatch: pytest.MonkeyPatch, database_number: int
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange
    test_redis_url = f"redis://127.0.0.1:6379/{database_number}"
    _set_redis_settings(monkeypatch, test_redis_url=test_redis_url)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.test_redis_url is not None
    assert settings.test_redis_url.get_secret_value() == test_redis_url


@pytest.mark.parametrize(
    "test_redis_url",
    ["redis://127.0.0.1:6379/0", "redis://127.0.0.1:6379/00"],
)
def test_load_settings_raises_error_when_test_redis_url_uses_database_0(
    monkeypatch: pytest.MonkeyPatch, test_redis_url: str
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange: database 0 is the one the app uses; the tests empty theirs.
    _set_redis_settings(monkeypatch, test_redis_url=test_redis_url)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert "TEST_REDIS_URL" in str(error_information.value)


@pytest.mark.parametrize(
    "test_redis_url",
    [
        "redis://127.0.0.1:6379",
        "redis://127.0.0.1:6379/",
        "redis://127.0.0.1:6379/abc",
        "redis://127.0.0.1:6379/15/1",
    ],
)
def test_load_settings_raises_error_when_test_redis_url_has_no_database(
    monkeypatch: pytest.MonkeyPatch, test_redis_url: str
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange: no number in the path means database 0.
    _set_redis_settings(monkeypatch, test_redis_url=test_redis_url)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert "TEST_REDIS_URL" in str(error_information.value)


@pytest.mark.parametrize(
    "test_redis_url",
    ["redis://127.0.0.1:6379/16", "redis://127.0.0.1:6379/99"],
)
def test_load_settings_raises_error_when_test_redis_url_uses_database_16(
    monkeypatch: pytest.MonkeyPatch, test_redis_url: str
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange: a Redis server has the databases 0 to 15.
    _set_redis_settings(monkeypatch, test_redis_url=test_redis_url)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert "TEST_REDIS_URL" in str(error_information.value)


@pytest.mark.parametrize(
    "test_redis_url",
    ["redis://127.0.0.1:6379/15?db=0", "redis://127.0.0.1:6379/15#fragment"],
    ids=["query", "fragment"],
)
def test_load_settings_raises_error_when_test_redis_url_has_query(
    monkeypatch: pytest.MonkeyPatch, test_redis_url: str
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange: a query could name another database than the path does.
    _set_redis_settings(monkeypatch, test_redis_url=test_redis_url)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert "TEST_REDIS_URL" in str(error_information.value)


def test_load_settings_hides_test_redis_url_when_error_is_raised(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange: a wrong database, and a password in the address.
    test_redis_url = f"redis://:{EXAMPLE_REDIS_PASSWORD}@127.0.0.1:6379/0"
    _set_redis_settings(monkeypatch, test_redis_url=test_redis_url)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert EXAMPLE_REDIS_PASSWORD not in str(error_information.value)
    assert EXAMPLE_REDIS_PASSWORD not in str(error_information.value.__cause__)


def test_load_settings_raises_error_when_test_redis_url_equals_redis_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange: the same host (in another letter case), the same port (6379 is
    # the default) and the same database, but another password.
    _set_redis_settings(
        monkeypatch,
        redis_url="redis://:first_example_password@redis.example.test:6379/3",
        test_redis_url="redis://:second_example_password@REDIS.example.test/3",
    )

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: refused, and no password is shown.
    message = str(error_information.value)
    assert "TEST_REDIS_URL" in message
    assert "first_example_password" not in message
    assert "second_example_password" not in message


def test_load_settings_accepts_test_redis_url_when_database_differs_from_redis_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange: the same host and port, but another database.
    test_redis_url = "redis://redis.example.test:6379/4"
    _set_redis_settings(
        monkeypatch,
        redis_url="redis://redis.example.test:6379/3",
        test_redis_url=test_redis_url,
    )

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.test_redis_url is not None
    assert settings.test_redis_url.get_secret_value() == test_redis_url


@pytest.mark.parametrize(
    "wrong_port",
    ["99999", "abc"],
    ids=["out_of_range", "not_a_number"],
)
def test_load_settings_raises_error_when_redis_url_has_invalid_port(
    monkeypatch: pytest.MonkeyPatch, wrong_port: str
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange: `urlsplit` raises an error with the port in its text when the
    # port is read, so our own check must catch it first.
    _set_redis_settings(monkeypatch, redis_url=f"redis://127.0.0.1:{wrong_port}/0")

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the port value.
    assert "REDIS_URL" in str(error_information.value)
    assert wrong_port not in str(error_information.value)
    assert wrong_port not in str(error_information.value.__cause__)


def test_load_settings_names_only_redis_url_when_redis_url_is_wrong(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange: both URLs are set, but `REDIS_URL` has a wrong scheme. So the
    # check of the test URL has no `REDIS_URL` to compare with.
    _set_redis_settings(
        monkeypatch,
        redis_url="http://redis.example.test:6379/0",
        test_redis_url="redis://127.0.0.1:6379/15",
    )

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: only `REDIS_URL` is reported. The test URL is fine on its own.
    message = str(error_information.value)
    assert "REDIS_URL" in message
    assert "TEST_REDIS_URL" not in message


@pytest.mark.parametrize("setting_name", TASK_REDIS_URL_SETTING_NAMES)
def test_load_settings_raises_error_when_task_redis_url_is_missing(
    monkeypatch: pytest.MonkeyPatch, setting_name: str
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange
    _set_redis_settings(monkeypatch)
    monkeypatch.delenv(setting_name)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert
    assert setting_name in str(error_information.value)
    assert "required" in str(error_information.value)


def test_load_settings_keeps_task_redis_urls_secret_when_form_is_valid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange: both URLs hold the invented password, on two databases.
    address_with_password = (
        f"rediss://:{EXAMPLE_REDIS_PASSWORD}@redis.example.test:6380"
    )
    _set_redis_settings(monkeypatch)
    monkeypatch.setenv("TASK_QUEUE_REDIS_URL", f"{address_with_password}/1")
    monkeypatch.setenv("TASK_RESULT_REDIS_URL", f"{address_with_password}/2")

    # Act
    settings = load_settings(environment_file=None)

    # Assert: the values are kept, but printing never shows the password.
    broker_url = settings.task_queue_redis_url.get_secret_value()
    result_backend = settings.task_result_redis_url.get_secret_value()
    assert broker_url == f"{address_with_password}/1"
    assert result_backend == f"{address_with_password}/2"
    assert EXAMPLE_REDIS_PASSWORD not in repr(settings)


@pytest.mark.parametrize("setting_name", TASK_REDIS_URL_SETTING_NAMES)
def test_load_settings_raises_error_when_test_redis_url_equals_task_redis_url(
    monkeypatch: pytest.MonkeyPatch, setting_name: str
) -> None:
    allure.dynamic.story(REDIS_SETTINGS_STORY)

    # Arrange: the test URL has the same host, port and database as one
    # Celery URL, but another password. The tests would empty that database.
    _set_redis_settings(
        monkeypatch,
        test_redis_url="redis://:second_example_password@redis.example.test:6379/5",
    )
    monkeypatch.setenv(
        setting_name, "redis://:first_example_password@redis.example.test:6379/5"
    )

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: refused, the reason names the Celery setting, no password shown.
    message = str(error_information.value)
    assert "TEST_REDIS_URL" in message
    assert f"same Redis database as {setting_name}" in message
    assert "first_example_password" not in message
    assert "second_example_password" not in message


def test_load_settings_uses_security_values_when_rate_limit_settings_are_not_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(RATE_LIMIT_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)

    # Act
    settings = load_settings(environment_file=None)

    # Assert: the values of SECURITY §11; no trusted proxy by default.
    assert settings.rate_limit_per_minute_ip == 120
    assert settings.rate_limit_per_minute_user == 60
    assert settings.rate_limit_authentication_per_15_minutes_ip == 10
    assert settings.rate_limit_verification_code_per_15_minutes_email == 5
    assert settings.rate_limit_verification_code_resend_per_15_minutes_email == 3
    assert settings.rate_limit_password_reset_per_15_minutes_email == 3
    assert settings.rate_limit_uploads_per_hour_user == 20
    assert settings.rate_limit_chat_per_minute_user == 10
    assert settings.rate_limit_exports_per_day_user == 3
    assert settings.rate_limit_mcp_per_minute_token == 30
    assert settings.rate_limit_mcp_per_day_token == 1000
    assert settings.trusted_proxy_count == 0


def test_load_settings_reads_rate_limit_settings_when_values_are_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(RATE_LIMIT_SETTINGS_STORY)

    # Arrange: a different number for each setting, so a mix-up shows.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE_IP", "11")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE_USER", "12")
    monkeypatch.setenv("RATE_LIMIT_AUTHENTICATION_PER_15_MINUTES_IP", "13")
    monkeypatch.setenv("RATE_LIMIT_VERIFICATION_CODE_PER_15_MINUTES_EMAIL", "17")
    monkeypatch.setenv("RATE_LIMIT_VERIFICATION_CODE_RESEND_PER_15_MINUTES_EMAIL", "19")
    monkeypatch.setenv("RATE_LIMIT_PASSWORD_RESET_PER_15_MINUTES_EMAIL", "18")
    monkeypatch.setenv("RATE_LIMIT_UPLOADS_PER_HOUR_USER", "14")
    monkeypatch.setenv("RATE_LIMIT_CHAT_PER_MINUTE_USER", "15")
    monkeypatch.setenv("RATE_LIMIT_EXPORTS_PER_DAY_USER", "16")
    monkeypatch.setenv("RATE_LIMIT_MCP_PER_MINUTE_TOKEN", "17")
    monkeypatch.setenv("RATE_LIMIT_MCP_PER_DAY_TOKEN", "18")
    monkeypatch.setenv("TRUSTED_PROXY_COUNT", "2")

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.rate_limit_per_minute_ip == 11
    assert settings.rate_limit_per_minute_user == 12
    assert settings.rate_limit_authentication_per_15_minutes_ip == 13
    assert settings.rate_limit_verification_code_per_15_minutes_email == 17
    assert settings.rate_limit_verification_code_resend_per_15_minutes_email == 19
    assert settings.rate_limit_password_reset_per_15_minutes_email == 18
    assert settings.rate_limit_uploads_per_hour_user == 14
    assert settings.rate_limit_chat_per_minute_user == 15
    assert settings.rate_limit_exports_per_day_user == 16
    assert settings.rate_limit_mcp_per_minute_token == 17
    assert settings.rate_limit_mcp_per_day_token == 18
    assert settings.trusted_proxy_count == 2


@pytest.mark.parametrize("invalid_value", ["0", "-1", "ten"])
@pytest.mark.parametrize("setting_name", RATE_LIMIT_COUNT_SETTING_NAMES)
def test_load_settings_raises_invalid_settings_error_when_rate_limit_is_not_positive(
    monkeypatch: pytest.MonkeyPatch,
    setting_name: str,
    invalid_value: str,
) -> None:
    allure.dynamic.story(RATE_LIMIT_SETTINGS_STORY)

    # Arrange: a limit of 0 would refuse every request.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(setting_name, invalid_value)

    # Act and assert: the message names the setting.
    with pytest.raises(InvalidSettingsError, match=setting_name):
        load_settings(environment_file=None)


@pytest.mark.parametrize("invalid_value", ["-1", "two"])
def test_load_settings_raises_invalid_settings_error_when_trusted_proxy_count_is_wrong(
    monkeypatch: pytest.MonkeyPatch,
    invalid_value: str,
) -> None:
    allure.dynamic.story(RATE_LIMIT_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("TRUSTED_PROXY_COUNT", invalid_value)

    # Act and assert
    with pytest.raises(InvalidSettingsError, match="TRUSTED_PROXY_COUNT"):
        load_settings(environment_file=None)


def test_load_settings_accepts_zero_when_trusted_proxy_count_is_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(RATE_LIMIT_SETTINGS_STORY)

    # Arrange: 0 is the safe value, so it must be allowed.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("TRUSTED_PROXY_COUNT", "0")

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.trusted_proxy_count == 0


def test_load_settings_uses_compose_scanner_address_when_values_are_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(MALWARE_SCANNER_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.delenv("MALWARE_SCANNER_HOST", raising=False)
    monkeypatch.delenv("MALWARE_SCANNER_PORT", raising=False)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.malware_scanner_host == "clamav"
    assert settings.malware_scanner_port == 3310


def test_load_settings_reads_malware_scanner_address_when_values_are_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(MALWARE_SCANNER_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("MALWARE_SCANNER_HOST", "scanner-1.example.test")
    monkeypatch.setenv("MALWARE_SCANNER_PORT", "65535")

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.malware_scanner_host == "scanner-1.example.test"
    assert settings.malware_scanner_port == 65535


@pytest.mark.parametrize(
    ("setting_name", "invalid_value"),
    [
        ("MALWARE_SCANNER_HOST", "http://clamav"),
        ("MALWARE_SCANNER_HOST", "clamav:3310"),
        ("MALWARE_SCANNER_HOST", "clam av"),
        ("MALWARE_SCANNER_PORT", "0"),
        ("MALWARE_SCANNER_PORT", "65536"),
        ("MALWARE_SCANNER_PORT", "clamd"),
    ],
)
def test_load_settings_raises_invalid_settings_error_when_scanner_address_is_wrong(
    monkeypatch: pytest.MonkeyPatch, setting_name: str, invalid_value: str
) -> None:
    allure.dynamic.story(MALWARE_SCANNER_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(setting_name, invalid_value)

    # Act and assert: the message names the setting.
    with pytest.raises(InvalidSettingsError, match=setting_name):
        load_settings(environment_file=None)


def test_load_settings_uses_crawler_defaults_when_values_are_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(CRAWLER_SETTINGS_STORY)

    # Arrange: the fixture above removes both settings.
    _set_other_required_settings(monkeypatch)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.crawler_user_agent == "Behoerdenbrief-Assistant/1.0"
    assert settings.crawler_timeout_seconds == 20


@pytest.mark.parametrize(
    "user_agent", ["Example_Crawler", "Example/2.1 (+https://example.test/crawler)"]
)
def test_load_settings_reads_crawler_settings_when_values_are_set(
    monkeypatch: pytest.MonkeyPatch, user_agent: str
) -> None:
    allure.dynamic.story(CRAWLER_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("CRAWLER_USER_AGENT", user_agent)
    monkeypatch.setenv("CRAWLER_TIMEOUT_SECONDS", "1")

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.crawler_user_agent == user_agent
    assert settings.crawler_timeout_seconds == 1


@pytest.mark.parametrize(
    ("setting_name", "invalid_value"),
    [
        ("CRAWLER_USER_AGENT", "/1.0"),
        ("CRAWLER_USER_AGENT", "*"),
        ("CRAWLER_USER_AGENT", "Behördenbrief/1.0"),
        ("CRAWLER_USER_AGENT", "Example/1.0\r\nX-Other: 1"),
        ("CRAWLER_USER_AGENT", "Example/1.0\n"),
        ("CRAWLER_TIMEOUT_SECONDS", "0"),
        ("CRAWLER_TIMEOUT_SECONDS", "-1"),
        ("CRAWLER_TIMEOUT_SECONDS", "twenty"),
    ],
)
def test_load_settings_raises_invalid_settings_error_when_crawler_setting_is_wrong(
    monkeypatch: pytest.MonkeyPatch, setting_name: str, invalid_value: str
) -> None:
    allure.dynamic.story(CRAWLER_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(setting_name, invalid_value)

    # Act and assert: the message names the setting.
    with pytest.raises(InvalidSettingsError, match=setting_name):
        load_settings(environment_file=None)


def _set_chunk_sizes(monkeypatch: pytest.MonkeyPatch, sizes: dict[str, str]) -> None:
    for name, size in sizes.items():
        monkeypatch.setenv(f"CHUNK_{name}_TOKENS", size)


@pytest.mark.parametrize(
    ("sizes", "loaded_sizes"),
    [
        ({}, (500, 800, 75)),
        # The largest maximum, a target equal to it, the largest overlap.
        ({"MAX": "1900", "TARGET": "1900", "OVERLAP": "1899"}, (1900, 1900, 1899)),
        ({"MAX": "500", "OVERLAP": "0"}, (500, 500, 0)),
    ],
)
def test_load_settings_reads_the_chunk_sizes(
    monkeypatch: pytest.MonkeyPatch,
    sizes: dict[str, str],
    loaded_sizes: tuple[int, int, int],
) -> None:
    allure.dynamic.story(CHUNK_SETTINGS_STORY)

    # Arrange: the fixture above removes all three settings.
    _set_other_required_settings(monkeypatch)
    _set_chunk_sizes(monkeypatch, sizes)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert (
        settings.chunk_target_tokens,
        settings.chunk_max_tokens,
        settings.chunk_overlap_tokens,
    ) == loaded_sizes


@pytest.mark.parametrize(
    ("sizes", "wrong_setting"),
    [
        ({"MAX": "1901"}, "CHUNK_MAX_TOKENS"),
        ({"MAX": "0"}, "CHUNK_MAX_TOKENS"),
        ({"TARGET": "801"}, "CHUNK_TARGET_TOKENS"),
        ({"TARGET": "0", "OVERLAP": "0"}, "CHUNK_TARGET_TOKENS"),
        # The default of the target is larger than the new maximum.
        ({"MAX": "499"}, "CHUNK_TARGET_TOKENS"),
        ({"OVERLAP": "500"}, "CHUNK_OVERLAP_TOKENS"),
        ({"OVERLAP": "-1"}, "CHUNK_OVERLAP_TOKENS"),
        # The default of the overlap is not smaller than the new target.
        ({"TARGET": "75"}, "CHUNK_OVERLAP_TOKENS"),
    ],
)
def test_load_settings_refuses_chunk_sizes_that_do_not_fit(
    monkeypatch: pytest.MonkeyPatch, sizes: dict[str, str], wrong_setting: str
) -> None:
    allure.dynamic.story(CHUNK_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    _set_chunk_sizes(monkeypatch, sizes)

    # Act and assert: the message names the setting.
    with pytest.raises(InvalidSettingsError, match=wrong_setting):
        load_settings(environment_file=None)


@pytest.mark.parametrize(
    ("environment", "loaded_values"),
    [
        ({}, (6, 20, 60, 0.5)),
        # The smallest values. The candidates may be equal to the top chunks.
        (
            {
                "RETRIEVAL_TOP_K": "1",
                "RETRIEVAL_CANDIDATES_PER_METHOD": "1",
                "RRF_K": "1",
                "RETRIEVAL_MIN_SIMILARITY": "0",
            },
            (1, 1, 1, 0.0),
        ),
        # The largest values.
        (
            {
                "RETRIEVAL_TOP_K": "50",
                "RETRIEVAL_CANDIDATES_PER_METHOD": "200",
                "RRF_K": "1000",
                "RETRIEVAL_MIN_SIMILARITY": "1",
            },
            (50, 200, 1000, 1.0),
        ),
    ],
    ids=["defaults", "smallest", "largest"],
)
def test_load_settings_reads_the_retrieval_settings(
    monkeypatch: pytest.MonkeyPatch,
    environment: dict[str, str],
    loaded_values: tuple[int, int, int, float],
) -> None:
    allure.dynamic.story(RETRIEVAL_SETTINGS_STORY)

    # Arrange: the fixture above removes all four settings.
    _set_other_required_settings(monkeypatch)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert (
        settings.retrieval_top_k,
        settings.retrieval_candidates_per_method,
        settings.rrf_k,
        settings.retrieval_min_similarity,
    ) == loaded_values


@pytest.mark.parametrize(
    ("environment", "wrong_setting"),
    [
        ({"RETRIEVAL_TOP_K": "0"}, "RETRIEVAL_TOP_K"),
        ({"RETRIEVAL_TOP_K": "51"}, "RETRIEVAL_TOP_K"),
        ({"RETRIEVAL_CANDIDATES_PER_METHOD": "5"}, "RETRIEVAL_CANDIDATES_PER_METHOD"),
        ({"RETRIEVAL_CANDIDATES_PER_METHOD": "201"}, "RETRIEVAL_CANDIDATES_PER_METHOD"),
        # The default of the candidates is smaller than the new top K.
        ({"RETRIEVAL_TOP_K": "21"}, "RETRIEVAL_CANDIDATES_PER_METHOD"),
        ({"RRF_K": "0"}, "RRF_K"),
        ({"RRF_K": "1001"}, "RRF_K"),
        ({"RETRIEVAL_MIN_SIMILARITY": "-0.01"}, "RETRIEVAL_MIN_SIMILARITY"),
        ({"RETRIEVAL_MIN_SIMILARITY": "1.01"}, "RETRIEVAL_MIN_SIMILARITY"),
        # Every comparison with "nan" is false, so no search would be weak.
        ({"RETRIEVAL_MIN_SIMILARITY": "nan"}, "RETRIEVAL_MIN_SIMILARITY"),
    ],
)
def test_load_settings_refuses_wrong_retrieval_settings(
    monkeypatch: pytest.MonkeyPatch, environment: dict[str, str], wrong_setting: str
) -> None:
    allure.dynamic.story(RETRIEVAL_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)

    # Act and assert: the message names the setting.
    with pytest.raises(InvalidSettingsError, match=wrong_setting):
        load_settings(environment_file=None)


@pytest.mark.parametrize(
    ("saved_value", "loaded_value"),
    # Without the variable the default holds, so no environment file must change.
    [(None, 4), ("1", 1), ("20", 20)],
)
def test_load_settings_reads_the_results_limit_of_the_search_tool(
    monkeypatch: pytest.MonkeyPatch, saved_value: str | None, loaded_value: int
) -> None:
    allure.dynamic.story("RAG §6.3")

    # Arrange
    _set_other_required_settings(monkeypatch)
    if saved_value is not None:
        monkeypatch.setenv("TOOL_SEARCH_RESULTS_LIMIT", saved_value)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.tool_search_results_limit == loaded_value


@pytest.mark.parametrize("wrong_value", ["0", "21", "-1", "4.5", "four"])
def test_load_settings_refuses_a_wrong_results_limit_of_the_search_tool(
    monkeypatch: pytest.MonkeyPatch, wrong_value: str
) -> None:
    allure.dynamic.story("RAG §6.3")

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("TOOL_SEARCH_RESULTS_LIMIT", wrong_value)

    # Act and assert: the message names the setting.
    with pytest.raises(InvalidSettingsError, match="TOOL_SEARCH_RESULTS_LIMIT"):
        load_settings(environment_file=None)


@pytest.mark.parametrize(
    ("saved_value", "loaded_value"), [(None, 10), ("1", 1), ("50", 50)]
)
def test_load_settings_reads_the_length_of_the_chat_history(
    monkeypatch: pytest.MonkeyPatch, saved_value: str | None, loaded_value: int
) -> None:
    allure.dynamic.story("RAG §7.3")

    # Arrange
    _set_other_required_settings(monkeypatch)
    if saved_value is not None:
        monkeypatch.setenv("REPLY_CHAT_HISTORY_MESSAGES", saved_value)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.reply_chat_history_messages == loaded_value


@pytest.mark.parametrize("wrong_value", ["0", "51", "-1", "4.5", "ten"])
def test_load_settings_refuses_a_wrong_length_of_the_chat_history(
    monkeypatch: pytest.MonkeyPatch, wrong_value: str
) -> None:
    allure.dynamic.story("RAG §7.3")

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("REPLY_CHAT_HISTORY_MESSAGES", wrong_value)

    # Act and assert: the message names the setting.
    with pytest.raises(InvalidSettingsError, match="REPLY_CHAT_HISTORY_MESSAGES"):
        load_settings(environment_file=None)


def test_prompt_versions_have_their_measured_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("RAG §7.1")
    _set_other_required_settings(monkeypatch)

    settings = load_settings(environment_file=None).model_dump()

    # Version 2 where the comparison of T-465 has proven it. The reply chat has it
    # because version 1 does not fit the preview tool (MEMORY D-348).
    assert {name: settings.get(name.lower()) for name in PROMPT_VERSION_SETTINGS} == {
        "PROMPT_VERSION_LETTER_READING": 1,
        "PROMPT_VERSION_TRANSLATION": 2,
        "PROMPT_VERSION_AUTHORITY_RECOGNITION": 1,
        "PROMPT_VERSION_EXPLANATION": 2,
        "PROMPT_VERSION_REPLY_PREVIEW": 2,
        "PROMPT_VERSION_REPLY_CHAT_ANSWER": 2,
        "PROMPT_VERSION_EXPLANATION_CHAT": 1,
        "PROMPT_VERSION_GERMAN_LETTER": 2,
        "PROMPT_VERSION_MCP_EXPLAIN_OFFICIAL_TOPIC": 1,
    }


@pytest.mark.parametrize("setting_name", PROMPT_VERSION_SETTINGS)
def test_load_settings_reads_the_prompt_version_of_each_step(
    monkeypatch: pytest.MonkeyPatch, setting_name: str
) -> None:
    allure.dynamic.story("RAG §7.1")

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(setting_name, "1")

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.model_dump().get(setting_name.lower()) == 1


@pytest.mark.parametrize("setting_name", PROMPT_VERSION_SETTINGS)
@pytest.mark.parametrize("wrong_value", ["0", "-1", "1.5", "one"])
def test_load_settings_refuses_a_wrong_prompt_version(
    monkeypatch: pytest.MonkeyPatch, wrong_value: str, setting_name: str
) -> None:
    allure.dynamic.story("RAG §7.1")

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(setting_name, wrong_value)

    # Act and assert: the message names the setting.
    with pytest.raises(InvalidSettingsError, match=setting_name):
        load_settings(environment_file=None)


@pytest.mark.parametrize("setting_name", PROMPT_VERSION_SETTINGS)
def test_load_settings_stops_when_the_prompt_file_is_missing(
    monkeypatch: pytest.MonkeyPatch, setting_name: str
) -> None:
    allure.dynamic.story("RAG §7.1")
    step_name = setting_name.removeprefix("PROMPT_VERSION_").lower()

    # Arrange: no prompt will ever have this version.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(setting_name, "9999")

    # Act and assert: the message names the setting and the missing file.
    with pytest.raises(
        InvalidSettingsError, match=rf"{setting_name}.*{step_name}_v9999\.md"
    ):
        load_settings(environment_file=None)


def test_load_settings_needs_no_llm_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    allure.dynamic.story(LLM_SETTINGS_STORY)

    # Arrange: the fixture above removes all four settings.
    _set_other_required_settings(monkeypatch)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.llm_provider is None
    assert settings.llm_model_vision is None
    assert settings.llm_model_text is None
    assert settings.llm_timeout_seconds == 180
    # These two have a default, so no environment file must change (MEMORY D-339).
    assert settings.embedding_model == "gemini-embedding-001"
    assert settings.embedding_location == "europe-west4"


def test_load_settings_reads_llm_settings_when_values_are_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(LLM_SETTINGS_STORY)

    # Arrange: the real provider is also allowed in production.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("LLM_PROVIDER", "vertex_gemini")
    monkeypatch.setenv("LLM_MODEL_VISION", "example-vision-model")
    monkeypatch.setenv("LLM_MODEL_TEXT", "example-text-model")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "1")
    monkeypatch.setenv("EMBEDDING_MODEL", "example-embedding-model")

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.embedding_model == "example-embedding-model"
    assert settings.llm_provider == "vertex_gemini"
    assert settings.llm_model_vision == "example-vision-model"
    assert settings.llm_model_text == "example-text-model"
    assert settings.llm_timeout_seconds == 1


@pytest.mark.parametrize(
    ("setting_name", "invalid_value"),
    [
        ("LLM_PROVIDER", "another_provider"),
        ("LLM_TIMEOUT_SECONDS", "0"),
        ("LLM_TIMEOUT_SECONDS", "-1"),
        ("LLM_TIMEOUT_SECONDS", "sixty"),
    ],
)
def test_load_settings_raises_invalid_settings_error_when_llm_setting_is_wrong(
    monkeypatch: pytest.MonkeyPatch, setting_name: str, invalid_value: str
) -> None:
    allure.dynamic.story(LLM_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(setting_name, invalid_value)

    # Act and assert: the message names the setting.
    with pytest.raises(InvalidSettingsError, match=setting_name):
        load_settings(environment_file=None)


@pytest.mark.parametrize("app_environment", ["development", "test"])
def test_load_settings_allows_fake_llm_provider_outside_production(
    monkeypatch: pytest.MonkeyPatch, app_environment: str
) -> None:
    allure.dynamic.story(LLM_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("APP_ENV", app_environment)
    monkeypatch.setenv("LLM_PROVIDER", "fake")

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.llm_provider == "fake"


def test_load_settings_refuses_fake_llm_provider_in_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(LLM_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("LLM_PROVIDER", "fake")

    # Act and assert
    with pytest.raises(
        InvalidSettingsError,
        match="LLM_PROVIDER .*must not be fake when APP_ENV is production",
    ):
        load_settings(environment_file=None)


FALLBACK_SETTINGS = {
    "LLM_FALLBACK_PROVIDER": "fake",
    "LLM_FALLBACK_MODEL_VISION": "example-fallback-vision-model",
    "LLM_FALLBACK_MODEL_TEXT": "example-fallback-text-model",
}


@pytest.mark.parametrize("are_set", [True, False], ids=["all", "none"])
def test_load_settings_takes_all_or_no_fallback_settings(
    monkeypatch: pytest.MonkeyPatch, are_set: bool
) -> None:
    allure.dynamic.story(LLM_SETTINGS_STORY)
    _set_other_required_settings(monkeypatch)
    for name, value in FALLBACK_SETTINGS.items():
        # An empty value counts as missing.
        monkeypatch.setenv(name, value if are_set else "")

    settings = load_settings(environment_file=None)

    values = (
        settings.llm_fallback_provider,
        settings.llm_fallback_model_vision,
        settings.llm_fallback_model_text,
    )
    assert values == (tuple(FALLBACK_SETTINGS.values()) if are_set else (None,) * 3)


@pytest.mark.parametrize(
    "set_names",
    [
        ("LLM_FALLBACK_PROVIDER",),
        ("LLM_FALLBACK_MODEL_VISION",),
        ("LLM_FALLBACK_MODEL_TEXT",),
        ("LLM_FALLBACK_PROVIDER", "LLM_FALLBACK_MODEL_VISION"),
        ("LLM_FALLBACK_PROVIDER", "LLM_FALLBACK_MODEL_TEXT"),
        ("LLM_FALLBACK_MODEL_VISION", "LLM_FALLBACK_MODEL_TEXT"),
    ],
)
def test_load_settings_refuses_a_half_set_fallback(
    monkeypatch: pytest.MonkeyPatch, set_names: tuple[str, ...]
) -> None:
    allure.dynamic.story(LLM_SETTINGS_STORY)
    _set_other_required_settings(monkeypatch)
    for name in set_names:
        monkeypatch.setenv(name, FALLBACK_SETTINGS[name])

    with pytest.raises(InvalidSettingsError) as raised:
        load_settings(environment_file=None)

    # The message names the variables, and never a value.
    assert "must be set together or not at all" in str(raised.value)
    assert all(name in str(raised.value) for name in FALLBACK_SETTINGS)
    assert "example-fallback" not in str(raised.value)


@pytest.mark.parametrize(
    ("app_environment", "provider_name"),
    [("production", "fake"), ("development", "another_provider")],
)
def test_load_settings_refuses_a_wrong_fallback_provider(
    monkeypatch: pytest.MonkeyPatch, app_environment: str, provider_name: str
) -> None:
    allure.dynamic.story(LLM_SETTINGS_STORY)
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("APP_ENV", app_environment)
    for name, value in FALLBACK_SETTINGS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("LLM_FALLBACK_PROVIDER", provider_name)

    with pytest.raises(InvalidSettingsError) as raised:
        load_settings(environment_file=None)

    # Only the wrong setting is named: the other two are right.
    assert "LLM_FALLBACK_PROVIDER (" in str(raised.value)
    assert "LLM_FALLBACK_MODEL" not in str(raised.value)


PRIMARY_SETTINGS = {
    "LLM_PROVIDER": "fake",
    "LLM_MODEL_VISION": "example-vision-model",
    "LLM_MODEL_TEXT": "example-text-model",
}


@pytest.mark.parametrize(
    "same_purposes",
    [("VISION",), ("TEXT",), ("VISION", "TEXT")],
    ids=["vision", "text", "both"],
)
def test_load_settings_refuses_the_primary_model_as_its_own_fallback(
    monkeypatch: pytest.MonkeyPatch, same_purposes: tuple[str, ...]
) -> None:
    allure.dynamic.story(LLM_SETTINGS_STORY)
    _set_other_required_settings(monkeypatch)
    for name, value in (PRIMARY_SETTINGS | FALLBACK_SETTINGS).items():
        monkeypatch.setenv(name, value)
    for purpose in same_purposes:
        monkeypatch.setenv(
            f"LLM_FALLBACK_MODEL_{purpose}", PRIMARY_SETTINGS[f"LLM_MODEL_{purpose}"]
        )

    with pytest.raises(InvalidSettingsError) as raised:
        load_settings(environment_file=None)

    # Each purpose is compared alone. The message names no value.
    message = str(raised.value)
    assert "must not be the same model as" in message
    for purpose in ("VISION", "TEXT"):
        is_named = f"LLM_FALLBACK_MODEL_{purpose} (" in message
        assert is_named == (purpose in same_purposes)
    assert "example-" not in message


@pytest.mark.parametrize(
    "changed_settings",
    [
        # The same provider with other models.
        {},
        # The same models at another provider.
        {
            "LLM_PROVIDER": "vertex_gemini",
            "LLM_FALLBACK_MODEL_VISION": "example-vision-model",
            "LLM_FALLBACK_MODEL_TEXT": "example-text-model",
        },
        # Vision is never compared with text.
        {
            "LLM_FALLBACK_MODEL_VISION": "example-text-model",
            "LLM_FALLBACK_MODEL_TEXT": "example-vision-model",
        },
    ],
    ids=["other_models", "other_provider", "crossed_purposes"],
)
def test_load_settings_takes_a_fallback_that_is_another_model(
    monkeypatch: pytest.MonkeyPatch, changed_settings: dict[str, str]
) -> None:
    allure.dynamic.story(LLM_SETTINGS_STORY)
    _set_other_required_settings(monkeypatch)
    all_settings = PRIMARY_SETTINGS | FALLBACK_SETTINGS | changed_settings
    for name, value in all_settings.items():
        monkeypatch.setenv(name, value)

    settings = load_settings(environment_file=None)

    assert settings.llm_fallback_model_text == all_settings["LLM_FALLBACK_MODEL_TEXT"]


@pytest.mark.parametrize(("saved_value", "loaded_value"), [("", 5), ("1", 1), ("5", 5)])
def test_load_settings_reads_the_number_of_tool_rounds(
    monkeypatch: pytest.MonkeyPatch, saved_value: str, loaded_value: int
) -> None:
    allure.dynamic.story(LLM_SETTINGS_STORY)
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("LLM_MAX_TOOL_ROUNDS", saved_value)

    settings = load_settings(environment_file=None)

    assert settings.llm_max_tool_rounds == loaded_value


# More than 5 rounds would break the largest number of paid calls (D-343).
@pytest.mark.parametrize("wrong_value", ["0", "-1", "6", "many"])
def test_load_settings_refuses_a_wrong_number_of_tool_rounds(
    monkeypatch: pytest.MonkeyPatch, wrong_value: str
) -> None:
    allure.dynamic.story(LLM_SETTINGS_STORY)
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("LLM_MAX_TOOL_ROUNDS", wrong_value)

    with pytest.raises(InvalidSettingsError, match="LLM_MAX_TOOL_ROUNDS"):
        load_settings(environment_file=None)


@pytest.mark.parametrize(
    ("limit_value", "assumed_value", "expected_limit"),
    [
        (None, None, (1_500_000, 50_000)),
        ("", "", (1_500_000, 50_000)),
        ("1", "2", (1, 2)),
    ],
)
def test_usage_limit_of_a_letter_comes_from_the_settings(
    monkeypatch: pytest.MonkeyPatch,
    limit_value: str | None,
    assumed_value: str | None,
    expected_limit: tuple[int, int],
) -> None:
    allure.dynamic.story("MEMORY D-346 (usage limit)")
    _set_other_required_settings(monkeypatch)
    if limit_value is not None and assumed_value is not None:
        monkeypatch.setenv("LETTER_USAGE_LIMIT_UNITS", limit_value)
        monkeypatch.setenv("LETTER_USAGE_ASSUMED_UNITS_PER_UNCLEAR_CALL", assumed_value)

    limit = LetterUsageLimit.from_settings(load_settings(environment_file=None))

    assert (limit.max_units, limit.assumed_units_per_unclear_call) == expected_limit


# With 0, every chat would be closed, or an unclear call would look free.
@pytest.mark.parametrize("wrong_value", ["0", "-1", "1.5", "many"])
@pytest.mark.parametrize(
    "setting_name",
    ["LETTER_USAGE_LIMIT_UNITS", "LETTER_USAGE_ASSUMED_UNITS_PER_UNCLEAR_CALL"],
)
def test_load_settings_refuses_a_wrong_usage_limit(
    monkeypatch: pytest.MonkeyPatch, setting_name: str, wrong_value: str
) -> None:
    allure.dynamic.story("MEMORY D-346 (usage limit)")
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(setting_name, wrong_value)

    with pytest.raises(InvalidSettingsError, match=setting_name):
        load_settings(environment_file=None)


@pytest.mark.parametrize(
    ("years_value", "days_value", "expected_periods"),
    [
        (None, None, (8, 90)),
        ("", "", (8, 90)),
        ("8", "1", (8, 1)),
        ("20", "365", (20, 365)),
    ],
    ids=["missing", "empty", "smallest", "largest"],
)
def test_identity_data_retention_comes_from_the_settings(
    monkeypatch: pytest.MonkeyPatch,
    years_value: str | None,
    days_value: str | None,
    expected_periods: tuple[int, int],
) -> None:
    allure.dynamic.story("SECURITY §16.4")
    _set_other_required_settings(monkeypatch)
    if years_value is not None and days_value is not None:
        monkeypatch.setenv("IDENTITY_DATA_RETENTION_YEARS_AFTER_INVOICE", years_value)
        monkeypatch.setenv("IDENTITY_DATA_RETENTION_DAYS_AFTER_DELETION", days_value)

    settings = load_settings(environment_file=None)

    retention = IdentityDataRetention.from_settings(settings)

    periods = (retention.years_after_invoice, retention.days_after_deletion)
    assert periods == expected_periods


# A smaller value would delete the data too early, a much larger one is a typo.
@pytest.mark.parametrize(
    ("setting_name", "wrong_value"),
    [
        ("IDENTITY_DATA_RETENTION_YEARS_AFTER_INVOICE", "7"),
        ("IDENTITY_DATA_RETENTION_YEARS_AFTER_INVOICE", "0"),
        ("IDENTITY_DATA_RETENTION_YEARS_AFTER_INVOICE", "21"),
        ("IDENTITY_DATA_RETENTION_YEARS_AFTER_INVOICE", "8.5"),
        ("IDENTITY_DATA_RETENTION_DAYS_AFTER_DELETION", "0"),
        ("IDENTITY_DATA_RETENTION_DAYS_AFTER_DELETION", "-1"),
        ("IDENTITY_DATA_RETENTION_DAYS_AFTER_DELETION", "366"),
        ("IDENTITY_DATA_RETENTION_DAYS_AFTER_DELETION", "many"),
    ],
)
def test_load_settings_refuses_a_wrong_identity_data_retention(
    monkeypatch: pytest.MonkeyPatch, setting_name: str, wrong_value: str
) -> None:
    allure.dynamic.story("SECURITY §16.4")
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(setting_name, wrong_value)

    with pytest.raises(InvalidSettingsError, match=setting_name):
        load_settings(environment_file=None)


def _build_google_cloud_credentials(**changed_fields: object) -> dict[str, object]:
    # The form of a service account file of Google Cloud. Every value holds the
    # marker, so a test can check that no part of a value is ever shown.
    credentials: dict[str, object] = {
        "type": "service_account",
        "project_id": f"{INVENTED_VALUE_MARKER}-project",
        "private_key": f"{INVENTED_VALUE_MARKER}-key",
        "client_email": f"{INVENTED_VALUE_MARKER}@example.test",
        "token_uri": f"https://{INVENTED_VALUE_MARKER}.example.test/token",
    }
    return credentials | changed_fields


@pytest.mark.parametrize("missing_kind", ["removed", "empty"])
def test_load_settings_needs_no_google_cloud_settings(
    monkeypatch: pytest.MonkeyPatch, missing_kind: str
) -> None:
    allure.dynamic.story(LLM_SETTINGS_STORY)

    # Arrange: the fixture above removes the three settings. An empty value
    # counts as missing, like in a copied `.env.example`.
    _set_other_required_settings(monkeypatch)
    if missing_kind == "empty":
        monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "")
        monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "")
        monkeypatch.setenv("GOOGLE_CLOUD_CREDENTIALS_JSON", "")

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert settings.google_cloud_project is None
    assert settings.google_cloud_location is None
    assert settings.google_cloud_credentials_json is None


def test_load_settings_reads_google_cloud_credentials_with_line_breaks_in_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(LLM_SETTINGS_STORY)

    # Arrange: a new key for this test only. `json.dumps` writes each line
    # break of the key as the two characters `\n`, as Google does.
    private_key_text = (
        rsa.generate_private_key(public_exponent=65537, key_size=2048)
        .private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
        .decode()
    )
    credentials_text = json.dumps(
        _build_google_cloud_credentials(private_key=private_key_text)
    )
    assert "\n" not in credentials_text
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "example-project")
    monkeypatch.setenv("GOOGLE_CLOUD_CREDENTIALS_JSON", credentials_text)

    # Act
    settings = load_settings(environment_file=None)

    # Assert: the key has its line breaks again, so it can be used.
    assert settings.google_cloud_project is not None
    assert settings.google_cloud_project.get_secret_value() == "example-project"
    assert settings.google_cloud_credentials_json is not None
    read_credentials = json.loads(
        settings.google_cloud_credentials_json.get_secret_value()
    )
    assert read_credentials["private_key"] == private_key_text
    load_pem_private_key(read_credentials["private_key"].encode(), password=None)


@pytest.mark.parametrize("setting_name", LOCATION_SETTING_NAMES)
@pytest.mark.parametrize(
    "location", ["eu", "europe-west1", "europe-west3", "europe-west4"]
)
def test_load_settings_allows_google_cloud_location_inside_the_eu(
    monkeypatch: pytest.MonkeyPatch, location: str, setting_name: str
) -> None:
    allure.dynamic.story(LLM_LOCATION_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(setting_name, location)

    # Act
    settings = load_settings(environment_file=None)

    # Assert
    assert getattr(settings, setting_name.lower()) == location


@pytest.mark.parametrize("setting_name", LOCATION_SETTING_NAMES)
@pytest.mark.parametrize(
    "location",
    [
        "global",
        "us",
        "us-central1",
        # London and Zurich have a European name, but they are not in the EU.
        "europe-west2",
        "europe-west6",
        "EU",
        "eu.example.test/",
    ],
)
def test_load_settings_refuses_google_cloud_location_outside_the_eu(
    monkeypatch: pytest.MonkeyPatch, location: str, setting_name: str
) -> None:
    allure.dynamic.story(LLM_LOCATION_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(setting_name, location)

    # Act and assert
    with pytest.raises(InvalidSettingsError, match=f"{setting_name} .*must be one of"):
        load_settings(environment_file=None)


@pytest.mark.parametrize(
    "credentials_text",
    [
        f'{{"type": "service_account", "private_key": "{INVENTED_VALUE_MARKER}',
        f"{INVENTED_VALUE_MARKER}",
        " ",
        "null",
        json.dumps([_build_google_cloud_credentials()]),
        json.dumps(INVENTED_VALUE_MARKER),
        json.dumps(_build_google_cloud_credentials(type="authorized_user")),
        json.dumps(_build_google_cloud_credentials(type=None)),
        json.dumps(_build_google_cloud_credentials(private_key="")),
        json.dumps(_build_google_cloud_credentials(private_key=None)),
        json.dumps(_build_google_cloud_credentials(client_email=" ")),
        json.dumps(_build_google_cloud_credentials(client_email=[1])),
        json.dumps(_build_google_cloud_credentials(token_uri=1)),
        json.dumps({"type": "service_account", "project_id": INVENTED_VALUE_MARKER}),
    ],
    ids=[
        "broken_json",
        "no_json",
        "only_a_space",
        "null",
        "list",
        "text",
        "other_type",
        "type_null",
        "private_key_empty",
        "private_key_null",
        "client_email_only_a_space",
        "client_email_list",
        "token_uri_number",
        "fields_missing",
    ],
)
def test_load_settings_refuses_wrong_google_cloud_credentials_without_a_value(
    monkeypatch: pytest.MonkeyPatch, credentials_text: str
) -> None:
    allure.dynamic.story(GOOGLE_CLOUD_CREDENTIALS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("GOOGLE_CLOUD_CREDENTIALS_JSON", credentials_text)

    # Act
    with pytest.raises(
        InvalidSettingsError, match="GOOGLE_CLOUD_CREDENTIALS_JSON "
    ) as error_information:
        load_settings(environment_file=None)

    # Assert: no part of the value stands in the error or in an error behind
    # it. An error of the JSON reader would keep the whole text in `doc`.
    assert INVENTED_VALUE_MARKER not in "".join(
        traceback.format_exception(error_information.value)
    )
    error: BaseException | None = error_information.value
    while error is not None:
        assert not isinstance(error, json.JSONDecodeError)
        error = error.__cause__ or error.__context__


def test_load_settings_hides_google_cloud_values_when_settings_are_printed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(GOOGLE_CLOUD_CREDENTIALS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", f"{INVENTED_VALUE_MARKER}-project")
    monkeypatch.setenv(
        "GOOGLE_CLOUD_CREDENTIALS_JSON", json.dumps(_build_google_cloud_credentials())
    )

    # Act
    printed_settings = repr(load_settings(environment_file=None))

    # Assert
    assert "google_cloud_credentials_json" in printed_settings
    assert INVENTED_VALUE_MARKER not in printed_settings


def test_load_settings_reads_rate_limit_ip_hash_key_when_base64_key_is_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(RATE_LIMIT_SETTINGS_STORY)

    # Arrange: spaces around the text are allowed.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(
        "RATE_LIMIT_IP_HASH_KEY", f" {EXAMPLE_RATE_LIMIT_IP_HASH_KEY_TEXT} "
    )

    # Act
    settings = load_settings(environment_file=None)

    # Assert: the key is decoded from base64.
    assert (
        settings.rate_limit_ip_hash_key.get_secret_value()
        == EXAMPLE_RATE_LIMIT_IP_HASH_KEY
    )


def test_load_settings_hides_rate_limit_ip_hash_key_when_settings_are_printed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(RATE_LIMIT_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("RATE_LIMIT_IP_HASH_KEY", EXAMPLE_RATE_LIMIT_IP_HASH_KEY_TEXT)

    # Act
    printed_settings = repr(load_settings(environment_file=None))

    # Assert: neither the base64 text nor the raw bytes are shown.
    assert EXAMPLE_RATE_LIMIT_IP_HASH_KEY_TEXT not in printed_settings
    assert repr(EXAMPLE_RATE_LIMIT_IP_HASH_KEY) not in printed_settings


@pytest.mark.parametrize("missing_kind", ["removed", "empty"])
def test_load_settings_raises_invalid_settings_error_when_ip_hash_key_is_missing(
    monkeypatch: pytest.MonkeyPatch,
    missing_kind: str,
) -> None:
    allure.dynamic.story(RATE_LIMIT_SETTINGS_STORY)

    # Arrange: the key is required (MEMORY D-181). An empty value counts as
    # missing, like in a copied `.env.example`.
    _set_other_required_settings(monkeypatch)
    if missing_kind == "removed":
        monkeypatch.delenv("RATE_LIMIT_IP_HASH_KEY")
    else:
        monkeypatch.setenv("RATE_LIMIT_IP_HASH_KEY", "")

    # Act and assert
    with pytest.raises(InvalidSettingsError, match="RATE_LIMIT_IP_HASH_KEY"):
        load_settings(environment_file=None)


@pytest.mark.parametrize(
    ("ip_hash_key_value", "expected_reason"),
    [
        ("not-base64!", "valid base64"),
        (base64.b64encode(bytes(31)).decode(), "32 bytes"),
        (base64.b64encode(bytes(33)).decode(), "32 bytes"),
    ],
    ids=["not_base64", "one_byte_too_short", "one_byte_too_long"],
)
def test_load_settings_raises_invalid_settings_error_when_ip_hash_key_is_wrong(
    monkeypatch: pytest.MonkeyPatch,
    ip_hash_key_value: str,
    expected_reason: str,
) -> None:
    allure.dynamic.story(RATE_LIMIT_SETTINGS_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("RATE_LIMIT_IP_HASH_KEY", ip_hash_key_value)

    # Act
    with pytest.raises(
        InvalidSettingsError, match=expected_reason
    ) as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the key.
    message = str(error_information.value)
    cause_message = str(error_information.value.__cause__)
    assert "RATE_LIMIT_IP_HASH_KEY" in message
    assert ip_hash_key_value not in message
    assert ip_hash_key_value not in cause_message


def test_load_settings_raises_error_when_ip_hash_key_equals_identity_hash_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(RATE_LIMIT_SETTINGS_STORY)

    # Arrange: one key for two purposes would let one leak break both.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("IDENTITY_HASH_KEY", EXAMPLE_IDENTITY_HASH_KEY_TEXT)
    monkeypatch.setenv("RATE_LIMIT_IP_HASH_KEY", EXAMPLE_IDENTITY_HASH_KEY_TEXT)

    # Act
    with pytest.raises(
        InvalidSettingsError, match="must not be equal to IDENTITY_HASH_KEY"
    ) as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the key.
    message = str(error_information.value)
    assert "RATE_LIMIT_IP_HASH_KEY" in message
    assert EXAMPLE_IDENTITY_HASH_KEY_TEXT not in message


@pytest.mark.parametrize(
    "equal_encryption_key_text",
    [OTHER_EXAMPLE_ENCRYPTION_KEY_TEXT, EXAMPLE_ENCRYPTION_KEY_TEXT],
    ids=["current_version", "old_version"],
)
def test_load_settings_raises_error_when_ip_hash_key_equals_encryption_key(
    monkeypatch: pytest.MonkeyPatch,
    equal_encryption_key_text: str,
) -> None:
    allure.dynamic.story(RATE_LIMIT_SETTINGS_STORY)

    # Arrange: version 2 is current, version 1 is old. Both must be checked,
    # because an old key can still decrypt data.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(
        "ENCRYPTION_KEYS",
        f"1:{EXAMPLE_ENCRYPTION_KEY_TEXT},2:{OTHER_EXAMPLE_ENCRYPTION_KEY_TEXT}",
    )
    monkeypatch.setenv("ENCRYPTION_KEY_CURRENT_VERSION", "2")
    monkeypatch.setenv("RATE_LIMIT_IP_HASH_KEY", equal_encryption_key_text)

    # Act
    with pytest.raises(
        InvalidSettingsError, match="must not be equal to any key in ENCRYPTION_KEYS"
    ) as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the key.
    message = str(error_information.value)
    assert "RATE_LIMIT_IP_HASH_KEY" in message
    assert equal_encryption_key_text not in message


def test_load_settings_reports_only_encryption_keys_when_ip_hash_key_is_valid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(RATE_LIMIT_SETTINGS_STORY)

    # Arrange: wrong encryption keys, but a valid rate limit IP hash key.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("ENCRYPTION_KEYS", "1:not-base64!")
    monkeypatch.setenv("RATE_LIMIT_IP_HASH_KEY", EXAMPLE_RATE_LIMIT_IP_HASH_KEY_TEXT)

    # Act
    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # Assert: the "own key" check is skipped, so only the real problem is named.
    message = str(error_information.value)
    assert "ENCRYPTION_KEYS" in message
    assert "RATE_LIMIT_IP_HASH_KEY" not in message


def test_settings_keeps_rate_limit_ip_hash_key_when_value_is_already_bytes() -> None:
    allure.dynamic.story(RATE_LIMIT_SETTINGS_STORY)

    # Arrange and act: code that builds the settings directly, not from text.
    settings = Settings(
        app_env="test",
        frontend_base_url=EXAMPLE_FRONTEND_BASE_URL,
        cors_allowed_origins=["http://localhost:3000"],
        database_url=EXAMPLE_DATABASE_URL,
        encryption_keys={1: EXAMPLE_ENCRYPTION_KEY},
        encryption_key_current_version=1,
        rate_limit_ip_hash_key=EXAMPLE_RATE_LIMIT_IP_HASH_KEY,
    )

    # Assert
    assert (
        settings.rate_limit_ip_hash_key.get_secret_value()
        == EXAMPLE_RATE_LIMIT_IP_HASH_KEY
    )


@pytest.mark.parametrize("missing_kind", ["removed", "empty"])
def test_load_settings_fails_when_reactivation_code_hash_key_is_missing(
    monkeypatch: pytest.MonkeyPatch,
    missing_kind: str,
) -> None:
    allure.dynamic.story(REACTIVATION_CODE_HASH_KEY_STORY)

    # Arrange: the key is required (MEMORY D-196). An empty value counts as
    # missing, like in a copied `.env.example`.
    _set_other_required_settings(monkeypatch)
    if missing_kind == "removed":
        monkeypatch.delenv("REACTIVATION_CODE_HASH_KEY")
    else:
        monkeypatch.setenv("REACTIVATION_CODE_HASH_KEY", "")

    # Act and assert
    with pytest.raises(InvalidSettingsError, match="REACTIVATION_CODE_HASH_KEY"):
        load_settings(environment_file=None)


def test_load_settings_fails_when_reactivation_code_hash_key_is_not_base64(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(REACTIVATION_CODE_HASH_KEY_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("REACTIVATION_CODE_HASH_KEY", "not-base64!")

    # Act
    with pytest.raises(InvalidSettingsError, match="valid base64") as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the key.
    message = str(error_information.value)
    cause_message = str(error_information.value.__cause__)
    assert "REACTIVATION_CODE_HASH_KEY" in message
    assert "not-base64!" not in message
    assert "not-base64!" not in cause_message


@pytest.mark.parametrize(
    "key_length_in_bytes", [31, 33], ids=["one_byte_too_short", "one_byte_too_long"]
)
def test_load_settings_fails_when_reactivation_code_hash_key_has_wrong_length(
    monkeypatch: pytest.MonkeyPatch,
    key_length_in_bytes: int,
) -> None:
    allure.dynamic.story(REACTIVATION_CODE_HASH_KEY_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    wrong_key_text = base64.b64encode(bytes([5]) * key_length_in_bytes).decode()
    monkeypatch.setenv("REACTIVATION_CODE_HASH_KEY", wrong_key_text)

    # Act
    with pytest.raises(InvalidSettingsError, match="32 bytes") as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the key.
    message = str(error_information.value)
    assert "REACTIVATION_CODE_HASH_KEY" in message
    assert wrong_key_text not in message


@pytest.mark.parametrize(
    ("other_setting_name", "equal_key_text", "expected_reason"),
    [
        (
            "IDENTITY_HASH_KEY",
            EXAMPLE_IDENTITY_HASH_KEY_TEXT,
            "must not be equal to IDENTITY_HASH_KEY",
        ),
        (
            "RATE_LIMIT_IP_HASH_KEY",
            EXAMPLE_RATE_LIMIT_IP_HASH_KEY_TEXT,
            "must not be equal to RATE_LIMIT_IP_HASH_KEY",
        ),
        (
            "ENCRYPTION_KEYS",
            EXAMPLE_ENCRYPTION_KEY_TEXT,
            "must not be equal to any key in ENCRYPTION_KEYS",
        ),
    ],
    ids=["identity_hash_key", "rate_limit_ip_hash_key", "old_encryption_key"],
)
def test_load_settings_fails_when_reactivation_code_hash_key_equals_other_key(
    monkeypatch: pytest.MonkeyPatch,
    other_setting_name: str,
    equal_key_text: str,
    expected_reason: str,
) -> None:
    allure.dynamic.story(REACTIVATION_CODE_HASH_KEY_STORY)

    # Arrange: one key for two purposes would let one leak break both. For the
    # encryption keys, version 2 is current and version 1 is old; the old one
    # is the equal one, because an old key can still decrypt data.
    _set_other_required_settings(monkeypatch)
    if other_setting_name == "ENCRYPTION_KEYS":
        monkeypatch.setenv(
            "ENCRYPTION_KEYS",
            f"1:{EXAMPLE_ENCRYPTION_KEY_TEXT},2:{OTHER_EXAMPLE_ENCRYPTION_KEY_TEXT}",
        )
        monkeypatch.setenv("ENCRYPTION_KEY_CURRENT_VERSION", "2")
    else:
        monkeypatch.setenv(other_setting_name, equal_key_text)
    monkeypatch.setenv("REACTIVATION_CODE_HASH_KEY", equal_key_text)

    # Act
    with pytest.raises(
        InvalidSettingsError, match=expected_reason
    ) as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the key.
    message = str(error_information.value)
    assert "REACTIVATION_CODE_HASH_KEY" in message
    assert equal_key_text not in message


def test_load_settings_keeps_reactivation_code_hash_key_when_key_is_valid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(REACTIVATION_CODE_HASH_KEY_STORY)

    # Arrange: spaces around the text are allowed.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(
        "REACTIVATION_CODE_HASH_KEY", f" {EXAMPLE_REACTIVATION_CODE_HASH_KEY_TEXT} "
    )

    # Act
    settings = load_settings(environment_file=None)

    # Assert: the key is decoded from base64, and printing never shows it.
    assert (
        settings.reactivation_code_hash_key.get_secret_value()
        == EXAMPLE_REACTIVATION_CODE_HASH_KEY
    )
    printed_settings = repr(settings)
    assert EXAMPLE_REACTIVATION_CODE_HASH_KEY_TEXT not in printed_settings
    assert repr(EXAMPLE_REACTIVATION_CODE_HASH_KEY) not in printed_settings


@pytest.mark.parametrize("missing_kind", ["removed", "empty"])
def test_load_settings_fails_when_case_reference_hash_key_is_missing(
    monkeypatch: pytest.MonkeyPatch,
    missing_kind: str,
) -> None:
    allure.dynamic.story(CASE_REFERENCE_HASH_KEY_STORY)

    # Arrange: the key is required and has no default (MEMORY D-382). An empty
    # value counts as missing.
    _set_other_required_settings(monkeypatch)
    if missing_kind == "removed":
        monkeypatch.delenv("CASE_REFERENCE_HASH_KEY")
    else:
        monkeypatch.setenv("CASE_REFERENCE_HASH_KEY", "")

    # Act and assert
    with pytest.raises(InvalidSettingsError, match="CASE_REFERENCE_HASH_KEY"):
        load_settings(environment_file=None)


def test_load_settings_fails_when_case_reference_hash_key_is_not_base64(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(CASE_REFERENCE_HASH_KEY_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv("CASE_REFERENCE_HASH_KEY", "not-base64!")

    # Act
    with pytest.raises(InvalidSettingsError, match="valid base64") as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the key.
    message = str(error_information.value)
    cause_message = str(error_information.value.__cause__)
    assert "CASE_REFERENCE_HASH_KEY" in message
    assert "not-base64!" not in message
    assert "not-base64!" not in cause_message


@pytest.mark.parametrize(
    "key_length_in_bytes", [31, 33], ids=["one_byte_too_short", "one_byte_too_long"]
)
def test_load_settings_fails_when_case_reference_hash_key_has_wrong_length(
    monkeypatch: pytest.MonkeyPatch,
    key_length_in_bytes: int,
) -> None:
    allure.dynamic.story(CASE_REFERENCE_HASH_KEY_STORY)

    # Arrange
    _set_other_required_settings(monkeypatch)
    wrong_key_text = base64.b64encode(bytes([6]) * key_length_in_bytes).decode()
    monkeypatch.setenv("CASE_REFERENCE_HASH_KEY", wrong_key_text)

    # Act
    with pytest.raises(InvalidSettingsError, match="32 bytes") as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the key.
    message = str(error_information.value)
    assert "CASE_REFERENCE_HASH_KEY" in message
    assert wrong_key_text not in message


@pytest.mark.parametrize(
    ("other_setting_name", "equal_key_text", "expected_reason"),
    [
        (
            "IDENTITY_HASH_KEY",
            EXAMPLE_IDENTITY_HASH_KEY_TEXT,
            "must not be equal to IDENTITY_HASH_KEY",
        ),
        (
            "RATE_LIMIT_IP_HASH_KEY",
            EXAMPLE_RATE_LIMIT_IP_HASH_KEY_TEXT,
            "must not be equal to RATE_LIMIT_IP_HASH_KEY",
        ),
        (
            "REACTIVATION_CODE_HASH_KEY",
            EXAMPLE_REACTIVATION_CODE_HASH_KEY_TEXT,
            "must not be equal to REACTIVATION_CODE_HASH_KEY",
        ),
        (
            "ENCRYPTION_KEYS",
            EXAMPLE_ENCRYPTION_KEY_TEXT,
            "must not be equal to any key in ENCRYPTION_KEYS",
        ),
    ],
    ids=[
        "identity_hash_key",
        "rate_limit_ip_hash_key",
        "reactivation_code_hash_key",
        "old_encryption_key",
    ],
)
def test_load_settings_fails_when_case_reference_hash_key_equals_other_key(
    monkeypatch: pytest.MonkeyPatch,
    other_setting_name: str,
    equal_key_text: str,
    expected_reason: str,
) -> None:
    allure.dynamic.story(CASE_REFERENCE_HASH_KEY_STORY)

    # Arrange: version 1 of the encryption keys is the old one. It is the equal
    # one, because an old key can still decrypt data.
    _set_other_required_settings(monkeypatch)
    if other_setting_name == "ENCRYPTION_KEYS":
        monkeypatch.setenv(
            "ENCRYPTION_KEYS",
            f"1:{EXAMPLE_ENCRYPTION_KEY_TEXT},2:{OTHER_EXAMPLE_ENCRYPTION_KEY_TEXT}",
        )
        monkeypatch.setenv("ENCRYPTION_KEY_CURRENT_VERSION", "2")
    else:
        monkeypatch.setenv(other_setting_name, equal_key_text)
    monkeypatch.setenv("CASE_REFERENCE_HASH_KEY", equal_key_text)

    # Act
    with pytest.raises(
        InvalidSettingsError, match=expected_reason
    ) as error_information:
        load_settings(environment_file=None)

    # Assert: the message names the setting, but never shows the key.
    message = str(error_information.value)
    assert "CASE_REFERENCE_HASH_KEY" in message
    assert equal_key_text not in message


def test_load_settings_keeps_case_reference_hash_key_when_key_is_valid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(CASE_REFERENCE_HASH_KEY_STORY)

    # Arrange: spaces around the text are allowed.
    _set_other_required_settings(monkeypatch)
    monkeypatch.setenv(
        "CASE_REFERENCE_HASH_KEY", f" {EXAMPLE_CASE_REFERENCE_HASH_KEY_TEXT} "
    )

    # Act
    settings = load_settings(environment_file=None)

    # Assert: the key is decoded from base64, and printing never shows it.
    assert (
        settings.case_reference_hash_key.get_secret_value()
        == EXAMPLE_CASE_REFERENCE_HASH_KEY
    )
    printed_settings = repr(settings)
    assert EXAMPLE_CASE_REFERENCE_HASH_KEY_TEXT not in printed_settings
    assert repr(EXAMPLE_CASE_REFERENCE_HASH_KEY) not in printed_settings
