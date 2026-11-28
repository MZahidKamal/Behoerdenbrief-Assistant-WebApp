"""Build the Alembic configuration that the tests use for the TestDB."""

from pathlib import Path

from alembic.config import Config
from pydantic import SecretStr

# `server_side/alembic.ini`: two folders up from `tests/support/`.
ALEMBIC_CONFIGURATION_FILE = Path(__file__).resolve().parents[2] / "alembic.ini"


def build_alembic_configuration_for_test_database(
    test_database_url: SecretStr,
    version_locations: Path | None = None,
) -> Config:
    """Build an Alembic configuration from our real `alembic.ini` for the TestDB.

    Args:
        test_database_url: The checked TestDB URL. `env.py` reads it from
            `config.attributes`, so no URL is written anywhere.
        version_locations: Another folder with migration files, for tests
            that use their own migrations. `None` means the real
            `migrations/versions/`.

    Returns:
        The configuration. Pass it to `alembic.command` functions.
    """
    alembic_configuration = Config(ALEMBIC_CONFIGURATION_FILE)
    if version_locations is not None:
        alembic_configuration.set_main_option(
            "version_locations", str(version_locations)
        )

    # Keep the logging of the tests instead of the log setup of `alembic.ini`.
    alembic_configuration.attributes["database_url"] = test_database_url
    alembic_configuration.attributes["configure_logging"] = False
    return alembic_configuration
