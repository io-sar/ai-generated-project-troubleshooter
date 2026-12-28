"""The language switch, and the ``lang`` part of shared links.

The choice lives in the visitor's own session. The link is only read when a session starts;
after that the switch decides, and the link follows it so it can be shared.
"""

import streamlit as st

from troubleshooter.i18n import DEFAULT_LANGUAGE, Language, set_language, t

LANGUAGE_WIDGET = "language"
_LINK_PARAM = "lang"


def apply_language() -> None:
    """Set this run's language. Call it before anything on the page uses `t()`."""
    if LANGUAGE_WIDGET not in st.session_state:
        st.session_state[LANGUAGE_WIDGET] = _parse(st.query_params.get(_LINK_PARAM)).value
    language = _parse(st.session_state[LANGUAGE_WIDGET])
    set_language(language)
    if language is not DEFAULT_LANGUAGE:
        st.query_params[_LINK_PARAM] = language.value
    elif _LINK_PARAM in st.query_params:
        del st.query_params[_LINK_PARAM]


def render_language_switch(*, busy: bool) -> None:
    """Show the switch. It is off while `busy`, because a click would restart a Live run."""
    st.segmented_control(
        t("language.label"),
        [language.value for language in Language],
        required=True,
        format_func=lambda code: t(f"language.{code}"),
        key=LANGUAGE_WIDGET,
        label_visibility="collapsed",
        disabled=busy,
    )


def _parse(code: str | None) -> Language:
    """Return the language for a code, or the default for an unknown one."""
    try:
        return Language(code or DEFAULT_LANGUAGE)
    except ValueError:
        return DEFAULT_LANGUAGE
