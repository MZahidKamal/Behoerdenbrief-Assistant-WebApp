"""Put the global logging state back after a test that changes it."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from app.core.logging import (
    FORM_PARSER_LOGGER_NAME,
    GOOGLE_HTTP_LOGGER_NAMES,
    GOOGLE_LOGGER_NAMES,
    HTTPCORE_LOGGER_NAME,
    HTTPX_LOGGER_NAME,
    MCP_LOGGER_NAME,
    PYPDF_LOGGER_NAME,
    UVICORN_LOGGER_NAMES,
)

# The logger of Celery's process pool. The worker changes it too.
PROCESS_POOL_LOGGER_NAME = "multiprocessing"

CHANGED_LOGGER_NAMES = (
    *UVICORN_LOGGER_NAMES,
    HTTPX_LOGGER_NAME,
    HTTPCORE_LOGGER_NAME,
    PYPDF_LOGGER_NAME,
    FORM_PARSER_LOGGER_NAME,
    MCP_LOGGER_NAME,
    *GOOGLE_LOGGER_NAMES,
    *GOOGLE_HTTP_LOGGER_NAMES,
    PROCESS_POOL_LOGGER_NAME,
)


@contextmanager
def keep_logging_state() -> Iterator[None]:
    """Save the global logging state and put it back at the end.

    The log setup changes the root logger and some named loggers for the whole
    process. Without this, one test could change the next one.

    Yields:
        Nothing. The test runs inside the `with` block.
    """
    # Save the root logger and the named loggers.
    root_logger = logging.getLogger()
    saved_root_handlers = list(root_logger.handlers)
    saved_root_level = root_logger.level
    saved_states = {
        name: (
            list(logging.getLogger(name).handlers),
            logging.getLogger(name).propagate,
            logging.getLogger(name).level,
        )
        for name in CHANGED_LOGGER_NAMES
    }

    try:
        yield
    finally:
        # Put everything back as it was.
        root_logger.handlers[:] = saved_root_handlers
        root_logger.setLevel(saved_root_level)
        for name, (handlers, propagate, level) in saved_states.items():
            logging.getLogger(name).handlers[:] = handlers
            logging.getLogger(name).propagate = propagate
            logging.getLogger(name).setLevel(level)
