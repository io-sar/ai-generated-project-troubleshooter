from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from troubleshooter import config
from troubleshooter.domain.codes import ProjectType
from troubleshooter.i18n import t
from troubleshooter.ui.live_form import key_notice
from troubleshooter.ui.state import VISITOR_KEY_WIDGET

APP = Path(__file__).parents[2] / "streamlit_app.py"
# Same reason as in test_app.py: the first run can be slow on a cold CI machine.
RUN_TIMEOUT_SECONDS = 15
CANARY_KEY = "sk-ant-canary-live-form-3b7e"


def live_mode() -> AppTest:
    app = AppTest.from_file(str(APP), default_timeout=RUN_TIMEOUT_SECONDS)
    app.run()
    app.segmented_control(key="mode").set_value("live").run()
    return app


def selectbox_labels(app: AppTest) -> list[str]:
    return [box.label for box in app.selectbox]


def shown_text(app: AppTest) -> list[str]:
    """Every piece of text the page shows, besides widget values."""
    elements = [
        *app.title,
        *app.caption,
        *app.markdown,
        *app.info,
        *app.warning,
        *app.error,
        *app.success,
    ]
    return [str(element.value) for element in elements]


def test_samples_mode_is_the_default_and_shows_no_live_inputs() -> None:
    app = AppTest.from_file(str(APP), default_timeout=RUN_TIMEOUT_SECONDS)
    app.run()

    mode = app.segmented_control(key="mode")
    assert mode.label == t("mode.label")
    assert mode.value == "demo"
    assert selectbox_labels(app) == [t("analyze.sample_label")]
    assert not app.text_input
    assert not app.text_area


def test_live_mode_shows_the_form_instead_of_the_samples() -> None:
    app = live_mode()

    assert not app.exception
    assert selectbox_labels(app) == [
        t("live.provider_label"),
        t("live.model_label"),
        t("live.project_type_label"),
    ]
    assert [field.label for field in app.text_input] == [t("live.key_label")]
    assert [area.label for area in app.text_area] == [t("live.scenario_label")]
    # Analyze arrives with the run flow in #85.
    assert not app.button


def test_live_mode_offers_claude_its_curated_models_and_every_project_type() -> None:
    app = live_mode()
    provider, model, project_type = app.selectbox

    assert provider.options == [t("provider.anthropic")]
    assert model.options == [t(f"model.{m}") for m in config.MODELS["anthropic"].all]
    assert model.value == config.MODELS["anthropic"].default
    assert project_type.options == [t(f"project_type.{code}") for code in ProjectType]


@pytest.mark.parametrize(
    ("provider", "model"),
    [(provider, model) for provider, choice in config.MODELS.items() for model in choice.all],
)
def test_every_offered_provider_and_model_has_a_display_name(provider: str, model: str) -> None:
    assert t(f"provider.{provider}")
    assert t(f"model.{model}")


def test_key_field_is_masked_and_keeps_the_key_in_the_session_only() -> None:
    app = live_mode()
    field = app.text_input[0]

    assert field.proto.type == field.proto.PASSWORD
    field.input(CANARY_KEY).run()

    assert app.session_state[VISITOR_KEY_WIDGET] == CANARY_KEY
    assert all(CANARY_KEY not in text for text in shown_text(app))


def test_key_notice_names_the_official_address_and_links_to_the_code() -> None:
    app = live_mode()
    notice = app.info[0].value

    assert notice == key_notice()
    assert "**ai-troubleshooter-develop.streamlit.app**" in notice
    assert f"]({config.REPO_URL})" in notice
    assert "low spending limit" in notice
    assert "delete it" in notice


def test_each_notice_comes_just_before_the_field_it_is_about() -> None:
    app = live_mode()
    # Iterating the page yields its elements in the order they are drawn.
    order = [node.type for node in app.main if node.type in ("info", "text_input", "text_area")]

    assert order == ["info", "text_input", "info", "text_area"]
    assert [info.value for info in app.info] == [
        key_notice(),
        t("live.scenario_notice", provider=t("provider.anthropic")),
    ]


def test_scenario_box_has_the_hard_limit_and_accepts_text_at_the_limit() -> None:
    app = live_mode()
    area = app.text_area[0]
    at_limit = "x" * config.LIVE_MAX_CHARS

    assert area.proto.max_chars == config.LIVE_MAX_CHARS
    area.input(at_limit).run()

    assert not app.exception
    assert app.text_area[0].value == at_limit


def test_scenario_over_the_limit_never_reaches_the_app_in_full() -> None:
    app = live_mode()

    app.text_area[0].input("x" * (config.LIVE_MAX_CHARS + 1)).run()

    # The browser stops typing at the limit, and Streamlit's server cuts anything longer.
    assert not app.exception
    assert len(app.text_area[0].value or "") <= config.LIVE_MAX_CHARS


def test_switching_back_to_samples_hides_the_form() -> None:
    app = live_mode()

    app.segmented_control(key="mode").set_value("demo").run()

    assert selectbox_labels(app) == [t("analyze.sample_label")]
    assert not app.text_input
    assert not app.text_area
