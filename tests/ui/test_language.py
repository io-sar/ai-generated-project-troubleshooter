"""The language switch and the `lang` part of shared links."""

from contextvars import copy_context
from pathlib import Path
from typing import Any

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from troubleshooter import config
from troubleshooter.i18n import Language, current_language, set_language, t
from troubleshooter.llm import factory
from troubleshooter.llm.base import LLMClient, Provider

APP = Path(__file__).parents[2] / "streamlit_app.py"
# Same reason as in test_app.py: the first run can be slow on a cold CI machine.
RUN_TIMEOUT_SECONDS = 15
SAMPLE = "permits"
KEY = "sk-ant-canary-language-8d1f"
SCENARIO = "Our permits portal is over budget."


def greek(key: str, **params: Any) -> str:
    def translate() -> str:
        set_language(Language.EL)
        return t(key, **params)

    return copy_context().run(translate)


def run_app(**link: str) -> AppTest:
    app = AppTest.from_file(str(APP), default_timeout=RUN_TIMEOUT_SECONDS)
    for name, value in link.items():
        app.query_params[name] = value
    return app.run()


def switch(app: AppTest, language: Language) -> AppTest:
    return app.segmented_control(key="language").set_value(language.value).run()


def link_language(app: AppTest) -> str | None:
    values = app.query_params.get("lang")
    return values[0] if isinstance(values, list) else values


def labels(app: AppTest) -> list[str]:
    return [button.label for button in app.button]


def test_starts_in_english_with_no_language_in_the_link() -> None:
    app = run_app()

    assert t("analyze.button") in labels(app)
    assert link_language(app) is None


def test_switching_to_greek_and_back() -> None:
    app = switch(run_app(), Language.EL)

    assert not app.exception
    assert greek("analyze.button") in labels(app)
    assert link_language(app) == "el"

    switch(app, Language.EN)

    assert t("analyze.button") in labels(app)
    assert link_language(app) is None


def test_the_other_page_has_the_switch_and_keeps_the_language() -> None:
    app = switch(run_app(), Language.EL)

    app.switch_page(config.HOW_BUILT_PAGE).run()

    assert not app.exception
    assert app.title[0].value == greek("how.title")
    switch(app, Language.EN)
    assert app.title[0].value == t("how.title")


def test_a_link_opens_the_sample_in_greek() -> None:
    app = run_app(sample=SAMPLE, lang="el")

    assert not app.exception
    assert greek("risks.title") in [header.value for header in app.subheader]
    assert app.query_params["sample"] in (SAMPLE, [SAMPLE])
    assert link_language(app) == "el"


@pytest.mark.parametrize("code", ["fr", "EL", "", "../en"])
def test_an_unknown_language_in_a_link_falls_back_to_english(code: str) -> None:
    app = run_app(lang=code)

    assert not app.exception
    assert t("analyze.button") in labels(app)
    assert link_language(app) is None


def test_dates_follow_the_language() -> None:
    english, in_greek = run_app(sample=SAMPLE), run_app(sample=SAMPLE, lang="el")

    def recorded(app: AppTest, label: str) -> str:
        prefix = f"**{label}:** "
        return next(m.value for m in app.markdown if m.value.startswith(prefix))[len(prefix) :]

    year, month, day = recorded(english, t("hood.recorded")).split("-")
    assert recorded(in_greek, greek("hood.recorded")) == f"{day}/{month}/{year}"


def test_one_visitors_language_does_not_reach_another() -> None:
    first, second = run_app(), run_app()

    switch(first, Language.EL)
    second.run()

    assert greek("analyze.button") in labels(first)
    assert t("analyze.button") in labels(second)
    assert current_language() is Language.EN


def test_the_chosen_sample_survives_a_switch() -> None:
    app = run_app()
    app.selectbox[0].select_index(3).run()
    chosen = app.selectbox[0].value

    switch(app, Language.EL)

    assert app.selectbox[0].value == chosen


def test_the_shown_report_and_its_edits_survive_a_switch() -> None:
    app = run_app(sample=SAMPLE)
    note = next(box for box in app.text_input if box.key and "health_scope_note" in box.key)
    note.input("Agreed with the sponsor.")
    app.button(key="health_scope_apply").click().run()

    switch(app, Language.EL)

    assert not app.exception
    assert any("Agreed with the sponsor" in caption.value for caption in app.caption)
    assert greek("risks.title") in [header.value for header in app.subheader]


def test_everything_typed_in_the_live_form_survives_a_switch() -> None:
    app = run_app()
    app.segmented_control(key="mode").set_value("live").run()
    model = config.MODELS["anthropic"].alternatives[0]
    app.selectbox(key="live_model").set_value(model).run()
    app.selectbox(key="live_project_type").select_index(2).run()
    project_type = app.selectbox(key="live_project_type").value
    app.text_input[0].input(KEY).run()
    app.text_area(key="live_scenario").input(SCENARIO).run()

    switch(app, Language.EL)

    assert not app.exception
    assert app.segmented_control(key="mode").value == "live"
    assert app.selectbox(key="live_model").value == model
    assert app.selectbox(key="live_project_type").value == project_type
    assert app.text_input[0].value == KEY
    assert app.text_area(key="live_scenario").value == SCENARIO


def test_the_switch_is_off_during_a_live_run(monkeypatch: pytest.MonkeyPatch) -> None:
    app = run_app()
    app.segmented_control(key="mode").set_value("live").run()
    app.text_input[0].input(KEY).run()
    app.text_area(key="live_scenario").input(SCENARIO).run()
    assert not app.segmented_control(key="language").disabled

    def stop_here(provider: Provider, api_key: str, model: str) -> LLMClient:
        # Freezes the page mid-run, so the switch drawn for the run can be inspected.
        st.stop()

    monkeypatch.setattr(factory, "create_client", stop_here)
    next(b for b in app.button if b.label == t("live.analyze_button")).click().run()

    assert [status.label for status in app.status] == [t("live.running")]
    assert app.segmented_control(key="language").disabled
