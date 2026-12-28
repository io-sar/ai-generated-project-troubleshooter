"""The only layer that reads or changes the report, or reads the key, in `st.session_state`.

Each visitor's report and key live in their own session, never in shared state.

The visitor sees one result at a time: a sample or their own Live run. Showing one replaces
the other and clears any edits.

Edits are applied by pure functions, which take the original report and return a new one.
The original is a sample's final version, or the AI's report for a Live run. An item is
marked human-adjusted exactly when it differs from the same item in that original, so
putting a value back removes the marker. A sample's AI draft is never edited.

Regenerating a section of a Live report replaces that section in both the shown report and
the original, so the AI's new text isn't marked as the visitor's. Human-adjusted items stay.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import streamlit as st
from pydantic import ValidationError

from troubleshooter.domain.codes import Dimension, EscalationLevel, HealthLabel, ReportSection
from troubleshooter.domain.models import (
    FEEDBACK_MAX_CHARS,
    DimensionHealth,
    LiveRun,
    LiveRunInfo,
    RaciRow,
    Report,
    Risk,
    Sample,
)
from troubleshooter.domain.scoring import label_for, risk_score, score_for, suggested_escalation
from troubleshooter.domain.sections import related_sections

_SAMPLE_KEY = "shown_sample"
_LIVE_KEY = "shown_live_run"
# The error code of the last Live run attempt, kept so the message survives later reruns.
_LIVE_ERROR_KEY = "live_error"
# The error code for a bug in the app, next to the codes that model-call failures have.
UNEXPECTED_ERROR = "unexpected"
# The Live action waiting to run, one of the three below. Set by a click, cleared when done.
_PENDING_KEY = "pending_live_action"
ANALYZE = "analyze"
RETRY = "retry"  # stage 2 only
REGENERATE = "regenerate"  # one section; see `regeneration_request`
_REGENERATION_KEY = "regeneration_request"
_OUTDATED_KEY = "outdated_sections"
_EDITED_KEY = "edited_report"
_EDIT_VERSION_KEY = "edit_version"
# The widget key of the Live mode key field. Streamlit keeps its value in this session only.
VISITOR_KEY_WIDGET = "visitor_api_key"
_KEY_CHECK_KEY = "key_check"
# The outcome code of a key check that passed. A failed check stores its error code instead.
KEY_CHECK_OK = "ok"

# The risk fields a visitor's row may set. Anything else in the row, such as a display-only
# risk score column, is not part of the risk.
RISK_EDIT_FIELDS = (
    "id",
    "description",
    "likelihood",
    "impact",
    "owner",
    "mitigation",
    "escalation",
    "signal_ids",
)
NEW_RISK_ID_PREFIX = "R"
# The risk cells a visitor can type in. A row with all of them blank is empty and dropped;
# the ID and signal links are read-only, so they don't count.
RISK_VISITOR_FIELDS = ("description", "likelihood", "impact", "owner", "mitigation", "escalation")


class EditRejected(ValueError):
    """A visitor's edit doesn't fit the report schema, so the report was left unchanged.

    `row` counts from 1, as the visitor sees the table. `field` is the column: a risk field,
    `activity`, or a RACI role name.
    """

    def __init__(self, row: int, field: str) -> None:
        # The message names the row only: field values and role names are report text,
        # which must never reach logs.
        super().__init__(f"Invalid value in row {row}")
        self.row = row
        self.field = field


@dataclass(frozen=True)
class RaciEdit:
    """One row from the RACI editor: the activity and the code each role holds in it.

    A role with no part in the activity has None or an empty string.
    """

    activity: str | None
    codes: Mapping[str, str | None]


@dataclass(frozen=True)
class RegenerationRequest:
    """The section a visitor asked to have written again, and their feedback on it."""

    section: ReportSection
    feedback: str


# Pure edits


def apply_risk_edits(
    original: Report, current: Report, rows: Sequence[Mapping[str, Any]]
) -> Report:
    """Replace the risk register with the visitor's rows.

    Args:
        original: the sample's final version as recorded, used to decide what changed.
        current: the report with the visitor's earlier edits, whose other sections are kept.
        rows: the editor's rows, in order. A row whose visitor cells are all blank is empty
            and dropped. A row with no ID is new and gets the next free ID; a row with no
            escalation gets the level its risk score suggests.

    Returns:
        A new report with the edited register and changed rows marked.

    Raises:
        EditRejected: a row has an invalid value or repeats another row's ID. The row
            number counts every row the visitor sees, empty ones included.
    """
    originals = {risk.id: risk for risk in original.risks}
    kept = [
        (number, row)
        for number, row in enumerate(rows, start=1)
        if not all(_is_blank(row.get(field)) for field in RISK_VISITOR_FIELDS)
    ]
    ids = _risk_ids(kept)
    risks = [
        _mark(_risk_from_row(row, risk_id, number, originals), originals.get(risk_id))
        for (number, row), risk_id in zip(kept, ids, strict=True)
    ]
    return current.model_copy(update={"risks": risks})


def apply_raci_edits(original: Report, current: Report, rows: Sequence[RaciEdit]) -> Report:
    """Replace the RACI matrix with the visitor's rows.

    Rows are matched to the original by activity, so renaming an activity marks its row.
    Rows that break the one-A rule are kept, because that rule is a warning. A row with a
    blank activity and no codes is empty and dropped.

    Raises:
        EditRejected: a row has a blank activity or an unknown code. The row number counts
            every row the visitor sees, empty ones included.
    """
    # Each original row matches one edited row at most, so a copied row counts as added.
    originals = {row.activity: row for row in reversed(original.raci)}
    raci = [
        _raci_from_edit(edit, number, originals)
        for number, edit in enumerate(rows, start=1)
        if not (_is_blank(edit.activity) and all(_is_blank(code) for code in edit.codes.values()))
    ]
    return current.model_copy(update={"raci": raci})


def override_health(
    original: Report,
    current: Report,
    dimension: Dimension,
    label: HealthLabel,
    note: str | None,
) -> Report:
    """Set one dimension's label and optional note, keeping the AI rationale.

    A new label takes that label's fixed score. Keeping the AI's label with a note keeps
    the AI's score. Keeping it with no note restores the original dimension.
    """
    ai = getattr(original.health, dimension.value)
    note = note.strip() if note and note.strip() else None
    changes_label = label is not label_for(ai.score)
    if not changes_label and note is None:
        updated: DimensionHealth = ai
    else:
        score = score_for(label) if changes_label else ai.score
        updated = ai.model_copy(update={"score": score, "human_adjusted": True, "note": note})
    health = current.health.model_copy(update={dimension.value: updated})
    return current.model_copy(update={"health": health})


def apply_regeneration(
    original: Report, current: Report, regenerated: Report, section: ReportSection
) -> tuple[Report, Report]:
    """Take one section from `regenerated`, keeping every human-adjusted item unchanged.

    Args:
        original: the report that decides which items count as human-adjusted.
        current: the report with the visitor's edits.
        regenerated: a report whose `section` is the AI's new version.
        section: the only section that changes.

    Returns:
        The new original and the new current report. In the new original, a human-adjusted
        item keeps its earlier AI version, so putting that value back still removes the
        marker. In both, kept rows come first.
    """
    if section is ReportSection.HEALTH:
        return _regenerated_health(original, current, regenerated)
    if section is ReportSection.RISKS:
        return _regenerated_risks(original, current, regenerated)
    if section is ReportSection.RACI:
        return _regenerated_raci(original, current, regenerated)
    update = {section.value: getattr(regenerated, section.value)}
    return original.model_copy(update=update), current.model_copy(update=update)


def _regenerated_health(
    original: Report, current: Report, regenerated: Report
) -> tuple[Report, Report]:
    fresh = {
        dimension.value: getattr(regenerated.health, dimension.value)
        for dimension in Dimension
        if not getattr(current.health, dimension.value).human_adjusted
    }
    return (
        original.model_copy(update={"health": original.health.model_copy(update=fresh)}),
        current.model_copy(update={"health": current.health.model_copy(update=fresh)}),
    )


def _regenerated_risks(
    original: Report, current: Report, regenerated: Report
) -> tuple[Report, Report]:
    locked = [risk for risk in current.risks if risk.human_adjusted]
    locked_ids = {risk.id for risk in locked}
    earlier = [risk for risk in original.risks if risk.id in locked_ids]
    # The AI is told to leave locked risks out. If it repeats one anyway, drop the repeat.
    repeats = {(risk.id, _same_text(risk.description)) for risk in [*locked, *earlier]}
    answered = [
        risk for risk in regenerated.risks if (risk.id, _same_text(risk.description)) not in repeats
    ]
    fresh = _with_unused_ids(answered, locked_ids)
    return (
        original.model_copy(update={"risks": [*earlier, *fresh]}),
        current.model_copy(update={"risks": [*locked, *fresh]}),
    )


def _with_unused_ids(risks: Sequence[Risk], taken: set[str]) -> list[Risk]:
    """Return the risks, giving a new ID to each one whose ID is already used."""
    used = set(taken)
    reserved = used | {risk.id for risk in risks}
    free = (f"{NEW_RISK_ID_PREFIX}{n}" for n in range(1, len(risks) + len(reserved) + 1))
    unused = (risk_id for risk_id in free if risk_id not in reserved)
    result = []
    for risk in risks:
        if risk.id in used:
            risk = risk.model_copy(update={"id": next(unused)})
        used.add(risk.id)
        result.append(risk)
    return result


def _regenerated_raci(
    original: Report, current: Report, regenerated: Report
) -> tuple[Report, Report]:
    locked = [row for row in current.raci if row.human_adjusted]
    names = {_same_text(row.activity) for row in locked}
    # RACI rows have no ID, so an activity is the same one when its name is.
    earlier = [row for row in original.raci if _same_text(row.activity) in names]
    fresh = [row for row in regenerated.raci if _same_text(row.activity) not in names]
    return (
        original.model_copy(update={"raci": [*earlier, *fresh]}),
        current.model_copy(update={"raci": [*locked, *fresh]}),
    )


def _same_text(text: str) -> str:
    """Return `text` in a form that ignores case and spacing, for comparing."""
    return " ".join(text.split()).casefold()


def _is_blank(value: Any) -> bool:
    """True for a cell the visitor left empty: None, blank text, or a number cell's NaN."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return isinstance(value, float) and math.isnan(value)


def _risk_ids(rows: Sequence[tuple[int, Mapping[str, Any]]]) -> list[str]:
    """Each numbered row's ID, with new IDs for rows that have none."""
    given = [str(row.get("id") or "").strip() for _, row in rows]
    seen: set[str] = set()
    for (number, _), risk_id in zip(rows, given, strict=True):
        if risk_id in seen:
            raise EditRejected(number, "id")
        if risk_id:
            seen.add(risk_id)
    free = (f"{NEW_RISK_ID_PREFIX}{n}" for n in range(1, len(rows) + len(seen) + 2))
    unused = (risk_id for risk_id in free if risk_id not in seen)
    return [risk_id or next(unused) for risk_id in given]


def _risk_from_row(
    row: Mapping[str, Any], risk_id: str, number: int, originals: Mapping[str, Risk]
) -> Risk:
    data = {field: row.get(field) for field in RISK_EDIT_FIELDS} | {"id": risk_id}
    if data["signal_ids"] is None:
        kept = originals.get(risk_id)
        data["signal_ids"] = kept.signal_ids if kept else []
    escalation = data["escalation"]
    if escalation is None:
        # Validated with a stand-in level first, because the suggestion needs a valid score.
        data["escalation"] = EscalationLevel.TEAM
    try:
        risk = Risk.model_validate(data)
    except ValidationError as error:
        raise EditRejected(number, _field_of(error)) from error
    if escalation is None:
        risk = risk.model_copy(update={"escalation": suggested_escalation(risk_score(risk))})
    return risk


def _raci_from_edit(edit: RaciEdit, number: int, originals: dict[str, RaciRow]) -> RaciRow:
    roles = [role for role, code in edit.codes.items() if code]
    assignments = [{"role": role, "code": edit.codes[role]} for role in roles]
    try:
        row = RaciRow.model_validate({"activity": edit.activity, "assignments": assignments})
    except ValidationError as error:
        location = error.errors()[0]["loc"]
        field = roles[int(location[1])] if location[0] == "assignments" else str(location[0])
        raise EditRejected(number, field) from error
    kept = originals.get(row.activity)
    if kept is not None and _same_assignments(row, kept):
        del originals[row.activity]
        return kept
    return row.model_copy(update={"human_adjusted": True})


def _same_assignments(row: RaciRow, other: RaciRow) -> bool:
    # The editor lists roles in the grid's column order, which needn't match the row's.
    def key(r: RaciRow) -> list[tuple[str, str]]:
        return sorted((a.role, a.code) for a in r.assignments)

    return key(row) == key(other)


def _mark(risk: Risk, kept: Risk | None) -> Risk:
    if risk == kept:
        return kept
    return risk.model_copy(update={"human_adjusted": True})


def _field_of(error: ValidationError) -> str:
    return str(error.errors()[0]["loc"][0])


# Session


def show_sample(sample: Sample) -> None:
    """Make this sample the report shown to the visitor, clearing any earlier edits."""
    st.session_state[_SAMPLE_KEY] = sample
    st.session_state.pop(_LIVE_KEY, None)
    _clear_changes()


def show_live_run(run: LiveRun) -> None:
    """Make this Live run the result shown to the visitor, clearing any earlier edits."""
    st.session_state[_LIVE_KEY] = run
    st.session_state.pop(_SAMPLE_KEY, None)
    _clear_changes()


def _clear_changes() -> None:
    """Forget everything the visitor did to the result shown before."""
    for key in (_EDITED_KEY, _OUTDATED_KEY, _REGENERATION_KEY):
        st.session_state.pop(key, None)
    _new_edit_version()


def shown_live_run() -> LiveRun | None:
    """Return the Live run shown to the visitor, or None if a sample or nothing is shown."""
    run = st.session_state.get(_LIVE_KEY)
    return run if isinstance(run, LiveRun) else None


def shown_sample() -> Sample | None:
    """Return the sample whose report is shown, or None before the first Analyze."""
    sample = st.session_state.get(_SAMPLE_KEY)
    return sample if isinstance(sample, Sample) else None


def shown_report() -> Report | None:
    """Return the final version with the visitor's edits.

    Returns None before the first Analyze, and for a result with no full report.
    """
    original = _original_report()
    if original is None:
        return None
    edited = st.session_state.get(_EDITED_KEY)
    return edited if isinstance(edited, Report) else original


def _original_report() -> Report | None:
    sample = shown_sample()
    if sample is not None:
        return sample.final
    live = shown_live_run()
    return live.report if live is not None else None


def save_risk_edits(rows: Sequence[Mapping[str, Any]]) -> None:
    """Apply the risk editor's rows to the shown report. See `apply_risk_edits`."""
    original, current = _editable()
    _save(apply_risk_edits(original, current, rows))


def save_raci_edits(rows: Sequence[RaciEdit]) -> None:
    """Apply the RACI editor's rows to the shown report. See `apply_raci_edits`."""
    original, current = _editable()
    _save(apply_raci_edits(original, current, rows))


def save_health_override(dimension: Dimension, label: HealthLabel, note: str | None) -> None:
    """Apply a health label override to the shown report. See `override_health`."""
    original, current = _editable()
    _save(override_health(original, current, dimension, label, note))


def save_regeneration(section: ReportSection, regenerated: Report, info: LiveRunInfo) -> None:
    """Show the AI's new version of a section, and flag the sections it may have outdated.

    Args:
        section: The section that was written again.
        regenerated: A report whose `section` is the new version. See `apply_regeneration`.
        info: The run's details, with this regeneration counted in.
    """
    run = shown_live_run()
    if run is None:
        raise LookupError("Only a Live report can be regenerated")
    original, current = _editable()
    original, current = apply_regeneration(original, current, regenerated, section)
    st.session_state[_LIVE_KEY] = run.model_copy(update={"report": original, "run": info})
    _save(current)
    flags = _outdated()
    flags.pop(section, None)
    for related in related_sections(section):
        earlier = tuple(source for source in flags.get(related, ()) if source is not section)
        flags[related] = (*earlier, section)
    st.session_state[_OUTDATED_KEY] = flags


def outdated_by(section: ReportSection) -> tuple[ReportSection, ...]:
    """Return the regenerated sections that `section` may no longer match, oldest first."""
    return _outdated().get(section, ())


def dismiss_outdated(section: ReportSection) -> None:
    """Clear the section's flag, because the visitor says it still fits."""
    flags = _outdated()
    flags.pop(section, None)
    st.session_state[_OUTDATED_KEY] = flags


def _outdated() -> dict[ReportSection, tuple[ReportSection, ...]]:
    """A copy of the flags: each flagged section with the sections that changed since."""
    return dict(st.session_state.get(_OUTDATED_KEY, {}))


def _editable() -> tuple[Report, Report]:
    original = _original_report()
    current = shown_report()
    if original is None or current is None:
        raise LookupError("There is no report shown to edit")
    return original, current


def request_live_action(action: str) -> None:
    """Ask for a Live action on the next run: `ANALYZE` or `RETRY`.

    Called from a button's click handler. The next run draws the form disabled, then does
    the work, so a click during the run can't interrupt it.
    """
    st.session_state[_PENDING_KEY] = action


def request_regeneration(section: ReportSection, feedback_key: str) -> None:
    """Ask for `section` to be written again on the next run. Blank feedback asks nothing.

    Args:
        section: The section to write again.
        feedback_key: The widget key of the feedback box. The text is read here because a
            click handler runs before the page has the new value.
    """
    feedback = str(st.session_state.get(feedback_key) or "").strip()[:FEEDBACK_MAX_CHARS]
    if feedback:
        st.session_state[_REGENERATION_KEY] = RegenerationRequest(section, feedback)
        request_live_action(REGENERATE)


def regeneration_request() -> RegenerationRequest | None:
    """Return the regeneration that is waiting or has failed, or None.

    A failed one is kept so the visitor's feedback can be shown again.
    """
    request = st.session_state.get(_REGENERATION_KEY)
    return request if isinstance(request, RegenerationRequest) else None


def pending_live_action() -> str | None:
    """Return the Live action waiting to run, or None."""
    action = st.session_state.get(_PENDING_KEY)
    return action if isinstance(action, str) else None


def finish_live_action(error: str | None) -> None:
    """Mark the pending Live action done, keeping its error code, if any, for display."""
    st.session_state.pop(_PENDING_KEY, None)
    if error is None:
        st.session_state.pop(_LIVE_ERROR_KEY, None)
        st.session_state.pop(_REGENERATION_KEY, None)
    else:
        st.session_state[_LIVE_ERROR_KEY] = error


def live_error() -> str | None:
    """Return the error code of the last Live action, or None if it worked."""
    error = st.session_state.get(_LIVE_ERROR_KEY)
    return error if isinstance(error, str) else None


def visitor_key() -> str:
    """Return the API key the visitor typed into the key field, or "" if there is none.

    The key field writes to `VISITOR_KEY_WIDGET` in this session only. Reading it here keeps
    every use of the key in one place that is easy to check.
    """
    key = st.session_state.get(VISITOR_KEY_WIDGET)
    return key if isinstance(key, str) else ""


def save_key_check(model: str, outcome: str) -> None:
    """Remember the outcome of checking the current key with `model`.

    Args:
        model: The model the key was checked with.
        outcome: `KEY_CHECK_OK`, or the code of the error the check raised.
    """
    st.session_state[_KEY_CHECK_KEY] = (model, outcome)


def key_check_outcome(model: str) -> str | None:
    """Return the outcome of the last check of the current key with `model`, if any."""
    saved = st.session_state.get(_KEY_CHECK_KEY)
    if isinstance(saved, tuple) and saved[0] == model:
        return str(saved[1])
    return None


def clear_key_check() -> None:
    """Forget the last key check. Called when the key, provider or model changes."""
    st.session_state.pop(_KEY_CHECK_KEY, None)


def editor_key(name: str) -> str:
    """The widget key for an editor, which changes whenever the shown report changes.

    An editor keeps the visitor's pending changes as a diff against the table it was
    given. A new key starts it fresh from the new report, so a diff is never applied twice
    or to another sample.
    """
    return f"{name}_editor_{st.session_state.get(_EDIT_VERSION_KEY, 0)}"


def _new_edit_version() -> None:
    st.session_state[_EDIT_VERSION_KEY] = st.session_state.get(_EDIT_VERSION_KEY, 0) + 1


def _save(report: Report) -> None:
    st.session_state[_EDITED_KEY] = report
    _new_edit_version()
