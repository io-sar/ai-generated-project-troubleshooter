"""The Live mode form: provider, model, project type, the visitor's key and their scenario."""

from dataclasses import dataclass
from urllib.parse import urlsplit

import streamlit as st

from troubleshooter import config
from troubleshooter.domain.codes import ProjectType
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
        scenario: The visitor's text, at most `config.LIVE_MAX_CHARS` characters.
    """

    provider: str
    model: str
    project_type: ProjectType
    scenario: str


def key_notice() -> str:
    """Return the notice shown above the key field, naming the official app address."""
    address = urlsplit(config.OFFICIAL_APP_URL).netloc
    return t("live.key_notice", app_address=address, repo_url=config.REPO_URL)


def render_live_form() -> LiveRequest:
    """Draw the Live mode form with its trust notices and return the visitor's choices."""
    provider = st.selectbox(
        t("live.provider_label"),
        list(config.MODELS),
        index=0,
        format_func=lambda code: t(f"provider.{code}"),
    )
    model = st.selectbox(
        t("live.model_label"),
        config.MODELS[provider].all,
        index=0,
        format_func=lambda model_id: t(f"model.{model_id}"),
    )
    project_types = list(ProjectType)
    project_type = st.selectbox(
        t("live.project_type_label"),
        project_types,
        index=0,
        format_func=lambda code: t(f"project_type.{code}"),
    )
    # Notices sit above the field they're about, so the visitor reads them before typing.
    st.info(key_notice())
    st.text_input(t("live.key_label"), type="password", key=state.VISITOR_KEY_WIDGET)
    st.info(t("live.scenario_notice", provider=t(f"provider.{provider}")))
    scenario = st.text_area(t("live.scenario_label"), max_chars=config.LIVE_MAX_CHARS)
    return LiveRequest(provider, model, project_type, scenario)
