"""Unit tests for reading the app settings in `app/core/config.py`."""

import base64
from collections.abc import Iterator
from pathlib import Path

import allure
import pytest

from app.core.config import (
    InvalidSettingsError,
    Settings,
    get_settings,
    load_settings,
)
from app.core.encryption import KEY_LENGTH_IN_BYTES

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
    # The required settings that are not about encryption. The encryption
    # settings come from `tests/conftest.py`, unless a test sets or removes
    # them itself.
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FRONTEND_BASE_URL", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", EXAMPLE_FRONTEND_BASE_URL)
    monkeypatch.setenv("DATABASE_URL", EXAMPLE_DATABASE_URL)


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
