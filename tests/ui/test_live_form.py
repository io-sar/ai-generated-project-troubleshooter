from pathlib import Path
from typing import Any

import httpx2
import pytest
from streamlit.testing.v1 import AppTest

from troubleshooter import config
from troubleshooter.domain.codes import ProjectType
from troubleshooter.domain.models import SCENARIO_MAX_CHARS
from troubleshooter.i18n import t
from troubleshooter.llm import factory
from troubleshooter.llm.base import LLMClient, Provider, Usage
from troubleshooter.llm.errors import LLMError, LLMErrorKind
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
    assert [button.label for button in app.button] == [
        t("live.check_button"),
        t("live.analyze_button"),
    ]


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
    at_limit = "x" * SCENARIO_MAX_CHARS

    assert area.proto.max_chars == SCENARIO_MAX_CHARS
    area.input(at_limit).run()

    assert not app.exception
    assert app.text_area[0].value == at_limit


def test_scenario_over_the_limit_never_reaches_the_app_in_full() -> None:
    app = live_mode()

    app.text_area[0].input("x" * (SCENARIO_MAX_CHARS + 1)).run()

    # The browser stops typing at the limit, and Streamlit's server cuts anything longer.
    assert not app.exception
    assert len(app.text_area[0].value or "") <= SCENARIO_MAX_CHARS


def test_switching_back_to_samples_hides_the_form() -> None:
    app = live_mode()

    app.segmented_control(key="mode").set_value("demo").run()

    assert selectbox_labels(app) == [t("analyze.sample_label")]
    assert not app.text_input
    assert not app.text_area


# Key check


class FakeKeyClient:
    """Stands in for the model client. Its check passes, or raises the error it was given."""

    def __init__(self, error: LLMErrorKind | None) -> None:
        self.error = error

    def complete_structured(
        self, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> dict[str, Any]:
        raise AssertionError("The key check must not make a model call")

    def check_access(self) -> None:
        if self.error is not None:
            raise LLMError(self.error)

    def usage(self) -> Usage:
        return Usage()


@pytest.fixture
def built_clients(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Make the page build fake clients that pass the check, and record each (key, model)."""
    return fake_clients(monkeypatch, None)


def fake_clients(
    monkeypatch: pytest.MonkeyPatch, error: LLMErrorKind | None
) -> list[tuple[str, str]]:
    built: list[tuple[str, str]] = []

    def create_client(provider: Provider, api_key: str, model: str) -> LLMClient:
        built.append((api_key, model))
        return FakeKeyClient(error)

    monkeypatch.setattr(factory, "create_client", create_client)
    return built


def check_key(app: AppTest, key: str) -> AppTest:
    app.text_input[0].input(key).run()
    app.button[0].click().run()
    return app


def test_key_help_says_a_subscription_is_not_an_api_key() -> None:
    app = live_mode()

    help_text = t("live.key_help", url=config.API_KEY_PAGES["anthropic"])
    assert help_text in [caption.value for caption in app.caption]
    assert "](https://platform.claude.com/settings/keys)" in help_text


def test_check_key_is_disabled_until_a_key_is_entered() -> None:
    app = live_mode()

    assert app.button[0].label == t("live.check_button")
    assert app.button[0].disabled
    app.text_input[0].input("   ").run()
    assert app.button[0].disabled


def test_a_working_key_passes_the_check(built_clients: list[tuple[str, str]]) -> None:
    app = check_key(live_mode(), f"  {CANARY_KEY}  ")

    assert not app.exception
    assert [s.value for s in app.success] == [t("live.check_ok")]
    assert built_clients == [(CANARY_KEY, config.MODELS["anthropic"].default)]
    assert all(CANARY_KEY not in text for text in shown_text(app))


@pytest.mark.parametrize(
    "kind",
    [
        LLMErrorKind.INVALID_KEY,
        LLMErrorKind.MODEL_UNAVAILABLE,
        LLMErrorKind.RATE_LIMITED,
        LLMErrorKind.PROVIDER_UNAVAILABLE,
    ],
)
def test_a_failed_check_shows_its_own_message(
    kind: LLMErrorKind, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_clients(monkeypatch, kind)

    app = check_key(live_mode(), CANARY_KEY)

    assert not app.exception
    assert [e.value for e in app.error] == [t(f"errors.llm.{kind}")]
    assert not app.success
    assert all(CANARY_KEY not in text for text in shown_text(app))


def test_another_providers_key_is_refused_without_a_network_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("The key must not be sent anywhere")

    monkeypatch.setattr(httpx2.Client, "send", no_network)

    app = check_key(live_mode(), "sk-proj-not-a-claude-key")

    assert not app.exception
    assert [e.value for e in app.error] == [t("errors.llm.wrong_provider_key")]


def test_changing_the_key_clears_the_last_check(built_clients: list[tuple[str, str]]) -> None:
    app = check_key(live_mode(), CANARY_KEY)

    app.text_input[0].input(CANARY_KEY + "-other").run()

    assert not app.success
    assert not app.error


def test_changing_the_model_clears_the_last_check(built_clients: list[tuple[str, str]]) -> None:
    app = check_key(live_mode(), CANARY_KEY)

    app.selectbox[1].select(config.MODELS["anthropic"].alternatives[0]).run()

    assert not app.success
