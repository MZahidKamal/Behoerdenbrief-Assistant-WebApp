"""Integration tests: a failed SQL statement never shows its values.

Each test makes a real error in the TestDB, in a temporary table that is gone
when the connection closes.
"""

import logging
import sys

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.database import create_database_engine
from app.core.logging import JsonLogFormatter, TextLogFormatter

# Allure groups the results by feature. The database belongs to no single one.
pytestmark = [allure.feature("server")]

LOG_SECRETS_STORY = "SECURITY §15"

# An invented personal value. No error text and no log line may show it.
EXAMPLE_EMAIL_ADDRESS = "invented.person@example.test"

CREATE_TABLE_STATEMENT = """
    CREATE TEMPORARY TABLE example_people (
        email_address text CONSTRAINT example_email_unique UNIQUE,
        age integer NOT NULL DEFAULT 1 CONSTRAINT example_age_check CHECK (age > 0)
    )
"""
INSERT_STATEMENT = "INSERT INTO example_people (email_address) VALUES (:value)"

# Statements that break a rule of the table. The database names the rule.
UNIQUE_VIOLATION = pytest.param(
    INSERT_STATEMENT, ["UniqueViolationError", "example_email_unique"], id="unique"
)
CHECK_VIOLATION = pytest.param(
    "INSERT INTO example_people (email_address, age) VALUES (:value || 'x', -1)",
    ["CheckViolationError", "example_age_check"],
    id="check",
)
NOT_NULL_VIOLATION = pytest.param(
    "INSERT INTO example_people (email_address, age) VALUES (:value || 'x', NULL)",
    ["NotNullViolationError", "age"],
    id="not_null",
)

# Statements with a value of the wrong type. asyncpg finds the first two, the
# database finds the last one.
WRONG_NUMBER = pytest.param(
    "SELECT CAST(:value AS integer)", ["DataError"], id="wrong_number"
)
WRONG_UUID = pytest.param("SELECT CAST(:value AS uuid)", ["DataError"], id="wrong_uuid")
WRONG_TEXT = pytest.param(
    "SELECT CAST(CAST(:value AS text) AS integer)",
    ["InvalidTextRepresentationError"],
    id="wrong_text",
)


async def _make_log_record_of_failed_statement(
    database_url: SecretStr, statement: str
) -> tuple[DBAPIError, logging.LogRecord]:
    engine = create_database_engine(database_url)
    try:
        async with engine.connect() as connection:
            await connection.execute(text(CREATE_TABLE_STATEMENT))
            values = {"value": EXAMPLE_EMAIL_ADDRESS}
            await connection.execute(text(INSERT_STATEMENT), values)
            try:
                await connection.execute(text(statement), values)
            except DBAPIError as error:
                # Celery writes the error into the message too.
                return error, logging.makeLogRecord(
                    {
                        "msg": "Task failed: %s",
                        "args": (repr(error),),
                        "exc_info": sys.exc_info(),
                    }
                )
    finally:
        await engine.dispose()
    pytest.fail("The statement did not fail.")


@pytest.mark.parametrize(
    ("statement", "_expected_texts"),
    [UNIQUE_VIOLATION, CHECK_VIOLATION, NOT_NULL_VIOLATION],
)
async def test_failed_statement_error_text_hides_the_values(
    test_database_url: SecretStr, statement: str, _expected_texts: list[str]
) -> None:
    allure.dynamic.story(LOG_SECRETS_STORY)

    # Act
    error, _ = await _make_log_record_of_failed_statement(test_database_url, statement)

    # Assert
    assert EXAMPLE_EMAIL_ADDRESS not in str(error)


@pytest.mark.parametrize("formatter", [TextLogFormatter(), JsonLogFormatter()])
@pytest.mark.parametrize(
    ("statement", "expected_texts"),
    [
        UNIQUE_VIOLATION,
        CHECK_VIOLATION,
        NOT_NULL_VIOLATION,
        WRONG_NUMBER,
        WRONG_UUID,
        WRONG_TEXT,
    ],
)
async def test_failed_statement_log_line_hides_the_values_but_names_the_error(
    test_database_url: SecretStr,
    statement: str,
    expected_texts: list[str],
    formatter: logging.Formatter,
) -> None:
    allure.dynamic.story(LOG_SECRETS_STORY)

    # Arrange
    _, record = await _make_log_record_of_failed_statement(test_database_url, statement)

    # Act
    line = formatter.format(record)

    # Assert: no value, but everything that is needed to find the error.
    assert EXAMPLE_EMAIL_ADDRESS not in line
    assert "Traceback (most recent call last)" in line
    assert "test_database_error_texts.py" in line
    for expected_text in expected_texts:
        assert expected_text in line
