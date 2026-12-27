"""Shows a visitor's Live run: an error, the kept diagnosis with a retry, or the report."""

from datetime import UTC, datetime

import streamlit as st

from troubleshooter.domain.models import LiveRun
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
                args=("retry",),
            )
        render_under_the_hood(None, run.diagnosis, run.run)
        return
    # Edits are kept only in this session, never on disk, so say so before any editor.
    st.warning(t("edit.refresh_warning"))
    render_report(report, editable=True)
    render_downloads(live_export(run, report, datetime.now(UTC)), file_stem=LIVE_FILE_STEM)
    render_under_the_hood(report, run.diagnosis, run.run)
