"""Main page: pick a sample, click Analyze, read the report. Live mode uses the visitor's text.

A link such as ``?sample=<id>`` opens that sample's report directly.

This page builds the model client from the visitor's key and passes it in, because `ui`
may not import `llm`. Errors cross back to `ui` as their codes only.
"""

import logging
import time
from datetime import UTC, datetime

import streamlit as st
from streamlit.elements.lib.mutable_status_container import StatusContainer

import troubleshooter
from troubleshooter import config
from troubleshooter.app_logging import log_unexpected
from troubleshooter.domain.models import LiveRun, LiveRunInfo, Report, Sample, Scenario
from troubleshooter.domain.triage import needs_report
from troubleshooter.engines.base import SectionRegenerator
from troubleshooter.engines.llm_engine import LLMEngine, Prompts
from troubleshooter.engines.prompts import load_prompts
from troubleshooter.engines.sample_engine import SampleFormatError, list_sample_ids, load_sample
from troubleshooter.i18n import current_language, t
from troubleshooter.llm import factory
from troubleshooter.llm.base import LLMClient, Provider, Usage
from troubleshooter.llm.errors import LLMError
from troubleshooter.ui import state
from troubleshooter.ui.live_form import LiveRequest, render_live_form
from troubleshooter.ui.live_view import render_live_result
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
    except Exception as error:
        log_unexpected("Key check", error)
        return state.UNEXPECTED_ERROR
    return state.KEY_CHECK_OK


def run_live_action(action: str, request: LiveRequest) -> None:
    """Do the pending Live action, then rerun so the form is enabled again.

    "analyze" checks the key if needed, diagnoses the scenario and, for a troubled project,
    writes the report. "retry" writes the report for the diagnosis already shown, and
    "regenerate" writes one section of the report again. The diagnosis is shown as soon as
    it exists, so it is kept if stage 2 fails.

    Any other exception is a bug in the app. It is caught here too, because the form is
    drawn disabled during the action and only the rerun enables it again.
    """
    kept = None if action == state.ANALYZE else state.shown_live_run()
    # A run stays on the model it started with, so "Under the hood" names the right one even
    # if the visitor has since picked another in the form.
    provider, model = (
        (request.provider, request.model) if kept is None else (kept.run.provider, kept.run.model)
    )
    error: str | None = None
    try:
        # A run also stays in its language, so a report never mixes two.
        language = current_language().value if kept is None else kept.run.language
        prompts = load_prompts(language=language)
        with st.status(t("live.running")) as status:
            # Inside the try, because building the client refuses another provider's key.
            client = factory.create_client(Provider(provider), state.visitor_key().strip(), model)
            engine = LLMEngine(client, prompts)
            ensure_key_checked(client, model, status)
            if action == state.REGENERATE:
                regenerate_section(engine, client, prompts, status)
            else:
                run = kept or diagnose(engine, client, prompts, request, language, status)
                if needs_report(run.diagnosis):
                    write_report(engine, client, run, status)
            status.update(label=t("live.done"), state="complete")
    except LLMError as failure:
        error = failure.kind.value
    except Exception as failure:
        log_unexpected(f"Live action {action}", failure)
        error = state.UNEXPECTED_ERROR
    state.finish_live_action(error)
    st.rerun()


def ensure_key_checked(client: LLMClient, model: str, status: StatusContainer) -> None:
    """Run the free key check first, unless this key already passed it for `model`."""
    if state.key_check_outcome(model) == state.KEY_CHECK_OK:
        return
    status.write(t("live.step_key"))
    try:
        client.check_access()
    except LLMError as failure:
        state.save_key_check(model, failure.kind.value)
        raise
    state.save_key_check(model, state.KEY_CHECK_OK)


def diagnose(
    engine: LLMEngine,
    client: LLMClient,
    prompts: Prompts,
    request: LiveRequest,
    language: str,
    status: StatusContainer,
) -> LiveRun:
    """Run stage 1, show its diagnosis as a new Live run, and return that run."""
    status.write(t("live.step_diagnose"))
    scenario = Scenario(project_type=request.project_type, text=request.scenario)
    started = time.monotonic()
    diagnosis = engine.diagnose(scenario)
    usage = client.usage()
    run = LiveRun(
        scenario=scenario,
        diagnosis=diagnosis,
        run=LiveRunInfo(
            provider=request.provider,
            model=request.model,
            language=language,
            prompt_versions=prompt_versions(prompts),
            ran_at=datetime.now(UTC),
            diagnose_ms=elapsed_ms(started),
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
        ),
    )
    state.show_live_run(run)
    return run


def write_report(
    engine: LLMEngine, client: LLMClient, run: LiveRun, status: StatusContainer
) -> None:
    """Run stage 2 for `run` and show the run with its report."""
    status.write(t("live.step_generate"))
    before = client.usage()
    started = time.monotonic()
    report = engine.generate(run.scenario, run.diagnosis)
    after = client.usage()
    info = add_tokens(run.run, before, after).model_copy(
        update={"generate_ms": elapsed_ms(started)}
    )
    state.show_live_run(run.model_copy(update={"report": report, "run": info}))


def regenerate_section(
    regenerator: SectionRegenerator, client: LLMClient, prompts: Prompts, status: StatusContainer
) -> None:
    """Write the requested section again with the visitor's feedback, and show the result."""
    run, report, asked = regeneration_input()
    status.write(t("live.step_regenerate", section=t(f"report_section.{asked.section}")))
    before = client.usage()
    regenerated = regenerator.regenerate(
        run.scenario, run.diagnosis, report, asked.section, asked.feedback
    )
    versions = run.run.prompt_versions | {prompts.regenerate.id: prompts.regenerate.version}
    info = add_tokens(run.run, before, client.usage()).model_copy(
        update={"prompt_versions": versions, "regenerations": run.run.regenerations + 1}
    )
    state.save_regeneration(asked.section, regenerated, info)


def regeneration_input() -> tuple[LiveRun, Report, state.RegenerationRequest]:
    """Return the run, its report with the visitor's edits, and what they asked for."""
    run, report, asked = state.shown_live_run(), state.shown_report(), state.regeneration_request()
    if run is None or report is None or asked is None:
        raise LookupError("There is no Live report section to regenerate")
    return run, report, asked


def add_tokens(info: LiveRunInfo, before: Usage, after: Usage) -> LiveRunInfo:
    """Return the run's details with the tokens used between two readings added."""
    return info.model_copy(
        update={
            "input_tokens": info.input_tokens + after.input_tokens - before.input_tokens,
            "output_tokens": info.output_tokens + after.output_tokens - before.output_tokens,
        }
    )


def prompt_versions(prompts: Prompts) -> dict[str, str]:
    return {prompt.id: prompt.version for prompt in prompts.pipeline}


def elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def show_live_mode() -> None:
    """Draw the Live form, do the pending action if there is one, and show the result."""
    action = state.pending_live_action()
    request = render_live_form(check_key, busy=action is not None)
    if action is not None:
        run_live_action(action, request)
    render_live_result(state.shown_live_run(), state.live_error())


def show_samples() -> None:
    """Draw the sample picker and the report of the chosen sample."""
    samples = available_samples()
    if not samples:
        st.error(t("errors.no_samples"))
        return

    requested = st.query_params.get("sample")
    if requested is not None and requested not in samples:
        st.warning(t("errors.sample_not_found"))

    ids = list(samples)
    chosen = st.selectbox(
        t("analyze.sample_label"),
        ids,
        index=ids.index(requested) if requested in samples else 0,
        format_func=lambda sample_id: samples[sample_id].title,
        # Without a key, the translated label is the widget's identity, so a language switch
        # would reset the choice.
        key="sample",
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
# The page ends normally, without st.stop(), because `update_link` runs after it and Streamlit
# ignores address changes once a run has been stopped.
if mode == "live":
    show_live_mode()
else:
    show_samples()
