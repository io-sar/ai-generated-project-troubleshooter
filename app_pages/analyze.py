"""Main page: pick a sample, click Analyze, read the report. Live mode uses the visitor's text.

A link such as ``?sample=<id>`` opens that sample's report directly.

This page builds the model client from the visitor's key and passes it in, because `ui`
may not import `llm`. Errors cross back to `ui` as their codes only.
"""

import logging
from datetime import UTC, datetime

import streamlit as st

import troubleshooter
from troubleshooter import config
from troubleshooter.domain.models import Sample
from troubleshooter.engines.sample_engine import SampleFormatError, list_sample_ids, load_sample
from troubleshooter.i18n import t
from troubleshooter.llm import factory
from troubleshooter.llm.base import Provider
from troubleshooter.llm.errors import LLMError
from troubleshooter.ui import state
from troubleshooter.ui.live_form import render_live_form
from troubleshooter.ui.report_view import (
    render_changes,
    render_comparison,
    render_downloads,
    render_report,
    render_report_header,
    render_short_result,
    render_under_the_hood,
    sample_export,
)

# Streamlit runs pages as "__main__", so name the logger to place it under the project's.
logger = logging.getLogger("troubleshooter.app")


def available_samples() -> dict[str, Sample]:
    """Load every sample, skipping broken ones so one bad file can't take the page down."""
    samples: dict[str, Sample] = {}
    for sample_id in list_sample_ids(config.SAMPLES_DIR):
        try:
            samples[sample_id] = load_sample(config.SAMPLES_DIR, sample_id)
        except SampleFormatError as error:
            # The message names the file only, never its contents.
            logger.error("Skipping sample %r: %s", sample_id, error)
    return samples


def check_key(provider: str, model: str) -> str:
    """Check the visitor's key with `model`. Returns the outcome code for `ui`.

    A new client is built for each check and never kept, so the key stays in session state.
    """
    try:
        factory.create_client(Provider(provider), state.visitor_key().strip(), model).check_access()
    except LLMError as error:
        return error.kind.value
    return state.KEY_CHECK_OK


st.title(t("app.title"))
st.caption(t("app.version", version=troubleshooter.__version__))

mode = st.segmented_control(
    t("mode.label"),
    ["demo", "live"],
    default="demo",
    required=True,
    format_func=lambda option: t(f"mode.{option}"),
    key="mode",
)
if mode == "live":
    # TODO(#85): add Analyze and run the Live pipeline. Until then the form only collects input.
    render_live_form(check_key)
    st.stop()

samples = available_samples()
if not samples:
    st.error(t("errors.no_samples"))
    st.stop()

requested = st.query_params.get("sample")
if requested is not None and requested not in samples:
    st.warning(t("errors.sample_not_found"))

ids = list(samples)
chosen = st.selectbox(
    t("analyze.sample_label"),
    ids,
    index=ids.index(requested) if requested in samples else 0,
    format_func=lambda sample_id: samples[sample_id].title,
)

if st.button(t("analyze.button"), type="primary"):
    state.show_sample(samples[chosen])
    st.query_params["sample"] = chosen
elif requested in samples:
    shown = state.shown_sample()
    if shown is None or shown.id != requested:
        state.show_sample(samples[requested])

shown = state.shown_sample()
report = state.shown_report()
if shown is not None:
    st.divider()
    render_report_header(shown)
if shown is not None and (report is None or shown.draft is None):
    # A project that needed no full report, such as a healthy one, gets a short result.
    render_short_result(shown.diagnosis)
    render_changes(shown)
    render_under_the_hood(None, shown.diagnosis, shown.run)
    st.page_link(config.HOW_BUILT_PAGE, label=t("how.link"))
elif shown is not None and report is not None and shown.draft is not None:
    view = st.segmented_control(
        t("view.label"),
        ["final", "compare"],
        default="final",
        required=True,
        format_func=lambda option: t(f"view.{option}"),
        key="report_view",
    )
    # The final version, with the visitor's edits, is the main report and the only one they
    # can edit; the AI draft is there to compare.
    if view == "compare":
        render_comparison(shown, shown.draft, report)
    else:
        # Edits are kept only in this session, never on disk, so say so before any editor.
        st.warning(t("edit.refresh_warning"))
        render_report(report, editable=True)
    render_downloads(sample_export(shown, report, datetime.now(UTC)), file_stem=shown.id)
    render_under_the_hood(report, shown.diagnosis, shown.run)
    # After the report, so a reader sees the result first and the build story last.
    st.page_link(config.HOW_BUILT_PAGE, label=t("how.link"))
