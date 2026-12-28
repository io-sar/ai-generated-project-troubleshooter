import logging
from collections.abc import Iterator

import pytest

from troubleshooter.app_logging import PROJECT_LOGGER


@pytest.fixture(autouse=True)
def restore_project_logger() -> Iterator[None]:
    """Undo the app's logging setup after each test.

    Any test that runs the app sets up the project logger with a stdout handler. Left in
    place, that handler would hold on to one test's captured stdout and change what later
    tests see.
    """
    logger = logging.getLogger(PROJECT_LOGGER)
    level, handlers = logger.level, list(logger.handlers)
    yield
    logger.setLevel(level)
    logger.handlers[:] = handlers
