import logging
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from troubleshooter import config
from troubleshooter.app_logging import PROJECT_LOGGER, configure_app_logging, log_unexpected
from troubleshooter.llm.logs import SDK_LOGGERS

APP = Path(__file__).parents[2] / "streamlit_app.py"
# The first app run imports pandas and pyarrow, which can be slow on a cold CI machine.
RUN_TIMEOUT_SECONDS = 15
CANARY_SCENARIO = "scenario-canary-logging-7d1a"


def project_logger() -> logging.Logger:
    return logging.getLogger(PROJECT_LOGGER)


def stream_handlers() -> list[logging.Handler]:
    return [h for h in project_logger().handlers if isinstance(h, logging.StreamHandler)]


def test_sets_the_project_logger_to_the_configured_level() -> None:
    project_logger().setLevel(logging.NOTSET)

    configure_app_logging()

    assert project_logger().level == logging.getLevelName(config.LOG_LEVEL)
    assert config.LOG_LEVEL == "INFO"


def test_adds_one_handler_however_often_it_runs() -> None:
    configure_app_logging()
    configure_app_logging()
    configure_app_logging()

    assert len(stream_handlers()) == 1


def test_info_lines_from_project_modules_reach_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    configure_app_logging()

    logging.getLogger("troubleshooter.engines.llm_engine").info("stage=diagnose outcome=ok")

    line = capsys.readouterr().out.strip()
    assert line.endswith("INFO troubleshooter.engines.llm_engine: stage=diagnose outcome=ok")


def test_debug_lines_stay_hidden(capsys: pytest.CaptureFixture[str]) -> None:
    configure_app_logging()

    logging.getLogger("troubleshooter.llm.anthropic_client").debug("hidden")

    assert capsys.readouterr().out == ""


def test_leaves_the_root_logger_alone() -> None:
    root = logging.getLogger()
    before = (root.level, list(root.handlers))

    configure_app_logging()

    assert (root.level, list(root.handlers)) == before


def test_the_app_sets_up_logging_on_start_with_the_sdks_still_capped() -> None:
    project_logger().setLevel(logging.NOTSET)
    app = AppTest.from_file(str(APP), default_timeout=RUN_TIMEOUT_SECONDS)
    app.run()

    assert not app.exception
    assert project_logger().level == logging.INFO
    assert len(stream_handlers()) == 1
    for name in SDK_LOGGERS:
        assert logging.getLogger(name).level == logging.WARNING


def test_a_live_scenario_is_not_logged(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    app = AppTest.from_file(str(APP), default_timeout=RUN_TIMEOUT_SECONDS)
    app.run()
    app.segmented_control(key="mode").set_value("live").run()

    app.text_area[0].input(CANARY_SCENARIO).run()

    assert not app.exception
    assert CANARY_SCENARIO not in capsys.readouterr().out
    assert CANARY_SCENARIO not in caplog.text


@pytest.mark.expects_app_error
def test_an_unexpected_error_is_logged_without_its_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    try:
        raise ValueError(CANARY_SCENARIO)
    except ValueError as error:
        log_unexpected("Key check", error)

    (line,) = caplog.messages
    assert line.startswith("Key check failed: ValueError at test_app_logging.py:test_an_unexpected")
    assert CANARY_SCENARIO not in caplog.text
