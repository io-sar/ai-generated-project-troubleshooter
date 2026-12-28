"""The Live run flow on the page, with a fake model client in place of the provider."""

import json
from pathlib import Path
from typing import Any

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from troubleshooter import config
from troubleshooter.domain.codes import ReportSection
from troubleshooter.i18n import t
from troubleshooter.llm import factory
from troubleshooter.llm.base import LLMClient, Provider, Usage
from troubleshooter.llm.errors import LLMError, LLMErrorKind

APP = Path(__file__).parents[2] / "streamlit_app.py"
FIXTURES = Path(__file__).parents[1] / "llm" / "fixtures" / "anthropic"
# Same reason as in test_app.py: the first run can be slow on a cold CI machine.
RUN_TIMEOUT_SECONDS = 15
KEY = "sk-ant-canary-live-run-5c2d"
SCENARIO = "Our permits portal is over budget and the vendor keeps adding scope."
LIVE_BADGE = f":blue-badge[{t('badge.live')}]"
# Tokens the fake reports for each answered call.
CALL_INPUT_TOKENS, CALL_OUTPUT_TOKENS = 100, 200


def recorded_answer(case: str) -> dict[str, Any]:
    body = json.loads((FIXTURES / f"{case}.json").read_text(encoding="utf-8"))["body"]
    text = "".join(block["text"] for block in body["content"] if block["type"] == "text")
    answer: dict[str, Any] = json.loads(text)
    return answer


DIAGNOSIS = recorded_answer("diagnosis-success")
REPORT = recorded_answer("report-success-claude-haiku-5-5")
Reply = dict[str, Any] | Exception


class FakeProvider:
    """Answers model calls from a shared script, across every client the page builds."""

    def __init__(self) -> None:
        self.replies: list[Reply] = []
        self.check_error: LLMErrorKind | None = None
        self.log: list[str] = []
        self.models: list[str] = []
        self.prompts: list[str] = []
        self.systems: list[str] = []

    def create_client(self, provider: Provider, api_key: str, model: str) -> LLMClient:
        assert api_key == KEY
        self.models.append(model)
        return FakeClient(self)


class FakeClient:
    def __init__(self, provider: FakeProvider) -> None:
        self.provider = provider
        self.answered = 0

    def complete_structured(
        self, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> dict[str, Any]:
        self.provider.log.append("call")
        self.provider.prompts.append(user)
        self.provider.systems.append(system)
        reply = self.provider.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        self.answered += 1
        return reply

    def check_access(self) -> None:
        self.provider.log.append("check")
        if self.provider.check_error is not None:
            raise LLMError(self.provider.check_error)

    def usage(self) -> Usage:
        return Usage(
            input_tokens=CALL_INPUT_TOKENS * self.answered,
            output_tokens=CALL_OUTPUT_TOKENS * self.answered,
            calls=self.answered,
        )


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeProvider:
    provider = FakeProvider()
    monkeypatch.setattr(factory, "create_client", provider.create_client)
    return provider


def live_app(key: str = KEY, scenario: str = SCENARIO) -> AppTest:
    app = AppTest.from_file(str(APP), default_timeout=RUN_TIMEOUT_SECONDS)
    app.run()
    app.segmented_control(key="mode").set_value("live").run()
    app.text_input[0].input(key).run()
    app.text_area(key="live_scenario").input(scenario).run()
    return app


def button(app: AppTest, label_key: str) -> Any:
    return next(b for b in app.button if b.label == t(label_key))


def analyze(app: AppTest) -> AppTest:
    button(app, "live.analyze_button").click().run()
    return app


def markdown_text(app: AppTest) -> list[str]:
    return [element.value for element in app.markdown]


def shown_text(app: AppTest) -> list[str]:
    elements = [*app.markdown, *app.caption, *app.info, *app.warning, *app.error, *app.success]
    return [str(element.value) for element in elements]


def test_analyze_is_disabled_until_there_is_a_key_and_a_scenario(fake: FakeProvider) -> None:
    assert button(live_app(key="  "), "live.analyze_button").disabled
    assert button(live_app(scenario="   "), "live.analyze_button").disabled
    assert not button(live_app(), "live.analyze_button").disabled


def test_full_run_checks_the_key_then_shows_the_live_report(fake: FakeProvider) -> None:
    fake.replies = [DIAGNOSIS, REPORT]

    app = analyze(live_app())

    assert not app.exception
    assert fake.log == ["check", "call", "call"]
    assert LIVE_BADGE in markdown_text(app)
    assert t("live.report_title") in [header.value for header in app.header]
    assert len(app.get("download_button")) == 2
    assert app.data_editor, "a Live report is editable"
    assert not app.error


def test_full_run_records_its_details_under_the_hood(fake: FakeProvider) -> None:
    fake.replies = [DIAGNOSIS, REPORT]

    app = analyze(live_app())

    hood = [element.value for element in app.expander[-1].markdown]
    assert f"**{t('hood.engine')}:** {t('hood.live_engine')}" in hood
    tokens = t("hood.token_counts", input=2 * CALL_INPUT_TOKENS, output=2 * CALL_OUTPUT_TOKENS)
    assert f"**{t('hood.tokens')}:** {tokens}" in hood
    assert any(line.startswith(f"**{t('hood.latency')}:** diagnosis ") for line in hood)
    assert any(f"diagnose {config.PROMPT_VERSIONS['diagnose']}" in line for line in hood)


def test_the_key_never_appears_on_the_page(fake: FakeProvider) -> None:
    fake.replies = [DIAGNOSIS, REPORT]

    app = analyze(live_app())

    assert all(KEY not in text for text in shown_text(app))


def test_a_key_that_already_passed_is_not_checked_again(fake: FakeProvider) -> None:
    fake.replies = [DIAGNOSIS, REPORT]
    app = live_app()
    button(app, "live.check_button").click().run()

    analyze(app)

    # One check from the button, none from Analyze.
    assert fake.log == ["check", "call", "call"]


def test_a_failed_key_check_stops_the_run_before_any_model_call(fake: FakeProvider) -> None:
    fake.check_error = LLMErrorKind.INVALID_KEY

    app = analyze(live_app())

    assert not app.exception
    assert fake.log == ["check"]
    assert t("errors.llm.invalid_key") in [error.value for error in app.error]
    assert LIVE_BADGE not in markdown_text(app)


@pytest.mark.parametrize("kind", list(LLMErrorKind))
def test_stage_1_failure_shows_its_message_and_no_result(
    fake: FakeProvider, kind: LLMErrorKind
) -> None:
    fake.replies = [LLMError(kind)]

    app = analyze(live_app())

    assert not app.exception
    assert [error.value for error in app.error] == [t(f"errors.llm.{kind}")]
    assert LIVE_BADGE not in markdown_text(app)


@pytest.mark.parametrize("kind", list(LLMErrorKind))
def test_stage_2_failure_keeps_the_diagnosis_and_offers_a_retry(
    fake: FakeProvider, kind: LLMErrorKind
) -> None:
    fake.replies = [DIAGNOSIS, LLMError(kind)]

    app = analyze(live_app())

    assert not app.exception
    assert [error.value for error in app.error] == [t(f"errors.llm.{kind}")]
    assert LIVE_BADGE in markdown_text(app)
    assert t("live.report_missing") in [warning.value for warning in app.warning]
    assert button(app, "live.retry_button")
    assert not app.get("download_button")


def test_retry_repeats_only_stage_2(fake: FakeProvider) -> None:
    fake.replies = [DIAGNOSIS, LLMError(LLMErrorKind.TIMEOUT)]
    app = analyze(live_app())
    fake.replies = [REPORT]
    fake.log.clear()

    button(app, "live.retry_button").click().run()

    assert not app.exception
    assert fake.log == ["call"]
    assert not app.error
    assert len(app.get("download_button")) == 2
    hood = [element.value for element in app.expander[-1].markdown]
    # Both stages' answered calls count: one before the failure, one in the retry.
    tokens = t("hood.token_counts", input=2 * CALL_INPUT_TOKENS, output=2 * CALL_OUTPUT_TOKENS)
    assert f"**{t('hood.tokens')}:** {tokens}" in hood


def short_reply(classification: str) -> dict[str, Any]:
    return DIAGNOSIS | {
        "classification": classification,
        "summary": "Short *summary*.",
        "things_to_watch": ["Vendor *SLA* review"],
    }


def short_messages(app: AppTest) -> list[str]:
    """Return the short-result messages shown; the form's own notices are info boxes too."""
    messages = {t(f"short.message.{code}") for code in ("healthy", "too_thin", "off_topic")}
    return [info.value for info in app.info if info.value in messages]


@pytest.mark.parametrize(
    ("classification", "list_title"),
    [
        ("healthy", "short.things_to_watch"),
        ("too_thin", "short.helpful_details"),
        ("off_topic", None),
    ],
)
def test_input_that_needs_no_report_gets_its_own_short_result(
    fake: FakeProvider, classification: str, list_title: str | None
) -> None:
    fake.replies = [short_reply(classification)]

    app = analyze(live_app())

    assert not app.exception
    assert fake.log == ["check", "call"], "stage 2 must not be called"
    assert t(f"input_classification.{classification}") in [s.value for s in app.subheader]
    assert short_messages(app) == [t(f"short.message.{classification}")]
    text = markdown_text(app)
    # Model text is escaped, so its Markdown shows as typed.
    assert r"Short \*summary\*\." in text
    titles = {f"**{t(key)}**" for key in ("short.things_to_watch", "short.helpful_details")}
    expected = {f"**{t(list_title)}**"} if list_title else set()
    assert titles & set(text) == expected
    assert any("SLA" in line for line in text) == (list_title is not None)
    assert t("live.report_missing") not in [warning.value for warning in app.warning]
    assert not app.get("download_button")
    assert not app.data_editor


def test_a_missing_report_for_a_troubled_project_shows_no_short_result_message(
    fake: FakeProvider,
) -> None:
    fake.replies = [DIAGNOSIS, LLMError(LLMErrorKind.TIMEOUT)]

    app = analyze(live_app())

    assert not short_messages(app)
    assert t("live.report_missing") in [warning.value for warning in app.warning]


def test_adding_detail_after_a_short_result_gives_the_full_report(fake: FakeProvider) -> None:
    fake.replies = [short_reply("too_thin")]
    app = analyze(live_app())
    fake.replies = [DIAGNOSIS, REPORT]

    analyze(app)

    assert not app.exception
    assert not short_messages(app)
    assert len(app.get("download_button")) == 2


def test_every_input_is_disabled_while_a_run_is_in_progress(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = live_app()

    def stop_here(provider: Provider, api_key: str, model: str) -> LLMClient:
        # Freezes the page mid-run, so the form drawn for the run can be inspected.
        st.stop()

    monkeypatch.setattr(factory, "create_client", stop_here)
    analyze(app)

    widgets = [*app.selectbox, *app.text_input, *app.text_area, *app.button]
    assert [status.label for status in app.status] == [t("live.running")]
    assert widgets and all(widget.disabled for widget in widgets)


@pytest.mark.expects_app_error
def test_an_unexpected_error_shows_a_message_and_enables_the_form_again(
    fake: FakeProvider, caplog: pytest.LogCaptureFixture
) -> None:
    fake.replies = [ValueError(f"bad value {KEY} {SCENARIO}")]

    app = analyze(live_app())

    assert not app.exception
    assert [error.value for error in app.error] == [t("errors.llm.unexpected")]
    assert not button(app, "live.analyze_button").disabled
    # The log names the error, but not its message, which can hold the visitor's text.
    assert "ValueError" in caplog.text
    assert KEY not in caplog.text
    assert SCENARIO not in caplog.text

    fake.replies = [DIAGNOSIS, REPORT]
    analyze(app)
    assert not app.error
    assert len(app.get("download_button")) == 2


@pytest.mark.expects_app_error
def test_an_unexpected_error_in_stage_2_keeps_the_diagnosis(fake: FakeProvider) -> None:
    fake.replies = [DIAGNOSIS, ValueError("bug")]

    app = analyze(live_app())

    assert [error.value for error in app.error] == [t("errors.llm.unexpected")]
    assert LIVE_BADGE in markdown_text(app)
    assert not button(app, "live.retry_button").disabled


@pytest.mark.expects_app_error
def test_an_unexpected_error_in_a_regeneration_keeps_the_report_and_the_feedback(
    fake: FakeProvider,
) -> None:
    app = full_report(fake)
    fake.replies = [ValueError("bug")]

    regenerate(app, ReportSection.STAKEHOLDER_UPDATES, "Shorter.")

    assert [error.value for error in app.error] == [t("errors.llm.unexpected")]
    assert len(app.get("download_button")) == 2
    assert feedback_box(app, ReportSection.STAKEHOLDER_UPDATES).value == "Shorter."


def test_retry_stays_on_the_model_the_run_started_with(fake: FakeProvider) -> None:
    fake.replies = [DIAGNOSIS, LLMError(LLMErrorKind.TIMEOUT)]
    app = analyze(live_app())
    app.selectbox(key="live_model").set_value(config.MODELS["anthropic"].alternatives[0]).run()
    fake.replies = [REPORT]

    button(app, "live.retry_button").click().run()

    assert not app.exception
    assert fake.models[-1] == config.MODELS["anthropic"].default


# Regeneration


UPDATES = REPORT["stakeholder_updates"] | {"executive": "Short and *direct*."}


def full_report(fake: FakeProvider) -> AppTest:
    fake.replies = [DIAGNOSIS, REPORT]
    app = analyze(live_app())
    fake.log.clear()
    fake.prompts.clear()
    return app


def feedback_box(app: AppTest, section: ReportSection) -> Any:
    label = t("regenerate.label", section=t(f"report_section.{section}"))
    return next(box for box in app.text_area if box.label == label)


def regenerate(app: AppTest, section: ReportSection, feedback: str) -> AppTest:
    feedback_box(app, section).input(feedback)
    app.button(key=f"regenerate_{section}").click().run()
    return app


def outdated_warnings(app: AppTest) -> list[str]:
    start = t("regenerate.outdated", sources="|", suggestion="").split("|")[0]
    return [warning.value for warning in app.warning if warning.value.startswith(start)]


def test_regeneration_shows_the_new_section_and_flags_nothing_for_updates(
    fake: FakeProvider,
) -> None:
    app = full_report(fake)
    fake.replies = [UPDATES]

    regenerate(app, ReportSection.STAKEHOLDER_UPDATES, "Make the exec update shorter.")

    assert not app.exception
    assert not app.error
    assert fake.log == ["call"], "one call, and the key isn't checked again"
    assert "Make the exec update shorter." in fake.prompts[0]
    assert "Short and *direct*." in [code.value for code in app.code]
    assert REPORT["stakeholder_updates"]["customer"] in [code.value for code in app.code]
    assert not outdated_warnings(app)
    assert feedback_box(app, ReportSection.STAKEHOLDER_UPDATES).value == ""


def test_regeneration_is_counted_under_the_hood(fake: FakeProvider) -> None:
    app = full_report(fake)
    fake.replies = [UPDATES]

    regenerate(app, ReportSection.STAKEHOLDER_UPDATES, "Shorter.")

    hood = [element.value for element in app.expander[-1].markdown]
    tokens = t("hood.token_counts", input=3 * CALL_INPUT_TOKENS, output=3 * CALL_OUTPUT_TOKENS)
    assert f"**{t('hood.tokens')}:** {tokens}" in hood
    assert f"**{t('hood.regenerations')}:** 1" in hood
    assert any(f"regenerate {config.PROMPT_VERSIONS['regenerate']}" in line for line in hood)


def test_regenerated_plan_flags_related_sections_until_dismissed(fake: FakeProvider) -> None:
    app = full_report(fake)
    fake.replies = [REPORT["recovery_plan"]]

    regenerate(app, ReportSection.RECOVERY_PLAN, "Fewer actions.")

    assert len(outdated_warnings(app)) == 2
    suggestion = t("regenerate.suggestion", sources=t("report_section.recovery_plan"))
    assert all(suggestion in warning for warning in outdated_warnings(app))
    app.button(key="dismiss_raci").click().run()
    assert len(outdated_warnings(app)) == 1


def test_human_adjusted_label_survives_regeneration(fake: FakeProvider) -> None:
    app = full_report(fake)
    note = next(box for box in app.text_input if box.key and "health_scope_note" in box.key)
    note.input("Agreed with the sponsor.")
    app.button(key="health_scope_apply").click().run()
    dimensions = REPORT["health"]
    fake.replies = [{name: {"score": 5, "rationale": "Rewritten."} for name in dimensions}]

    regenerate(app, ReportSection.HEALTH, "Be stricter.")

    captions = [caption.value for caption in app.caption]
    assert captions.count(r"Rewritten\.") == len(dimensions) - 1
    assert any("Agreed with the sponsor" in caption for caption in captions)


@pytest.mark.parametrize("kind", list(LLMErrorKind))
def test_failed_regeneration_keeps_the_report_and_the_feedback(
    fake: FakeProvider, kind: LLMErrorKind
) -> None:
    app = full_report(fake)
    before = [code.value for code in app.code]
    fake.replies = [LLMError(kind)]

    regenerate(app, ReportSection.STAKEHOLDER_UPDATES, "Shorter.")

    assert not app.exception
    assert [error.value for error in app.error] == [t(f"errors.llm.{kind}")]
    assert [code.value for code in app.code] == before
    assert feedback_box(app, ReportSection.STAKEHOLDER_UPDATES).value == "Shorter."

    fake.replies = [UPDATES]
    app.button(key="regenerate_stakeholder_updates").click().run()
    assert not app.error
    assert "Short and *direct*." in [code.value for code in app.code]


def test_blank_feedback_makes_no_call_and_says_so(fake: FakeProvider) -> None:
    app = full_report(fake)

    regenerate(app, ReportSection.RISKS, "  ")

    assert fake.log == []
    assert t("regenerate.empty") in [warning.value for warning in app.warning]


def test_regeneration_is_not_offered_on_a_sample(fake: FakeProvider) -> None:
    app = AppTest.from_file(str(APP), default_timeout=RUN_TIMEOUT_SECONDS).run()

    button(app, "analyze.button").click().run()

    assert app.get("download_button"), "a sample report is shown"
    assert not app.text_area


# An emptied key field


def test_regenerate_is_off_without_a_key_and_back_on_with_one(fake: FakeProvider) -> None:
    app = full_report(fake)

    app.text_input[0].input("").run()
    buttons = [app.button(key=f"regenerate_{section}") for section in ReportSection]
    assert all(b.disabled and b.help == t("live.needs_key") for b in buttons)

    app.text_input[0].input(KEY).run()
    assert not any(app.button(key=f"regenerate_{section}").disabled for section in ReportSection)


def test_retry_is_off_without_a_key(fake: FakeProvider) -> None:
    fake.replies = [DIAGNOSIS, LLMError(LLMErrorKind.TIMEOUT)]
    app = analyze(live_app())

    app.text_input[0].input("").run()

    assert not app.exception
    assert button(app, "live.retry_button").disabled


def test_report_survives_a_visit_to_the_samples_without_a_crash(fake: FakeProvider) -> None:
    app = full_report(fake)

    app.segmented_control(key="mode").set_value("demo").run()
    app.segmented_control(key="mode").set_value("live").run()

    assert not app.exception
    has_key = bool(app.text_input[0].value)
    assert app.button(key="regenerate_risks").disabled is not has_key
