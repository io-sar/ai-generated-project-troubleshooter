"""The Live mode form: provider, model, project type, the visitor's key and their scenario."""

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

import streamlit as st

from troubleshooter import config
from troubleshooter.domain.codes import ProjectType
from troubleshooter.domain.models import SCENARIO_MAX_CHARS
from troubleshooter.i18n import t
from troubleshooter.ui import state


@dataclass(frozen=True)
class LiveRequest:
    """What the visitor chose in the form. The key is left out on purpose: read it with
    `state.visitor_key()` only where it is needed, so it never travels in this object.

    Attributes:
        provider: Provider code, a key of `config.MODELS`.
        model: Model ID from that provider's curated list.
        project_type: The project type the visitor picked.
        scenario: The visitor's text, at most `SCENARIO_MAX_CHARS` characters.
    """

    provider: str
    model: str
    project_type: ProjectType
    scenario: str


def key_notice() -> str:
    """Return the notice shown above the key field, naming the official app address."""
    address = urlsplit(config.OFFICIAL_APP_URL).netloc
    return t("live.key_notice", app_address=address, repo_url=config.REPO_URL)


# Checks the visitor's key for a provider and model, and returns `state.KEY_CHECK_OK` or the
# error code. The page supplies it, because only the page may build a model client.
KeyChecker = Callable[[str, str], str]


def render_live_form(check_key: KeyChecker, *, busy: bool) -> LiveRequest:
    """Draw the Live mode form with its trust notices and return the visitor's choices.

    Args:
        check_key: Runs when the visitor clicks Check key. See `KeyChecker`.
        busy: A run is in progress. Every input is disabled, because in Streamlit a click
            during a run interrupts it. Each widget has a key, so its value survives.
    """
    provider = st.selectbox(
        t("live.provider_label"),
        list(config.MODELS),
        index=0,
        format_func=lambda code: t(f"provider.{code}"),
        on_change=state.clear_key_check,
        key="live_provider",
        disabled=busy,
    )
    model = st.selectbox(
        t("live.model_label"),
        config.MODELS[provider].all,
        index=0,
        format_func=lambda model_id: t(f"model.{model_id}"),
        on_change=state.clear_key_check,
        key="live_model",
        disabled=busy,
    )
    project_types = list(ProjectType)
    project_type = st.selectbox(
        t("live.project_type_label"),
        project_types,
        index=0,
        format_func=lambda code: t(f"project_type.{code}"),
        key="live_project_type",
        disabled=busy,
    )
    # Notices sit above the field they're about, so the visitor reads them before typing.
    st.info(key_notice())
    st.text_input(
        t("live.key_label"),
        type="password",
        key=state.VISITOR_KEY_WIDGET,
        on_change=state.clear_key_check,
        disabled=busy,
    )
    st.caption(t("live.key_help", url=config.API_KEY_PAGES[provider]))
    _render_key_check(provider, model, check_key, busy)
    st.info(t("live.scenario_notice", provider=t(f"provider.{provider}")))
    scenario = st.text_area(
        t("live.scenario_label"), max_chars=SCENARIO_MAX_CHARS, key="live_scenario", disabled=busy
    )
    ready = bool(state.visitor_key().strip()) and bool(scenario.strip())
    st.button(
        t("live.analyze_button"),
        type="primary",
        disabled=busy or not ready,
        on_click=state.request_live_action,
        args=(state.ANALYZE,),
    )
    return LiveRequest(provider, model, project_type, scenario)


def _render_key_check(provider: str, model: str, check_key: KeyChecker, busy: bool) -> None:
    has_key = bool(state.visitor_key().strip())
    if st.button(t("live.check_button"), disabled=busy or not has_key):
        with st.spinner(t("live.checking")):
            state.save_key_check(model, check_key(provider, model))
    outcome = state.key_check_outcome(model)
    if outcome == state.KEY_CHECK_OK:
        st.success(t("live.check_ok"))
    elif outcome is not None:
        st.error(t(f"errors.llm.{outcome}"))
