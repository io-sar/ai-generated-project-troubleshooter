"""Model and visitor text shows as plain text on screen (threat T5).

AppTest shows what the app sends to the browser, not what the browser draws. So these tests
look for Markdown that a browser would turn into a link, an image or HTML.
"""

import copy
import re
from collections.abc import Iterator
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from tests.export.test_export_escaping import PAYLOAD, poison
from troubleshooter.i18n import t
from troubleshooter.llm import factory
from troubleshooter.llm.errors import LLMError, LLMErrorKind

from .test_live_run import DIAGNOSIS, REPORT, FakeProvider, analyze, live_app

HOST = "evil.example"
# Elements whose content Streamlit never reads as Markdown.
PLAIN_TYPES = {"code", "text", "dataframe", "json", "text_area", "text_input"}
MARKDOWN_TYPES = {
    "markdown",
    "caption",
    "title",
    "header",
    "subheader",
    "info",
    "warning",
    "error",
    "success",
}
_LIVE_SYNTAX = re.compile(r"(?<!\\)\]\(|(?<!\\)<\w")
# Addresses the browser links by itself. It looks at the text after escapes are resolved.
_AUTOLINK = re.compile(r"https?://|www\.|\w@[-\w]+\.", re.IGNORECASE)


def is_live(markdown: str) -> bool:
    """True if a browser would show a link, an image or HTML for this Markdown."""
    unescaped = re.sub(r"\\(.)", r"\1", markdown)
    return bool(_LIVE_SYNTAX.search(markdown) or _AUTOLINK.search(unescaped))


def hostile_elements(app: AppTest) -> Iterator[tuple[str, Any]]:
    """Every element on the page that holds the payload, with its type."""
    for element in app.main:
        proto = getattr(element, "proto", None)
        if proto is not None and "evil" in str(proto):
            yield str(element.type), element


def assert_all_plain(app: AppTest) -> set[str]:
    """Fail if hostile text could render as anything but text. Returns the types that hold it."""
    seen = set()
    for kind, element in hostile_elements(app):
        seen.add(kind)
        if kind in PLAIN_TYPES:
            continue
        assert kind in MARKDOWN_TYPES, f"hostile text in an unchecked {kind} element"
        assert not is_live(element.value), f"live markup in a {kind} element"
    return seen


def hostile_diagnosis(classification: str = "troubled") -> dict[str, Any]:
    data: dict[str, Any] = poison(copy.deepcopy(DIAGNOSIS))
    return data | {"classification": classification, "things_to_watch": [PAYLOAD]}


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> FakeProvider:
    fake = FakeProvider()
    monkeypatch.setattr(factory, "create_client", fake.create_client)
    return fake


@pytest.mark.parametrize(
    "markdown",
    [
        "[click](http://evil.example)",
        "![x](/evil.example/t.png)",
        "<script>alert(1)</script>",
        r"\[click\]\(http\://evil\.example\)",
        r"www\.evil\.example",
        r"me@evil\.example",
    ],
)
def test_the_check_catches_live_markup(markdown: str) -> None:
    assert is_live(markdown)


def test_hostile_live_report_shows_as_plain_text(provider: FakeProvider) -> None:
    provider.replies = [hostile_diagnosis(), poison(copy.deepcopy(REPORT))]

    app = analyze(live_app(scenario=PAYLOAD))

    assert not app.exception
    assert app.get("download_button"), "the full report is shown"
    seen = assert_all_plain(app)
    assert {"markdown", "caption", "text", "code", "dataframe", "json"} <= seen


@pytest.mark.parametrize("classification", ["healthy", "too_thin", "off_topic"])
def test_hostile_short_result_shows_as_plain_text(
    provider: FakeProvider, classification: str
) -> None:
    provider.replies = [hostile_diagnosis(classification)]

    app = analyze(live_app(scenario=PAYLOAD))

    assert not app.exception
    assert "markdown" in assert_all_plain(app)


def test_hostile_note_and_feedback_show_as_plain_text(provider: FakeProvider) -> None:
    provider.replies = [DIAGNOSIS, REPORT]
    app = analyze(live_app())
    note = next(box for box in app.text_input if box.key and "health_scope_note" in box.key)
    note.input(PAYLOAD)
    app.button(key="health_scope_apply").click().run()
    provider.replies = [LLMError(LLMErrorKind.TIMEOUT)]
    app.text_area(key=next(b.key for b in app.text_area if b.key and "_raci" in b.key)).input(
        PAYLOAD
    )
    app.button(key="regenerate_raci").click().run()

    assert not app.exception
    # The note is a caption, and the failed request's feedback is back in its box.
    assert {"caption", "text_area"} <= assert_all_plain(app)


def test_hostile_role_name_is_plain_text_in_the_edit_error(provider: FakeProvider) -> None:
    report = poison(copy.deepcopy(REPORT))
    # A role listed twice gives a cell with two codes, which can't be applied as it is.
    report["raci"][0]["assignments"] = [
        {"role": PAYLOAD, "code": "R"},
        {"role": PAYLOAD, "code": "A"},
    ]
    provider.replies = [hostile_diagnosis(), report]
    app = analyze(live_app())

    app.button(key="raci_apply").click().run()

    assert not app.exception
    start = t("edit.rejected", row=1, column="|").split("|")[0]
    assert any(error.value.startswith(start) for error in app.error)
    assert "error" in assert_all_plain(app)
