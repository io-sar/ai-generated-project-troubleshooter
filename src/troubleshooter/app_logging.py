"""Sends the project's log lines to stdout, where Streamlit Community Cloud shows them.

The engine and the adapters log each model call's metadata (prompt version, model, latency,
tokens, outcome) at INFO, and never keys, scenario text or model output. Without this setup,
Python's default level would hide those lines.
"""

import logging
import sys
import traceback
from pathlib import Path
from typing import TextIO

from troubleshooter import config

PROJECT_LOGGER = "troubleshooter"
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

logger = logging.getLogger(f"{PROJECT_LOGGER}.app")


class _AppHandler(logging.StreamHandler[TextIO]):
    """The one stdout handler this module adds. Its type marks it, so it's added only once."""


def configure_app_logging() -> None:
    """Log the project's loggers to stdout at `config.LOG_LEVEL`.

    Streamlit runs the app script again on every interaction, so this is safe to call each
    time: it adds its handler only once. The root logger is left alone, and the project's
    lines still propagate to it, so they print once in the app and stay visible to tests.
    """
    project = logging.getLogger(PROJECT_LOGGER)
    project.setLevel(config.LOG_LEVEL)
    if not any(isinstance(handler, _AppHandler) for handler in project.handlers):
        handler = _AppHandler(sys.stdout)
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        project.addHandler(handler)


def log_unexpected(place: str, error: Exception) -> None:
    """Log a bug's type and call path, but not its message, which can hold visitor text.

    Args:
        place: What the app was doing, in words that hold no visitor text.
        error: The exception, which the caller has caught.
    """
    path = " > ".join(
        f"{Path(frame.filename).name}:{frame.name}:{frame.lineno}"
        for frame in traceback.extract_tb(error.__traceback__)
    )
    logger.error("%s failed: %s at %s", place, type(error).__name__, path)
