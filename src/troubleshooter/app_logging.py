"""Sends the project's log lines to stdout, where Streamlit Community Cloud shows them.

The engine and the adapters log each model call's metadata (prompt version, model, latency,
tokens, outcome) at INFO, and never keys, scenario text or model output. Without this setup,
Python's default level would hide those lines.
"""

import logging
import sys
from typing import TextIO

from troubleshooter import config

PROJECT_LOGGER = "troubleshooter"
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


class _AppHandler(logging.StreamHandler[TextIO]):
    """The one stdout handler this module adds. Its type marks it, so it's added only once."""


def configure_app_logging() -> None:
    """Log the project's loggers to stdout at `config.LOG_LEVEL`.

    Streamlit runs the app script again on every interaction, so this is safe to call each
    time: it adds its handler only once. The root logger is left alone, and the project's
    lines still propagate to it, so they print once in the app and stay visible to tests.
    """
    logger = logging.getLogger(PROJECT_LOGGER)
    logger.setLevel(config.LOG_LEVEL)
    if not any(isinstance(handler, _AppHandler) for handler in logger.handlers):
        handler = _AppHandler(sys.stdout)
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        logger.addHandler(handler)
