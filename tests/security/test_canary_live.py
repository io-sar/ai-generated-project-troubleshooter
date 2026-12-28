"""The visitor's key stays in the key field, on every Live mode screen (threats T7 and T8).

The page runs with the real factory and adapter. Only the network is replaced, so the key
travels the same path a visitor's key does.
"""

import json
import logging
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest
from streamlit.testing.v1 import AppTest

from troubleshooter.i18n import t
from troubleshooter.llm import factory
from troubleshooter.ui import live_view, report_view
from troubleshooter.ui.state import VISITOR_KEY_WIDGET

from .test_canary_key import CANARY_KEY, CASES, message

APP = Path(__file__).parents[2] / "streamlit_app.py"
FIXTURES = Path(__file__).parents[1] / "llm" / "fixtures" / "anthropic"
RUN_TIMEOUT_SECONDS = 30
# A key check returns no model answer, so it can't fail the ways an answer can.
ANSWER_ONLY = {"refusal", "truncated", "invalid output"}
FAILURES = [
    (stage, case)
    for stage in ("check", "call")
    for case in CASES
    if case != "success" and not (stage == "check" and case in ANSWER_ONLY)
]
OPENAI_STYLE_KEY = "sk-proj-canary-canary-canary"
CANARY_SCENARIO = "scenario-canary-unexpected-4c2e"


def recorded(case: str) -> dict[str, Any]:
    body: dict[str, Any] = json.loads((FIXTURES / f"{case}.json").read_text("utf-8"))["body"]
    return body


def answer(case: str) -> dict[str, Any]:
    text = "".join(b["text"] for b in recorded(case)["content"] if b["type"] == "text")
    data: dict[str, Any] = json.loads(text)
    return data


class FakeAnthropic:
    """Answers the page's requests, and records the key each one carried.

    `failing` names a case from `CASES` for one kind of request: "check" or "call".
    """

    def __init__(self) -> None:
        self.failing: dict[str, str] = {}
        self.keys: list[str] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        key = request.headers["authorization"].removeprefix("Bearer ")
        self.keys.append(key)
        kind = "check" if request.method == "GET" else "call"
        if kind in self.failing:
            return CASES[self.failing[kind]](request)
        if kind == "check":
            return httpx2.Response(200, json=recorded("key-check-success"))
        sent = request.content.decode()
        if "stakeholder_updates" not in json.dumps(json.loads(sent)["output_config"]):
            return httpx2.Response(200, json=message(json.dumps(answer("diagnosis-success"))))
        report = answer("report-success-claude-haiku-5-5")
        # Tells the two visitors' reports apart, without the key itself.
        report["stakeholder_updates"]["executive"] = f"Report for {owner(key)}"
        return httpx2.Response(200, json=message(json.dumps(report)))


def owner(key: str) -> str:
    return f"visitor-{key[-4:]}"


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> FakeAnthropic:
    fake = FakeAnthropic()
    real_sdk = anthropic.Anthropic

    def sdk_with_mock_network(**kwargs: Any) -> anthropic.Anthropic:
        client = httpx2.Client(transport=httpx2.MockTransport(fake))
        return real_sdk(**kwargs, http_client=client)

    monkeypatch.setattr(anthropic, "Anthropic", sdk_with_mock_network)
    return fake


@pytest.fixture
def downloads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What each download holds. AppTest can't read it, so this wraps the renderers."""
    outputs: list[str] = []
    for name in ("render_markdown", "render_html"):
        real = getattr(report_view, name)

        def spy(data: Any, real: Any = real) -> str:
            outputs.append(real(data))
            return outputs[-1]

        monkeypatch.setattr(report_view, name, spy)
    return outputs


def visit(key: str, scenario: str = "Our launch keeps slipping.") -> AppTest:
    app = AppTest.from_file(str(APP), default_timeout=RUN_TIMEOUT_SECONDS).run()
    app.segmented_control(key="mode").set_value("live").run()
    app.text_input(key=VISITOR_KEY_WIDGET).input(key).run()
    app.text_area(key="live_scenario").input(scenario).run()
    return app


def click(app: AppTest, label_key: str) -> AppTest:
    next(b for b in app.button if b.label == t(label_key)).click().run()
    return app


def dump(app: AppTest) -> str:
    """Everything the page sent to the browser, plus the session except the key field."""
    elements = [
        f"{element.type}: {getattr(element, 'proto', '')}"
        for part in (app.main, app.sidebar)
        for element in part
    ]
    # AppTest offers no public way to list the session, so this reads its inner state.
    state = app.session_state._state.filtered_state
    session = [f"{name}: {value!r}" for name, value in state.items() if name != VISITOR_KEY_WIDGET]
    return "\n".join([*elements, *session, repr(dict(app.query_params))])


def test_key_is_nowhere_but_its_field_after_a_full_run(
    server: FakeAnthropic, downloads: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    app = click(visit(CANARY_KEY), "live.analyze_button")

    assert not app.exception
    assert app.session_state[VISITOR_KEY_WIDGET] == CANARY_KEY
    assert set(server.keys) == {CANARY_KEY}, "the run used the visitor's key"
    assert len(app.get("download_button")) == 2 and len(downloads) >= 2
    shown = dump(app)
    # Proves the dump reaches both the page and the session.
    assert shown.count(f"Report for {owner(CANARY_KEY)}") >= 2
    for text in (shown, *downloads, caplog.text):
        assert CANARY_KEY not in text


@pytest.mark.parametrize(("stage", "case"), FAILURES)
def test_no_failure_message_holds_the_key(
    server: FakeAnthropic, caplog: pytest.LogCaptureFixture, stage: str, case: str
) -> None:
    caplog.set_level(logging.INFO)
    server.failing[stage] = case

    app = click(visit(CANARY_KEY), "live.analyze_button")

    assert not app.exception
    assert app.error, "the failure is shown"
    assert CANARY_KEY not in dump(app) + caplog.text


@pytest.mark.expects_app_error
def test_a_bug_in_the_key_check_logs_no_key_or_scenario(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(provider: str, api_key: str, model: str) -> None:
        raise ValueError(f"bug with {api_key} and {CANARY_SCENARIO}")

    monkeypatch.setattr(factory, "create_client", broken)

    app = click(visit(CANARY_KEY, CANARY_SCENARIO), "live.check_button")

    # Streamlit logs the full traceback of any exception that gets this far.
    assert not app.exception
    assert [error.value for error in app.error] == [t("errors.llm.unexpected")]
    assert "ValueError" in caplog.text and "analyze.py:check_key:" in caplog.text
    assert CANARY_KEY not in dump(app) + caplog.text
    assert CANARY_SCENARIO not in caplog.text


@pytest.mark.expects_app_error
def test_a_bug_while_drawing_the_page_logs_no_key_or_scenario(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    app = visit(CANARY_KEY, CANARY_SCENARIO)

    def broken(run: object, error: object) -> None:
        raise ValueError(f"bug with {CANARY_KEY} and {CANARY_SCENARIO}")

    monkeypatch.setattr(live_view, "render_live_result", broken)
    app.run()

    assert not app.exception
    assert [error.value for error in app.error] == [t("errors.unexpected")]
    assert "ValueError" in caplog.text and "test_canary_live.py:broken:" in caplog.text
    assert CANARY_KEY not in dump(app) + caplog.text
    assert CANARY_SCENARIO not in caplog.text


@pytest.mark.parametrize("button", ["live.check_button", "live.analyze_button"])
def test_another_providers_key_is_refused_without_showing_or_sending_it(
    server: FakeAnthropic, caplog: pytest.LogCaptureFixture, button: str
) -> None:
    app = click(visit(OPENAI_STYLE_KEY), button)

    assert not app.exception
    assert app.error
    assert server.keys == []
    assert OPENAI_STYLE_KEY not in dump(app) + caplog.text


def test_two_visitors_never_see_each_others_key_scenario_or_report(
    server: FakeAnthropic,
) -> None:
    visitors = {
        "sk-ant-canary-first-aaaa": "Scenario of the first visitor.",
        "sk-ant-canary-second-bbbb": "Scenario of the second visitor.",
    }
    # Both fill in the form before either runs, so the sessions overlap.
    apps = {key: visit(key, scenario) for key, scenario in visitors.items()}
    for key, app in apps.items():
        server.keys.clear()
        click(app, "live.analyze_button")
        assert set(server.keys) == {key}
    for app in apps.values():
        app.run()

    for key, app in apps.items():
        assert not app.exception
        assert app.session_state[VISITOR_KEY_WIDGET] == key
        shown = dump(app)
        assert visitors[key] in shown and f"Report for {owner(key)}" in shown
        (other,) = set(visitors) - {key}
        for secret in (other, visitors[other], f"Report for {owner(other)}"):
            assert secret not in shown
