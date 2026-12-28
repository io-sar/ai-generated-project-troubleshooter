"""Report display. Shows data only; every calculation lives in `domain`.

Report text may come from a model, so it is shown with `plain()` or in a dataframe,
never as Markdown or HTML.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

import streamlit as st

from troubleshooter import config
from troubleshooter.domain.codes import (
    Dimension,
    EscalationLevel,
    HealthLabel,
    InputClassification,
    RaciCode,
    ReportSection,
    ReportSource,
)
from troubleshooter.domain.models import (
    DecisionMemo,
    Diagnosis,
    DimensionHealth,
    HealthScores,
    LiveRun,
    LiveRunInfo,
    RaciRow,
    Report,
    Risk,
    RunInfo,
    Sample,
    Sprint,
    StakeholderUpdates,
)
from troubleshooter.domain.raci import codes_by_role, roles_in_order, rows_without_one_accountable
from troubleshooter.domain.recording import recorded_with_default_model
from troubleshooter.domain.scoring import (
    dimension_scores,
    label_for,
    overall_label,
    overall_score,
    risk_score,
    suggested_escalation,
)
from troubleshooter.export.markdown import escape_markdown as plain
from troubleshooter.export.renderer import (
    ExportInput,
    TrustedMarkdown,
    key_points_with_coverage,
    render_html,
    render_markdown,
)
from troubleshooter.i18n import Language, current_language, t, using_language
from troubleshooter.ui import state
from troubleshooter.ui.state import EditRejected, RaciEdit

# The recorded samples were written in English and aren't translated.
SAMPLE_LANGUAGE = Language.EN

BadgeColor = Literal["green", "blue", "orange", "red"]

_SOURCE_COLORS: dict[ReportSource, BadgeColor] = {
    ReportSource.RECORDED: "green",
    ReportSource.LIVE: "blue",
}

_LABEL_COLORS: dict[HealthLabel, BadgeColor] = {
    HealthLabel.GOOD: "green",
    HealthLabel.PROBLEMATIC: "orange",
    HealthLabel.AT_RISK: "red",
}


def render_badge(source: ReportSource) -> None:
    """Show what the report is, as text and colour together."""
    st.badge(t(f"badge.{source}"), color=_SOURCE_COLORS[source])


def render_report_header(sample: Sample) -> None:
    """Show the badge, the sample's title, its scenario and its key points."""
    render_badge(sample.badge)
    if current_language() is not SAMPLE_LANGUAGE:
        st.info(t("notice.sample_language"))
    if recorded_with_default_model(sample.run, config.DEFAULT_MODELS):
        st.caption(t("badge.default_model_note", model=plain(sample.run.model)))
    st.header(sample.title, anchor=False)
    st.subheader(t("report.scenario"), anchor=False)
    st.text(sample.scenario.text)
    if sample.scenario.key_points:
        st.subheader(t("report.key_points"), anchor=False)
        pairs = key_points_with_coverage(sample.scenario.key_points, sample.covered_by)
        st.markdown("\n".join(key_point_line(point, where) for point, where in pairs))


def render_live_header(run: LiveRun) -> None:
    """Show the Live badge, a fixed title and the visitor's scenario as plain text.

    A notice explains an analysis that isn't in the selected language, which happens when
    the visitor switches language after the run.
    """
    render_badge(ReportSource.LIVE)
    written_in, selected = Language(run.run.language), current_language()
    if written_in is not selected:
        names = {
            "written_in": t(f"notice.language_name.{written_in}"),
            "selected": t(f"notice.language_name.{selected}"),
        }
        st.info(t("notice.live_language", **names))
    st.header(t("live.report_title"), anchor=False)
    st.subheader(t("report.scenario"), anchor=False)
    st.text(run.scenario.text)


def key_point_line(point: str, where: str | None) -> str:
    """Return one key point as a Markdown list item, with where the report covers it."""
    line = f"- {plain(point)}"
    return f"{line} *({t('report.covered_by', where=plain(where))})*" if where else line


def render_changes(sample: Sample) -> None:
    """Show the author's "What I changed" note."""
    st.subheader(t("compare.changes"), anchor=False)
    # The note is the author's own text from the repo, so Markdown is allowed; HTML never is.
    st.markdown(sample.changes)


def render_short_result(diagnosis: Diagnosis, message: str | None = None) -> None:
    """Show the short result for a project that got no full report, such as a healthy one.

    The diagnosis's summary and things to watch are the whole result. A sample adds the
    author's note after it, with `render_changes`.

    Args:
        diagnosis: The stage 1 diagnosis to show.
        message: Catalog text shown under the heading, such as what to do next.
    """
    st.subheader(t(f"input_classification.{diagnosis.classification}"), anchor=False)
    if message is not None:
        st.info(message)
    st.markdown(plain(diagnosis.summary))
    # Text that isn't about a project has nothing to watch, whatever the model listed.
    off_topic = diagnosis.classification is InputClassification.OFF_TOPIC
    if diagnosis.things_to_watch and not off_topic:
        too_thin = diagnosis.classification is InputClassification.TOO_THIN
        title = t("short.helpful_details" if too_thin else "short.things_to_watch")
        st.markdown(f"**{title}**")
        st.markdown("\n".join(f"- {plain(item)}" for item in diagnosis.things_to_watch))


def render_comparison(sample: Sample, draft: Report, final: Report) -> None:
    """Show the "What I changed" note, then the AI draft and the final version side by side.

    `final` is the final version with any of the visitor's edits, shown read-only here.
    Streamlit stacks the two columns on narrow screens, so phones read them one after
    the other.
    """
    render_changes(sample)
    draft_column, final_column = st.columns(2)
    with draft_column:
        st.header(t("compare.draft"), anchor=False)
        # Read-only by design: the draft records what the AI produced.
        render_report(draft)
    with final_column:
        st.header(t("compare.final"), anchor=False)
        render_report(final)


def render_report(
    report: Report,
    *,
    editable: bool = False,
    after_section: Callable[[ReportSection], None] = lambda section: None,
) -> None:
    """Show every report section, in reading order.

    Args:
        report: The report to show.
        editable: True only for the final version: the AI draft is never edited.
        after_section: Draws extra controls under each section, such as Live mode's
            regenerate form.
    """
    render_health(report.health, editable=editable)
    after_section(ReportSection.HEALTH)
    if editable:
        render_risk_editor(report.risks)
    else:
        render_risks(report.risks)
    after_section(ReportSection.RISKS)
    render_recovery_plan(report)
    after_section(ReportSection.RECOVERY_PLAN)
    render_stakeholder_updates(report.stakeholder_updates)
    after_section(ReportSection.STAKEHOLDER_UPDATES)
    render_decision_memo(report.decision_memo)
    after_section(ReportSection.DECISION_MEMO)
    if editable:
        render_raci_editor(report.raci)
    else:
        render_raci(report.raci)
    after_section(ReportSection.RACI)


def render_stakeholder_updates(updates: StakeholderUpdates) -> None:
    """Show one tab per audience, each with a copy button."""
    st.subheader(t("updates.title"), anchor=False)
    audiences = {
        "executive": updates.executive,
        "delivery_team": updates.delivery_team,
        "customer": updates.customer,
    }
    tabs = st.tabs([t(f"updates.{audience}") for audience in audiences])
    for tab, text in zip(tabs, audiences.values(), strict=True):
        # A code block copies with one click and never renders Markdown.
        tab.code(text, language=None, wrap_lines=True)


def render_decision_memo(memo: DecisionMemo) -> None:
    """Show the context, the options and their trade-offs, the recommendation and metrics."""
    st.subheader(t("memo.title"), anchor=False)
    st.markdown(f"**{t('memo.context')}**")
    st.markdown(plain(memo.context))
    rows = [
        {t("memo.option"): option.title, t("memo.trade_offs"): option.trade_offs}
        for option in memo.options
    ]
    st.dataframe(rows, hide_index=True)
    st.markdown(f"**{t('memo.recommendation')}**")
    st.markdown(plain(memo.recommendation))
    st.markdown(f"**{t('memo.success_metrics')}**")
    st.markdown("\n".join(f"- {plain(metric)}" for metric in memo.success_metrics))


def render_raci(raci: list[RaciRow]) -> None:
    """Show activities by roles, and flag rows that don't have exactly one Accountable."""
    st.subheader(t("raci.title"), anchor=False)
    broken = set(rows_without_one_accountable(raci))
    roles = roles_in_order(raci)
    rows = [
        {t("raci.activity"): row.activity}
        | codes_by_role(row, roles)
        | {t("raci.check"): t("raci.needs_one_a") if position in broken else ""}
        for position, row in enumerate(raci)
    ]
    st.dataframe(rows, hide_index=True)
    _render_raci_warning(raci, broken)


def render_raci_editor(raci: list[RaciRow]) -> None:
    """Show the RACI matrix as an editable grid of activities by roles.

    The roles are the report's own, so a visitor reassigns codes but can't add a role.
    Rows without exactly one Accountable are flagged, and can still be applied and exported.
    """
    st.subheader(t("raci.title"), anchor=False)
    st.caption(t("edit.help"))
    roles = roles_in_order(raci)
    broken = set(rows_without_one_accountable(raci))
    with st.form("raci_form", border=False):
        edited = st.data_editor(
            [_raci_grid_row(row, roles, position in broken) for position, row in enumerate(raci)],
            column_config=_raci_columns(roles),
            disabled=["check", "edited"],
            num_rows="dynamic",
            hide_index=True,
            key=state.editor_key("raci"),
        )
        applied = st.form_submit_button(t("edit.apply"), key="raci_apply")
    _render_raci_warning(raci, broken)
    if applied:
        _apply_edits(
            lambda: state.save_raci_edits(raci_edits_from_grid(edited, roles)),
            # Any other field is a role name, which is report text.
            lambda field: t("raci.activity") if field == "activity" else plain(field),
        )


def role_column(position: int) -> str:
    """The grid key for the role at this position. Role names only label columns."""
    return f"role_{position}"


def raci_edits_from_grid(rows: list[dict[str, Any]], roles: list[str]) -> list[RaciEdit]:
    """Turn the RACI grid's rows back into one edit per activity, for the state layer."""
    return [
        RaciEdit(
            row.get("activity"),
            {role: row.get(role_column(position)) for position, role in enumerate(roles)},
        )
        for row in rows
    ]


def _raci_grid_row(row: RaciRow, roles: list[str], broken: bool) -> dict[str, Any]:
    cells = codes_by_role(row, roles)
    return (
        {"activity": row.activity}
        # An empty cell is None, so the dropdown shows it blank rather than as a choice.
        | {role_column(position): cells[role] or None for position, role in enumerate(roles)}
        | {
            "check": t("raci.needs_one_a") if broken else "",
            "edited": t("edit.marker") if row.human_adjusted else "",
        }
    )


def _raci_columns(roles: list[str]) -> dict[str, Any]:
    codes = [code.value for code in RaciCode]
    return {
        "activity": t("raci.activity"),
        "check": t("raci.check"),
        "edited": t("edit.column"),
    } | {
        role_column(position): st.column_config.SelectboxColumn(role, options=codes)
        for position, role in enumerate(roles)
    }


def _render_raci_warning(raci: list[RaciRow], broken: set[int]) -> None:
    if broken:
        names = ", ".join(raci[position].activity for position in sorted(broken))
        st.warning(t("raci.warning", activities=plain(names)))


def _apply_edits(save: Callable[[], None], column_label: Callable[[str], str]) -> None:
    """Save an editor's changes and redraw, or say which cell to fix and keep the changes."""
    try:
        save()
    except EditRejected as rejected:
        column = column_label(rejected.field)
        st.error(t("edit.rejected", row=rejected.row, column=column))
        return
    st.rerun()


def render_under_the_hood(
    report: Report | None, diagnosis: Diagnosis, run: RunInfo | LiveRunInfo
) -> None:
    """Show the numbers and data behind the result, for readers who want the detail.

    `report` is None for a project that got no full report, so there are no scores.
    `run` says how a recorded sample or a Live run was made, so a reader can trace it to
    the model and prompts.
    """
    with st.expander(t("hood.title")):
        if isinstance(run, RunInfo):
            st.markdown(f"**{t('hood.engine')}:** {t('hood.sample_engine')}")
            render_run(run)
        else:
            st.markdown(f"**{t('hood.engine')}:** {t('hood.live_engine')}")
            render_live_run_info(run)
        if report is not None:
            render_scores(report.health)
        st.markdown(f"**{t('hood.signals')}**")
        signals = [
            {
                t("hood.signal_id"): signal.id,
                t("hood.observation"): signal.observation,
                t("hood.evidence"): signal.evidence,
            }
            for signal in diagnosis.signals
        ]
        st.dataframe(signals, hide_index=True)
        st.markdown(f"**{t('hood.diagnosis')}**")
        st.json(diagnosis.model_dump(mode="json"), expanded=False)


def render_scores(health: HealthScores) -> None:
    """Show each dimension's score and the overall score as a table."""
    rows = [
        {t("hood.dimension"): t(f"dimension.{dimension}"), t("hood.score"): score}
        for dimension, score in dimension_scores(health).items()
    ]
    rows.append({t("hood.dimension"): t("health.overall"), t("hood.score"): overall_score(health)})
    st.markdown(f"**{t('hood.scores')}**")
    st.dataframe(rows, hide_index=True)


def render_run(run: RunInfo) -> None:
    """Show the model, each prompt version and the date a sample was recorded."""
    versions = ", ".join(
        t("hood.prompt_version", prompt=plain(prompt_id), version=plain(version))
        for prompt_id, version in sorted(run.prompt_versions.items())
    )
    st.markdown(f"**{t('hood.model')}:** {plain(run.model)}")
    st.markdown(f"**{t('hood.prompts')}:** {versions}")
    st.markdown(f"**{t('hood.recorded')}:** {run.recorded_on.strftime(t('hood.date_format'))}")


def render_live_run_info(run: LiveRunInfo) -> None:
    """Show the model, prompt versions, time, latency per stage and tokens of a Live run."""
    versions = ", ".join(
        t("hood.prompt_version", prompt=plain(prompt_id), version=plain(version))
        for prompt_id, version in sorted(run.prompt_versions.items())
    )
    diagnose = run.diagnose_ms / 1000
    latency = (
        t("hood.latency_diagnose_only", diagnose=diagnose)
        if run.generate_ms is None
        else t("hood.latency_stages", diagnose=diagnose, generate=run.generate_ms / 1000)
    )
    st.markdown(f"**{t('hood.model')}:** {plain(run.model)}")
    st.markdown(f"**{t('hood.prompts')}:** {versions}")
    st.markdown(f"**{t('hood.ran_at')}:** {run.ran_at.strftime(t('hood.time_format'))}")
    st.markdown(f"**{t('hood.latency')}:** {latency}")
    tokens = t("hood.token_counts", input=run.input_tokens, output=run.output_tokens)
    st.markdown(f"**{t('hood.tokens')}:** {tokens}")
    if run.regenerations:
        st.markdown(f"**{t('hood.regenerations')}:** {run.regenerations}")


def render_health(health: HealthScores, *, editable: bool = False) -> None:
    """Show the overall label and each dimension's label and rationale, without numbers.

    With `editable=True`, each dimension also gets a collapsed form to override its label
    and add a note. The AI rationale always stays visible.
    """
    st.subheader(t("health.title"), anchor=False)
    overall = overall_label(health)
    st.markdown(f"{t('health.overall')} {_label_badge(overall)}")
    for dimension in Dimension:
        status: DimensionHealth = getattr(health, dimension.value)
        heading = f"**{t(f'dimension.{dimension}')}** {_label_badge(label_for(status.score))}"
        if status.human_adjusted:
            heading += f" :gray-badge[{t('edit.marker')}]"
        st.markdown(heading)
        st.caption(plain(status.rationale))
        if status.note:
            st.caption(t("edit.note_shown", note=plain(status.note)))
        if editable:
            _render_health_override(dimension, status)


def _render_health_override(dimension: Dimension, status: DimensionHealth) -> None:
    name = t(f"dimension.{dimension}")
    labels = list(HealthLabel)
    with st.expander(t("edit.adjust")), st.form(f"health_{dimension}_form", border=False):
        label = st.selectbox(
            t("edit.label_for", dimension=name),
            labels,
            index=labels.index(label_for(status.score)),
            format_func=lambda code: t(f"health_label.{code}"),
            # One key per language, because a browser holds the choice by its translated label
            # (see `ui/language.py`). An unapplied choice starts again after a switch.
            key=state.editor_key(f"health_{dimension}_label_{current_language()}"),
        )
        note = st.text_input(
            t("edit.note_for", dimension=name),
            value=status.note or "",
            key=state.editor_key(f"health_{dimension}_note"),
        )
        applied = st.form_submit_button(t("edit.apply"), key=f"health_{dimension}_apply")
    if applied:
        state.save_health_override(dimension, label, note)
        st.rerun()


def render_risks(risks: list[Risk]) -> None:
    """Show the risk register as a read-only table."""
    st.subheader(t("risks.title"), anchor=False)
    rows = [
        {
            t("risks.id"): risk.id,
            t("risks.description"): risk.description,
            t("risks.likelihood"): risk.likelihood,
            t("risks.impact"): risk.impact,
            t("risks.score"): risk_score(risk),
            t("risks.owner"): risk.owner,
            t("risks.mitigation"): risk.mitigation,
            t("risks.escalation"): t(f"escalation.{risk.escalation}"),
            t("risks.signals"): ", ".join(risk.signal_ids),
        }
        for risk in risks
    ]
    st.dataframe(rows, hide_index=True)


# Risk editor columns, keyed by code; derived and display-only columns can't be edited.
_RISK_LABELS = {
    "id": "risks.id",
    "description": "risks.description",
    "likelihood": "risks.likelihood",
    "impact": "risks.impact",
    "score": "risks.score",
    "owner": "risks.owner",
    "mitigation": "risks.mitigation",
    "escalation": "risks.escalation",
    "suggested": "risks.suggested",
    "signals": "risks.signals",
    "edited": "edit.column",
}
_RISK_READ_ONLY = ["id", "score", "suggested", "signals", "edited"]


def render_risk_editor(risks: list[Risk]) -> None:
    """Show the risk register as an editable table, applied with one button.

    Edits are applied together so a visitor can fill a new row cell by cell. A rejected
    edit stays in the table, so the visitor can fix it.
    """
    st.subheader(t("risks.title"), anchor=False)
    st.caption(t("edit.help"))
    with st.form("risk_form", border=False):
        edited = st.data_editor(
            [_risk_row(risk) for risk in risks],
            column_config=_risk_columns(),
            disabled=_RISK_READ_ONLY,
            num_rows="dynamic",
            hide_index=True,
            key=state.editor_key("risks"),
        )
        applied = st.form_submit_button(t("edit.apply"), key="risks_apply")
    if applied:
        _apply_edits(
            lambda: state.save_risk_edits(edited),
            lambda field: t(_RISK_LABELS[field]),
        )


def _risk_row(risk: Risk) -> dict[str, object]:
    score = risk_score(risk)
    return {
        "id": risk.id,
        "description": risk.description,
        "likelihood": risk.likelihood,
        "impact": risk.impact,
        "score": score,
        "owner": risk.owner,
        "mitigation": risk.mitigation,
        "escalation": risk.escalation.value,
        "suggested": t(f"escalation.{suggested_escalation(score)}"),
        # Display text under its own key, which the state layer ignores, so the risk keeps
        # its links and new risks start with none.
        "signals": ", ".join(risk.signal_ids),
        "edited": t("edit.marker") if risk.human_adjusted else "",
    }


def _risk_columns() -> dict[str, Any]:
    labels = {name: t(key) for name, key in _RISK_LABELS.items()}
    return labels | {
        "likelihood": _rating_column(labels["likelihood"]),
        "impact": _rating_column(labels["impact"]),
        "escalation": st.column_config.SelectboxColumn(
            labels["escalation"],
            options=[level.value for level in EscalationLevel],
            format_func=lambda code: t(f"escalation.{code}"),
        ),
    }


def _rating_column(label: str) -> Any:
    # The editor's own limits; the state layer checks them again when edits are applied.
    return st.column_config.NumberColumn(label, min_value=1, max_value=5, step=1)


def render_recovery_plan(report: Report) -> None:
    """Show the three sprints in order, each with its goal and actions."""
    st.subheader(t("plan.title"), anchor=False)
    st.caption(t("plan.sequencing"))
    plan = report.recovery_plan
    for name, sprint in (
        ("stabilize", plan.stabilize),
        ("recover", plan.recover),
        ("sustain", plan.sustain),
    ):
        _render_sprint(t(f"plan.{name}"), sprint)


def _render_sprint(heading: str, sprint: Sprint) -> None:
    st.markdown(f"**{heading}**")
    st.markdown(plain(sprint.goal))
    rows = [
        {
            t("plan.action"): action.description,
            t("plan.owner"): action.owner,
            t("plan.success_signal"): action.success_signal,
        }
        for action in sprint.actions
    ]
    st.dataframe(rows, hide_index=True)


def _label_badge(label: HealthLabel) -> str:
    # Markdown badge directive, so the badge can sit inline after its dimension name.
    return f":{_LABEL_COLORS[label]}-badge[{t(f'health_label.{label}')}]"


def sample_export(sample: Sample, report: Report, generated_at: datetime) -> ExportInput:
    """Return what a sample's export shows: its final version, with the visitor's edits."""
    return ExportInput(
        report=report,
        title=sample.title,
        source=sample.badge,
        scenario=sample.scenario,
        generated_at=generated_at,
        language=SAMPLE_LANGUAGE,
        changes=TrustedMarkdown(sample.changes),
        covered_by=tuple(sample.covered_by),
    )


def live_export(run: LiveRun, report: Report, generated_at: datetime) -> ExportInput:
    """Return what a Live run's export shows: the AI's report, with the visitor's edits."""
    language = Language(run.run.language)
    with using_language(language):
        title = t("live.report_title")
    return ExportInput(
        report=report,
        title=title,
        source=ReportSource.LIVE,
        scenario=run.scenario,
        generated_at=generated_at,
        language=language,
    )


def render_downloads(data: ExportInput, file_stem: str) -> None:
    """Offer the report as Markdown and print-ready HTML, named `<file_stem>-report.*`."""
    markdown_column, html_column = st.columns(2)
    markdown_column.download_button(
        t("export.download_markdown"),
        data=render_markdown(data),
        file_name=f"{file_stem}-report.md",
        mime="text/markdown",
    )
    html_column.download_button(
        t("export.download_html"),
        data=render_html(data),
        file_name=f"{file_stem}-report.html",
        mime="text/html",
    )
