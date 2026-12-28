"""Shows a visitor's Live run: an error, the kept diagnosis with a retry, or the report.

Under each section of a Live report, the visitor can have it written again with feedback.
"""

from datetime import UTC, datetime
from typing import TypedDict

import streamlit as st

from troubleshooter.domain.codes import ReportSection
from troubleshooter.domain.models import FEEDBACK_MAX_CHARS, LiveRun
from troubleshooter.domain.triage import needs_report
from troubleshooter.i18n import t
from troubleshooter.ui import state
from troubleshooter.ui.report_view import (
    live_export,
    render_downloads,
    render_live_header,
    render_report,
    render_short_result,
    render_under_the_hood,
)

LIVE_FILE_STEM = "live"


def render_live_result(run: LiveRun | None, error: str | None) -> None:
    """Show the last Live action's error, if any, then the Live run, if there is one.

    The page draws this only when no run is in progress, so nothing here can interrupt one.

    Args:
        run: The Live run shown to the visitor, or None before the first one.
        error: The error code of the last Live action, or None if it worked.
    """
    if error is not None:
        st.error(t(f"errors.llm.{error}"))
    if run is None:
        return
    st.divider()
    render_live_header(run)
    report = state.shown_report()
    if report is None:
        if not needs_report(run.diagnosis):
            message = t(f"short.message.{run.diagnosis.classification}")
            render_short_result(run.diagnosis, message)
        else:
            render_short_result(run.diagnosis)
            # Stage 2 failed after the diagnosis was made; the diagnosis is kept.
            st.warning(t("live.report_missing"))
            st.button(
                t("live.retry_button"),
                on_click=state.request_live_action,
                args=(state.RETRY,),
                **_needs_key(),
            )
        render_under_the_hood(None, run.diagnosis, run.run)
        return
    # Edits are kept only in this session, never on disk, so say so before any editor.
    st.warning(t("edit.refresh_warning"))
    render_report(report, editable=True, after_section=render_regeneration)
    render_downloads(live_export(run, report, datetime.now(UTC)), file_stem=LIVE_FILE_STEM)
    render_under_the_hood(report, run.diagnosis, run.run)


class _KeyGate(TypedDict):
    disabled: bool
    help: str | None


def _needs_key() -> _KeyGate:
    """Button options that switch it off, and say why, while the key field is empty.

    The field empties when the visitor clears it or goes to the samples and back, while
    their report is still shown.
    """
    missing = not state.visitor_key().strip()
    return {"disabled": missing, "help": t("live.needs_key") if missing else None}


def render_regeneration(section: ReportSection) -> None:
    """Show the section's "may be out of date" flag, if any, and its feedback form."""
    name = t(f"report_section.{section}")
    sources = ", ".join(t(f"report_section.{source}") for source in state.outdated_by(section))
    if sources:
        suggestion = t("regenerate.suggestion", sources=sources)
        st.warning(t("regenerate.outdated", sources=sources, suggestion=suggestion))
        st.button(
            t("regenerate.dismiss", section=name),
            on_click=state.dismiss_outdated,
            args=(section,),
            key=f"dismiss_{section}",
        )
    asked = state.regeneration_request()
    # Only a failed request is still here when the report is drawn, so offer its text again.
    failed = asked is not None and asked.section is section
    feedback_key = state.editor_key(f"feedback_{section}")
    with (
        st.expander(t("regenerate.title", section=name), expanded=failed),
        st.form(f"regenerate_{section}_form", border=False),
    ):
        st.caption(t("regenerate.help"))
        st.text_area(
            t("regenerate.label", section=name),
            value=asked.feedback if asked is not None and failed else "",
            max_chars=FEEDBACK_MAX_CHARS,
            key=feedback_key,
        )
        clicked = st.form_submit_button(
            t("regenerate.button"),
            on_click=state.request_regeneration,
            args=(section, feedback_key),
            key=f"regenerate_{section}",
            **_needs_key(),
        )
        if clicked:
            # A click with feedback starts a run, so the report is only drawn without any.
            st.warning(t("regenerate.empty"))
