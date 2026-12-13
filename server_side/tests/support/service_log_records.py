"""The log lines of the `users` service, for the log tests (MEMORY D-178)."""

import logging

import pytest

SERVICE_LOGGER_NAME = "app.features.users.service"


def get_service_log_records(
    caplog: pytest.LogCaptureFixture,
) -> list[logging.LogRecord]:
    """Return only the log lines of the `users` service.

    Args:
        caplog: The pytest log capture.

    Returns:
        The captured records of `SERVICE_LOGGER_NAME`, in order.
    """
    # Only the lines of the service, so other loggers cannot disturb a test.
    return [record for record in caplog.records if record.name == SERVICE_LOGGER_NAME]
