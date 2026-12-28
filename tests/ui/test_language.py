"""The language switch and the `lang` part of shared links."""

from collections.abc import Callable
from contextvars import copy_context
from pathlib import Path
from typing import Any

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from troubleshooter import config
from troubleshooter.export.renderer import ExportInput, render_html, render_markdown
from troubleshooter.i18n import Language, current_language, set_language, t, using_language
from troubleshooter.llm import factory
from troubleshooter.llm.base import LLMClient, Provider
from troubleshooter.llm.errors import LLMError, LLMErrorKind
from troubleshooter.ui import report_view

from .test_live_run import DIAGNOSIS, REPORT, FakeProvider, analyze, fake, live_app

__all__ = ["fake"]  # a fixture, used by name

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
    # AppTest formats dropdown options here, not in the app, so it needs the shown language.
    shown = Language(str(app.segmented_control(key="language").value))
    app.segmented_control(key="language").set_value(language.value)
    with using_language(shown):
        return app.run()


def link_language(app: AppTest) -> str | None:
    values = app.query_params.get("lang")
    return values[0] if isinstance(values, list) else values


def labels(app: AppTest) -> list[str]:
    return [button.label for button in app.button]


@pytest.fixture
def downloads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The files each run offers, newest last. AppTest can't read them, so wrap the renderers."""
    files: list[str] = []

    def spy(render: Callable[[ExportInput], str]) -> Callable[[ExportInput], str]:
        def keep(data: ExportInput) -> str:
            files.append(render(data))
            return files[-1]

        return keep

    monkeypatch.setattr(report_view, "render_markdown", spy(render_markdown))
    monkeypatch.setattr(report_view, "render_html", spy(render_html))
    return files


def infos(app: AppTest) -> list[str]:
    return [info.value for info in app.info]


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


def test_the_link_changes_only_after_the_page_has_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """An earlier change can be lost on Streamlit Cloud. See `update_link`."""
    app = run_app(sample=SAMPLE, lang="el")
    seen: list[str | None] = []
    real = report_view.render_under_the_hood  # drawn near the end of the page

    def spy(*args: Any, **kwargs: Any) -> None:
        seen.append(st.query_params.get("lang"))
        real(*args, **kwargs)

    monkeypatch.setattr(report_view, "render_under_the_hood", spy)
    switch(app, Language.EN)

    assert seen == ["el"]
    assert link_language(app) is None


def test_the_link_follows_the_switch_in_live_mode_too() -> None:
    app = live_app()

    switch(app, Language.EL)
    assert link_language(app) == "el"

    switch(app, Language.EN)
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

    for language in (Language.EL, Language.EN):
        switch(app, language)

        assert not app.exception
        assert app.segmented_control(key="mode").value == "live"
        assert app.selectbox(key="live_model").value == model
        assert app.selectbox(key="live_project_type").value == project_type
        assert app.text_input[0].value == KEY
        assert app.text_area(key="live_scenario").value == SCENARIO


def test_a_switch_sends_the_browser_the_new_label_of_each_choice() -> None:
    """A browser holds a choice by its label, and sends that label back on the next action.

    If it kept the old language's label, the app wouldn't recognise it and would silently go
    back to the first option. AppTest never holds an old label, so check what is sent.
    """
    app = run_app()
    app.segmented_control(key="mode").set_value("live").run()
    model = config.MODELS["anthropic"].all[-1]
    app.selectbox(key="live_model").set_value(model).run()
    app.selectbox(key="live_project_type").select_index(2).run()
    project_type = app.selectbox(key="live_project_type").value

    switch(app, Language.EL)

    for key, label in (
        ("live_model", greek(f"model.{model}")),
        ("live_project_type", greek(f"project_type.{project_type}")),
    ):
        sent = app.selectbox(key=key).proto
        assert sent.set_value
        assert sent.raw_value == label


def test_the_health_label_choice_is_drawn_afresh_after_a_switch() -> None:
    app = run_app(sample=SAMPLE)

    def label_box() -> Any:
        return next(b for b in app.selectbox if b.key and "health_scope_label" in b.key)

    # Read now: a widget looks its value up in the session, which the switch changes.
    key, value = label_box().key, label_box().value

    switch(app, Language.EL)

    assert not app.exception
    assert label_box().key != key, "a new key, so the browser drops the old label"
    assert label_box().value == value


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


@pytest.mark.parametrize("sample", [SAMPLE, "rostering"])
def test_samples_say_they_are_in_english_only_in_greek(sample: str) -> None:
    app = run_app(sample=sample)
    assert t("notice.sample_language") not in infos(app)

    switch(app, Language.EL)

    assert greek("notice.sample_language") in infos(app)


def test_sample_downloads_stay_fully_english_in_greek(downloads: list[str]) -> None:
    run_app(sample=SAMPLE, lang="el")

    assert len(downloads) == 2
    for file in downloads:
        assert t("risks.title") in file
        assert greek("risks.title") not in file


def test_a_live_analysis_keeps_its_language_after_a_switch(
    fake: FakeProvider, downloads: list[str]
) -> None:
    fake.replies = [DIAGNOSIS, REPORT]
    app = analyze(live_app())
    assert not infos_about_language(app)

    switch(app, Language.EL)

    assert not app.exception
    assert infos_about_language(app) == [
        greek("notice.live_language", written_in="αγγλικά", selected="ελληνικά")
    ]
    for file in downloads[-2:]:
        assert t("live.report_title") in file
        assert greek("live.report_title") not in file
        assert greek("risks.title") not in file

    switch(app, Language.EN)
    assert not infos_about_language(app)


def test_a_short_live_result_gets_the_notice_too(fake: FakeProvider) -> None:
    fake.replies = [DIAGNOSIS | {"classification": "healthy"}]
    app = analyze(live_app())

    switch(app, Language.EL)

    assert len(infos_about_language(app)) == 1


def infos_about_language(app: AppTest) -> list[str]:
    """Return the Live language notices shown, whichever languages they name."""
    names = {"written_in": "|", "selected": "|"}
    starts = [t("notice.live_language", **names), greek("notice.live_language", **names)]
    return [i for i in infos(app) if i.startswith(tuple(s.split("|")[0] for s in starts))]


# Live output


def asked_for(fake: FakeProvider) -> list[str]:
    """Return the language each model call so far was told to answer in."""
    return [
        name
        for system in fake.systems
        for name in ("English", "Greek")
        if f"plain, specific {name}" in system
    ]


def press(app: AppTest, label: str) -> AppTest:
    """Click a button by its label, on a page shown in Greek."""
    next(button for button in app.button if button.label == label).click()
    with using_language(Language.EL):
        return app.run()


def test_a_run_from_the_greek_interface_asks_for_greek_and_exports_greek(
    fake: FakeProvider, downloads: list[str]
) -> None:
    fake.replies = [DIAGNOSIS, REPORT]
    app = switch(live_app(), Language.EL)

    press(app, greek("live.analyze_button"))

    assert not app.exception
    assert asked_for(fake) == ["Greek", "Greek"]
    assert not infos_about_language(app)
    for file in downloads[-2:]:
        assert greek("live.report_title") in file
        assert greek("risks.title") in file

    switch(app, Language.EN)
    assert infos_about_language(app) == [
        t("notice.live_language", written_in="Greek", selected="English")
    ]


def test_an_english_run_asks_for_english(fake: FakeProvider) -> None:
    fake.replies = [DIAGNOSIS, REPORT]

    analyze(live_app())

    assert asked_for(fake) == ["English", "English"]


def test_regeneration_after_a_switch_stays_in_the_reports_language(fake: FakeProvider) -> None:
    fake.replies = [DIAGNOSIS, REPORT]
    app = switch(analyze(live_app()), Language.EL)
    fake.replies = [REPORT["stakeholder_updates"]]
    fake.systems.clear()

    box = next(area for area in app.text_area if "stakeholder_updates" in str(area.key))
    box.input("Πιο σύντομα.")
    app.button(key="regenerate_stakeholder_updates").click()
    with using_language(Language.EL):
        app.run()

    assert not app.exception
    assert asked_for(fake) == ["English"]
    assert len(infos_about_language(app)) == 1


def test_a_retry_after_a_switch_stays_in_the_diagnosis_language(fake: FakeProvider) -> None:
    fake.replies = [DIAGNOSIS, LLMError(LLMErrorKind.TIMEOUT)]
    app = switch(analyze(live_app()), Language.EL)
    fake.replies = [REPORT]
    fake.systems.clear()

    press(app, greek("live.retry_button"))

    assert not app.exception
    assert asked_for(fake) == ["English"]
