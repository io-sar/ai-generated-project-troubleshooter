"""The language switch, and the ``lang`` part of shared links.

The choice lives in the visitor's own session. The link is only read when a session starts;
after that the switch decides, and the link follows it so it can be shared.
"""

import streamlit as st

from troubleshooter.i18n import DEFAULT_LANGUAGE, Language, current_language, set_language, t

LANGUAGE_WIDGET = "language"
_LINK_PARAM = "lang"
_LAST_LANGUAGE_KEY = "last_language"
# Dropdowns whose options are translated, by widget key.
_TRANSLATED_CHOICES = ("live_provider", "live_model", "live_project_type")


def apply_language() -> None:
    """Set this run's language. Call it before anything on the page uses `t()`."""
    if LANGUAGE_WIDGET not in st.session_state:
        st.session_state[LANGUAGE_WIDGET] = _parse(st.query_params.get(_LINK_PARAM)).value
    language = _parse(st.session_state[LANGUAGE_WIDGET])
    set_language(language)
    if st.session_state.get(_LAST_LANGUAGE_KEY, language) != language:
        _resend_choices()
    st.session_state[_LAST_LANGUAGE_KEY] = language


def update_link() -> None:
    """Make the page's address match the language. Call it once the page has run.

    On Streamlit Cloud the app runs inside an outer page, whose address the visitor sees.
    After `st.navigation`, that page writes its address again from the last one it drew. A
    change sent at about the same moment is lost, so this one is sent well after it.
    """
    language = current_language()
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


def _resend_choices() -> None:
    """Make the browser show each choice's label in the new language.

    A browser holds a dropdown's choice by its label. Left with the old language's label, it
    would send that back on the next action, and Streamlit would reset the choice to the
    first option. Setting the value from code sends the browser the new label.
    """
    for key in _TRANSLATED_CHOICES:
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]


def _parse(code: str | None) -> Language:
    """Return the language for a code, or the default for an unknown one."""
    try:
        return Language(code or DEFAULT_LANGUAGE)
    except ValueError:
        return DEFAULT_LANGUAGE
