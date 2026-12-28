import logging
from collections.abc import Iterator

import pytest

from troubleshooter.app_logging import PROJECT_LOGGER, log_unexpected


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


class _AppErrors(logging.Handler):
    """Keeps the unexpected errors the app caught and logged."""

    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.funcName == log_unexpected.__name__:
            self.lines.append(record.getMessage())


@pytest.fixture(autouse=True)
def no_unexpected_app_error(request: pytest.FixtureRequest) -> Iterator[None]:
    """Fail a test in which the app hit a bug, unless it causes one on purpose.

    The app catches its own bugs to keep visitor text out of the log, so they no longer
    appear in `AppTest.exception`. Without this check, a test could pass over one.
    """
    errors = _AppErrors()
    logger = logging.getLogger(f"{PROJECT_LOGGER}.app")
    logger.addHandler(errors)
    yield
    logger.removeHandler(errors)
    expected = request.node.get_closest_marker("expects_app_error") is not None
    assert bool(errors.lines) == expected, errors.lines or "the expected app error never came"
