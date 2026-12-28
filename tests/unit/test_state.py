from datetime import UTC, datetime
from typing import Any

import pytest
import streamlit as st

from troubleshooter.domain.codes import (
    Dimension,
    EscalationLevel,
    HealthLabel,
    RaciCode,
    ReportSection,
)
from troubleshooter.domain.models import FEEDBACK_MAX_CHARS, LiveRun, Report, Sample
from troubleshooter.domain.scoring import LABEL_SCORES, overall_label, overall_score
from troubleshooter.ui import state
from troubleshooter.ui.state import (
    EditRejected,
    RaciEdit,
    apply_raci_edits,
    apply_regeneration,
    apply_risk_edits,
    override_health,
)

from .report_data import diagnosis_data, report_data, risk_data, run_data


def original_report() -> Report:
    data = report_data()
    second = risk_data(likelihood=2, impact=2) | {"id": "R2", "signal_ids": []}
    data["risks"].append(second)
    return Report.model_validate(data)


def risk_rows(report: Report) -> list[dict[str, Any]]:
    """The rows the risk editor hands back when nothing has changed."""
    return [risk.model_dump(exclude={"human_adjusted"}) for risk in report.risks]


def raci_edits(report: Report) -> list[RaciEdit]:
    return [
        RaciEdit(row.activity, {a.role: a.code for a in row.assignments}) for row in report.raci
    ]


# Risks


def test_unchanged_risk_rows_keep_the_report_as_it_was() -> None:
    original = original_report()

    assert apply_risk_edits(original, original, risk_rows(original)) == original


def test_edited_risk_is_marked_and_others_are_not() -> None:
    original = original_report()
    rows = risk_rows(original)
    rows[0]["mitigation"] = "Escalate to the vendor's director."

    risks = apply_risk_edits(original, original, rows).risks

    assert risks[0].human_adjusted and risks[0].mitigation == "Escalate to the vendor's director."
    assert not risks[1].human_adjusted


def test_putting_a_value_back_removes_the_marker() -> None:
    original = original_report()
    rows = risk_rows(original)
    rows[0]["impact"] = 1
    edited = apply_risk_edits(original, original, rows)

    rows[0]["impact"] = original.risks[0].impact
    restored = apply_risk_edits(original, edited, rows)

    assert not restored.risks[0].human_adjusted


@pytest.mark.parametrize("missing_id", [None, "", "  "])
def test_added_row_gets_the_next_free_id_and_is_marked(missing_id: str | None) -> None:
    original = original_report()
    new = risk_data(likelihood=1, impact=3) | {"id": missing_id, "signal_ids": None}

    added = apply_risk_edits(original, original, [*risk_rows(original), new]).risks[-1]

    assert (added.id, added.signal_ids, added.human_adjusted) == ("R3", [], True)


def test_added_row_skips_ids_already_in_use() -> None:
    original = original_report()
    rows = risk_rows(original)
    rows[1]["id"] = "R3"  # the editor keeps IDs, so R2 is now free and R3 taken
    new = risk_data() | {"id": None}

    ids = [risk.id for risk in apply_risk_edits(original, original, [*rows, new]).risks]

    assert ids == ["R1", "R3", "R2"]


def test_added_row_without_escalation_gets_the_suggested_level() -> None:
    original = original_report()
    new = risk_data(likelihood=5, impact=4) | {"id": None, "escalation": None}

    added = apply_risk_edits(original, original, [*risk_rows(original), new]).risks[-1]

    assert added.escalation is EscalationLevel.STEERING


def test_escalation_can_differ_from_the_suggested_level() -> None:
    original = original_report()
    rows = risk_rows(original)
    rows[0]["escalation"] = "team"

    risk = apply_risk_edits(original, original, rows).risks[0]

    assert (risk.escalation, risk.human_adjusted) == (EscalationLevel.TEAM, True)


def test_deleted_risk_row_is_removed() -> None:
    original = original_report()

    risks = apply_risk_edits(original, original, risk_rows(original)[1:]).risks

    assert [risk.id for risk in risks] == ["R2"]
    assert not risks[0].human_adjusted


def test_deleting_every_risk_leaves_an_empty_table() -> None:
    original = original_report()

    assert apply_risk_edits(original, original, []).risks == []


def test_risk_edits_keep_other_sections_edits() -> None:
    original = original_report()
    current = override_health(original, original, Dimension.QUALITY, HealthLabel.AT_RISK, None)

    edited = apply_risk_edits(original, current, risk_rows(original))

    assert edited.health == current.health


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("likelihood", 0),
        ("likelihood", 6),
        ("impact", 0),
        ("impact", 6),
        ("likelihood", None),
        ("description", ""),
        ("owner", "   "),
        ("escalation", "board"),
    ],
)
def test_invalid_risk_value_is_rejected_with_its_row_and_field(field: str, value: Any) -> None:
    original = original_report()
    rows = risk_rows(original)
    rows[1][field] = value

    with pytest.raises(EditRejected) as rejected:
        apply_risk_edits(original, original, rows)

    assert (rejected.value.row, rejected.value.field) == (2, field)


def test_duplicate_risk_id_is_rejected() -> None:
    original = original_report()
    rows = risk_rows(original)
    rows[1]["id"] = "R1"

    with pytest.raises(EditRejected) as rejected:
        apply_risk_edits(original, original, rows)

    assert (rejected.value.row, rejected.value.field) == (2, "id")


EDITABLE_RISK_FIELDS = ("description", "likelihood", "impact", "owner", "mitigation", "escalation")


def blank_risk_row(blank: Any) -> dict[str, Any]:
    """An added row the visitor never filled in, with the editor's display-only cells."""
    return {field: blank for field in EDITABLE_RISK_FIELDS} | {
        "id": None,
        "score": None,
        "suggested": "",
        "signals": "",
        "edited": "",
        "signal_ids": None,
    }


@pytest.mark.parametrize("blank", [None, "", "   ", float("nan")])
def test_empty_added_risk_row_is_dropped(blank: Any) -> None:
    original = original_report()

    edited = apply_risk_edits(original, original, [*risk_rows(original), blank_risk_row(blank)])

    assert edited == original


def test_risk_row_with_every_editable_cell_cleared_is_dropped() -> None:
    original = original_report()
    rows = risk_rows(original)
    rows[0] = rows[0] | {field: None for field in EDITABLE_RISK_FIELDS}

    risks = apply_risk_edits(original, original, rows).risks

    assert [(risk.id, risk.human_adjusted) for risk in risks] == [("R2", False)]


def test_partly_filled_risk_row_is_still_validated() -> None:
    original = original_report()
    partial = blank_risk_row(None) | {"description": "Supplier may miss the date."}

    with pytest.raises(EditRejected) as rejected:
        apply_risk_edits(original, original, [*risk_rows(original), partial])

    assert (rejected.value.row, rejected.value.field) == (3, "likelihood")


def test_rejected_row_number_counts_the_dropped_empty_rows() -> None:
    # The visitor sees the empty row in the table, so the numbering must include it.
    original = original_report()
    rows = risk_rows(original)
    rows[1]["impact"] = 9

    with pytest.raises(EditRejected) as rejected:
        apply_risk_edits(original, original, [rows[0], blank_risk_row(None), rows[1]])

    assert (rejected.value.row, rejected.value.field) == (3, "impact")


def test_risk_table_of_only_empty_rows_ends_up_empty() -> None:
    original = original_report()
    rows = [blank_risk_row(None), blank_risk_row("")]

    assert apply_risk_edits(original, original, rows).risks == []


def test_empty_rows_do_not_use_up_new_ids() -> None:
    original = original_report()
    new = risk_data() | {"id": None}

    risks = apply_risk_edits(
        original, original, [*risk_rows(original), blank_risk_row(None), new]
    ).risks

    assert [risk.id for risk in risks] == ["R1", "R2", "R3"]


def test_rejection_message_holds_no_report_text() -> None:
    # The message may reach logs, so it names the place only, never the visitor's text.
    original = original_report()
    rows = risk_rows(original)
    rows[0]["escalation"] = "secret plan"

    with pytest.raises(EditRejected) as rejected:
        apply_risk_edits(original, original, rows)

    assert "secret plan" not in str(rejected.value)


# RACI


def test_unchanged_raci_rows_keep_the_report_as_it_was() -> None:
    original = original_report()

    assert apply_raci_edits(original, original, raci_edits(original)) == original


def test_role_order_does_not_count_as_a_change() -> None:
    original = original_report()
    row = original.raci[0]
    reordered = RaciEdit(row.activity, {a.role: a.code for a in reversed(row.assignments)})

    assert apply_raci_edits(original, original, [reordered]) == original


def test_changed_code_marks_the_raci_row() -> None:
    original = original_report()
    edit = RaciEdit("Vendor follow-up", {"PM": "A", "Vendor manager": "C"})

    row = apply_raci_edits(original, original, [edit]).raci[0]

    assert row.human_adjusted
    assert {a.role: a.code for a in row.assignments}["Vendor manager"] is RaciCode.CONSULTED


@pytest.mark.parametrize("empty", [None, ""])
def test_empty_cells_are_dropped(empty: str | None) -> None:
    original = original_report()
    edit = RaciEdit("Vendor follow-up", {"PM": "A", "Vendor manager": empty})

    row = apply_raci_edits(original, original, [edit]).raci[0]

    assert [a.role for a in row.assignments] == ["PM"]
    assert row.human_adjusted


def test_renamed_activity_counts_as_a_change() -> None:
    original = original_report()
    edit = RaciEdit("Vendor escalation", {"PM": "A", "Vendor manager": "R"})

    assert apply_raci_edits(original, original, [edit]).raci[0].human_adjusted


def test_added_raci_row_is_marked() -> None:
    original = original_report()
    new = RaciEdit("Release sign-off", {"PM": "A"})

    raci = apply_raci_edits(original, original, [*raci_edits(original), new]).raci

    assert [row.human_adjusted for row in raci] == [False, True]


def test_copied_raci_row_is_marked_as_added() -> None:
    original = original_report()
    rows = raci_edits(original)

    raci = apply_raci_edits(original, original, [*rows, *rows]).raci

    assert [row.human_adjusted for row in raci] == [False, True]


def test_raci_row_breaking_the_one_a_rule_is_kept() -> None:
    # The one-A rule is a warning shown by the app, not a reason to reject the edit.
    original = original_report()
    edit = RaciEdit("Vendor follow-up", {"PM": "A", "Vendor manager": "A"})

    row = apply_raci_edits(original, original, [edit]).raci[0]

    assert [a.code for a in row.assignments] == [RaciCode.ACCOUNTABLE] * 2


def test_deleting_every_raci_row_leaves_an_empty_table() -> None:
    original = original_report()

    assert apply_raci_edits(original, original, []).raci == []


@pytest.mark.parametrize(
    ("edit", "field"),
    [
        (RaciEdit("", {"PM": "A"}), "activity"),
        (RaciEdit(None, {"PM": "A"}), "activity"),
        (RaciEdit("Vendor follow-up", {"PM": "X"}), "PM"),
    ],
)
def test_invalid_raci_value_is_rejected_with_its_row_and_field(edit: RaciEdit, field: str) -> None:
    original = original_report()

    with pytest.raises(EditRejected) as rejected:
        apply_raci_edits(original, original, [*raci_edits(original), edit])

    assert (rejected.value.row, rejected.value.field) == (2, field)


@pytest.mark.parametrize(
    "empty",
    [
        RaciEdit(None, {"PM": None, "Vendor manager": None}),
        RaciEdit("", {"PM": "", "Vendor manager": ""}),
        RaciEdit("   ", {"PM": None, "Vendor manager": ""}),
        RaciEdit(None, {}),
    ],
)
def test_empty_raci_row_is_dropped(empty: RaciEdit) -> None:
    original = original_report()

    assert apply_raci_edits(original, original, [*raci_edits(original), empty]) == original


def test_raci_row_with_codes_but_no_activity_is_still_rejected() -> None:
    original = original_report()
    rows = [*raci_edits(original), RaciEdit(None, {"PM": None}), RaciEdit(None, {"PM": "R"})]

    with pytest.raises(EditRejected) as rejected:
        apply_raci_edits(original, original, rows)

    assert (rejected.value.row, rejected.value.field) == (3, "activity")


def test_raci_table_of_only_empty_rows_ends_up_empty() -> None:
    original = original_report()

    assert apply_raci_edits(original, original, [RaciEdit(None, {"PM": None})]).raci == []


# Health


def test_label_override_sets_the_label_score_and_marks_it() -> None:
    original = original_report()

    edited = override_health(original, original, Dimension.QUALITY, HealthLabel.AT_RISK, None)

    quality = edited.health.quality
    assert (quality.score, quality.human_adjusted) == (LABEL_SCORES[HealthLabel.AT_RISK], True)
    assert quality.rationale == original.health.quality.rationale


def test_label_override_recalculates_the_overall_rating() -> None:
    original = original_report()  # scores 30, 55, 75, 45, 60: overall 53, Problematic

    edited = override_health(original, original, Dimension.SCHEDULE, HealthLabel.GOOD, None)

    assert overall_score(original.health) == 53
    assert overall_score(edited.health) == 64
    assert overall_label(edited.health) is HealthLabel.PROBLEMATIC


def test_note_without_a_label_change_keeps_the_ai_score() -> None:
    original = original_report()

    edited = override_health(
        original, original, Dimension.QUALITY, HealthLabel.GOOD, "  Tests are green.  "
    )

    quality = edited.health.quality
    assert (quality.score, quality.note) == (original.health.quality.score, "Tests are green.")
    assert quality.human_adjusted


def test_choosing_the_ai_label_with_no_note_restores_the_original() -> None:
    original = original_report()
    edited = override_health(original, original, Dimension.QUALITY, HealthLabel.AT_RISK, "Hm.")

    restored = override_health(original, edited, Dimension.QUALITY, HealthLabel.GOOD, "  ")

    assert restored == original


def test_health_override_keeps_other_edits() -> None:
    original = original_report()
    rows = risk_rows(original)[1:]
    current = apply_risk_edits(original, original, rows)

    edited = override_health(original, current, Dimension.SCOPE, HealthLabel.GOOD, None)

    assert edited.risks == current.risks


# Session


@pytest.fixture
def session(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    fake: dict[str, Any] = {}
    monkeypatch.setattr(st, "session_state", fake)
    return fake


def make_sample(sample_id: str = "vendor") -> Sample:
    report = original_report()
    return Sample.model_validate(
        {
            "id": sample_id,
            "title": "Vendor slipping",
            "badge": "recorded",
            "scenario": {"project_type": "software_delivery", "text": "The vendor is late."},
            "diagnosis": diagnosis_data(),
            "draft": report.model_dump(),
            "final": report.model_dump(),
            "changes": "Nothing yet.",
            "run": run_data(),
        }
    )


@pytest.mark.usefixtures("session")
def test_shown_report_is_none_before_a_sample_is_shown() -> None:
    assert state.shown_report() is None


@pytest.mark.usefixtures("session")
def test_shown_report_is_the_final_version_until_edited() -> None:
    sample = make_sample()
    state.show_sample(sample)

    assert state.shown_report() == sample.final


@pytest.mark.usefixtures("session")
def test_saved_edits_build_on_each_other() -> None:
    sample = make_sample()
    state.show_sample(sample)
    assert sample.final is not None

    state.save_risk_edits(risk_rows(sample.final)[1:])
    state.save_raci_edits([])
    state.save_health_override(Dimension.QUALITY, HealthLabel.AT_RISK, None)

    shown = state.shown_report()
    assert shown is not None
    assert ([r.id for r in shown.risks], shown.raci) == (["R2"], [])
    assert shown.health.quality.human_adjusted


@pytest.mark.usefixtures("session")
def test_showing_a_sample_clears_earlier_edits() -> None:
    state.show_sample(make_sample("vendor"))
    state.save_risk_edits([])

    other = make_sample("launch")
    state.show_sample(other)

    assert state.shown_report() == other.final


@pytest.mark.usefixtures("session")
def test_rejected_edit_leaves_the_shown_report_unchanged() -> None:
    sample = make_sample()
    state.show_sample(sample)
    assert sample.final is not None
    state.save_risk_edits(risk_rows(sample.final)[1:])
    before = state.shown_report()
    rows = risk_rows(sample.final)
    rows[0]["impact"] = 9

    with pytest.raises(EditRejected):
        state.save_risk_edits(rows)

    assert state.shown_report() == before


@pytest.mark.usefixtures("session")
def test_saving_without_a_shown_report_fails_clearly() -> None:
    with pytest.raises(LookupError, match="no report shown"):
        state.save_risk_edits([])


@pytest.mark.usefixtures("session")
def test_editor_key_changes_when_the_report_changes() -> None:
    sample = make_sample()
    state.show_sample(sample)
    shown = state.editor_key("risks")

    assert state.editor_key("risks") == shown
    state.save_risk_edits([])
    saved = state.editor_key("risks")
    state.show_sample(sample)

    assert len({shown, saved, state.editor_key("risks")}) == 3


@pytest.mark.usefixtures("session")
def test_rejected_edit_keeps_the_editor_key() -> None:
    # The same key keeps the visitor's pending changes in the table, so they can fix them.
    state.show_sample(make_sample())
    before = state.editor_key("risks")

    with pytest.raises(EditRejected):
        state.save_risk_edits([risk_data(likelihood=9)])

    assert state.editor_key("risks") == before


def test_drafts_are_never_edited(session: dict[str, Any]) -> None:
    sample = make_sample()
    state.show_sample(sample)

    state.save_risk_edits([])

    shown = state.shown_sample()
    assert shown is not None and shown.draft == sample.draft


# Live runs


def make_live_run(with_report: bool = True) -> LiveRun:
    return LiveRun.model_validate(
        {
            "scenario": {"project_type": "software_delivery", "text": "Our launch is slipping."},
            "diagnosis": diagnosis_data(),
            "report": original_report().model_dump() if with_report else None,
            "run": {
                "provider": "anthropic",
                "model": "claude-haiku-5-5",
                "prompt_versions": {"diagnose": "v1", "generate": "v1"},
                "ran_at": datetime(2026, 12, 27, 9, 30, tzinfo=UTC),
                "language": "en",
                "diagnose_ms": 8_000,
                "generate_ms": 30_000 if with_report else None,
                "input_tokens": 3_000,
                "output_tokens": 9_000,
            },
        }
    )


@pytest.mark.usefixtures("session")
def test_shown_report_of_a_live_run_is_the_ai_report_until_edited() -> None:
    run = make_live_run()
    state.show_live_run(run)

    assert state.shown_live_run() == run
    assert state.shown_sample() is None
    assert state.shown_report() == run.report


@pytest.mark.usefixtures("session")
def test_live_run_without_a_report_has_nothing_to_edit() -> None:
    state.show_live_run(make_live_run(with_report=False))

    assert state.shown_report() is None
    with pytest.raises(LookupError, match="no report shown"):
        state.save_raci_edits([])


@pytest.mark.usefixtures("session")
def test_edits_on_a_live_report_are_marked_against_the_ai_report() -> None:
    run = make_live_run()
    state.show_live_run(run)

    state.save_health_override(Dimension.QUALITY, HealthLabel.AT_RISK, None)

    shown = state.shown_report()
    assert shown is not None
    assert shown.health.quality.human_adjusted
    assert not shown.health.scope.human_adjusted


@pytest.mark.usefixtures("session")
def test_a_live_run_and_a_sample_replace_each_other_and_clear_edits() -> None:
    state.show_sample(make_sample())
    state.save_risk_edits([])
    run = make_live_run()

    state.show_live_run(run)
    assert state.shown_sample() is None
    assert state.shown_report() == run.report

    state.save_raci_edits([])
    sample = make_sample()
    state.show_sample(sample)
    assert state.shown_live_run() is None
    assert state.shown_report() == sample.final


@pytest.mark.usefixtures("session")
def test_live_action_waits_until_finished() -> None:
    assert state.pending_live_action() is None

    state.request_live_action("analyze")
    assert state.pending_live_action() == "analyze"

    state.finish_live_action(None)
    assert state.pending_live_action() is None
    assert state.live_error() is None


@pytest.mark.usefixtures("session")
def test_failed_live_action_keeps_its_error_until_one_works() -> None:
    state.request_live_action("analyze")
    state.finish_live_action("timeout")
    assert state.live_error() == "timeout"

    state.request_live_action("retry")
    state.finish_live_action(None)
    assert state.live_error() is None


# Regeneration


def regenerated_report(**sections: Any) -> Report:
    """What the engine returns: a report whose given sections are the AI's new version."""
    return Report.model_validate(original_report().model_dump() | sections)


def new_risk(risk_id: str, description: str) -> dict[str, Any]:
    return risk_data() | {"id": risk_id, "description": description}


def new_row(activity: str) -> dict[str, Any]:
    return {"activity": activity, "assignments": [{"role": "PM", "code": "A"}]}


def with_edited_first_risk(original: Report) -> Report:
    rows = risk_rows(original)
    rows[0]["mitigation"] = "Mine."
    return apply_risk_edits(original, original, rows)


def test_human_adjusted_risk_survives_and_the_others_are_replaced() -> None:
    original = original_report()
    current = with_edited_first_risk(original)
    answer = regenerated_report(risks=[new_risk("R2", "New risk.")])

    _, after = apply_regeneration(original, current, answer, ReportSection.RISKS)

    assert after.risks[0] == current.risks[0]
    assert [risk.description for risk in after.risks[1:]] == ["New risk."]
    assert not after.risks[1].human_adjusted


def test_new_risk_that_reuses_a_locked_id_gets_an_unused_one() -> None:
    original = original_report()
    answer = regenerated_report(risks=[new_risk("R1", "Other risk."), new_risk("R2", "Third.")])

    _, after = apply_regeneration(
        original, with_edited_first_risk(original), answer, ReportSection.RISKS
    )

    assert [(risk.id, risk.description) for risk in after.risks[1:]] == [
        ("R3", "Other risk."),
        ("R2", "Third."),
    ]


def test_repeated_ids_in_the_answer_are_made_unique() -> None:
    original = original_report()
    answer = regenerated_report(risks=[new_risk("R1", "A."), new_risk("R1", "B.")])

    _, after = apply_regeneration(original, original, answer, ReportSection.RISKS)

    assert [risk.id for risk in after.risks] == ["R1", "R2"]


def test_locked_risk_repeated_by_the_ai_is_not_added_twice() -> None:
    original = original_report()
    current = with_edited_first_risk(original)
    answer = regenerated_report(risks=[new_risk("R1", original.risks[0].description.upper())])

    _, after = apply_regeneration(original, current, answer, ReportSection.RISKS)

    assert after.risks == [current.risks[0]]


def test_human_adjusted_raci_row_survives_and_is_not_added_twice() -> None:
    original = original_report()
    edited = RaciEdit("Vendor follow-up", {"PM": "R", "Vendor manager": "A"})
    current = apply_raci_edits(original, original, [edited])
    answer = regenerated_report(raci=[new_row("vendor  follow-up"), new_row("Freeze scope")])

    _, after = apply_regeneration(original, current, answer, ReportSection.RACI)

    assert after.raci[0] == current.raci[0]
    assert [row.activity for row in after.raci] == ["Vendor follow-up", "Freeze scope"]


def test_human_adjusted_health_label_and_note_survive() -> None:
    original = original_report()
    current = override_health(original, original, Dimension.SCOPE, HealthLabel.GOOD, "Agreed.")
    health = {d.value: {"score": 10, "rationale": "New rationale."} for d in Dimension}

    new_original, after = apply_regeneration(
        original, current, regenerated_report(health=health), ReportSection.HEALTH
    )

    assert after.health.scope == current.health.scope
    assert new_original.health.scope == original.health.scope
    assert after.health.schedule.rationale == "New rationale."
    assert not after.health.schedule.human_adjusted


@pytest.mark.parametrize("section", list(ReportSection))
def test_regeneration_changes_only_its_section(section: ReportSection) -> None:
    original = original_report()
    current = with_edited_first_risk(original)
    data = original.model_dump()
    data["stakeholder_updates"]["executive"] = "Short."

    _, after = apply_regeneration(original, current, Report.model_validate(data), section)

    for other in set(ReportSection) - {section}:
        assert getattr(after, other.value) == getattr(current, other.value)


def test_later_edits_mark_only_what_the_visitor_changed() -> None:
    original = original_report()
    answer = regenerated_report(risks=[new_risk("R2", "New risk."), new_risk("R5", "Newer.")])
    new_original, after = apply_regeneration(
        original, with_edited_first_risk(original), answer, ReportSection.RISKS
    )
    rows = risk_rows(after)
    rows[2]["owner"] = "Me"

    risks = apply_risk_edits(new_original, after, rows).risks

    assert [risk.human_adjusted for risk in risks] == [True, False, True]


def test_putting_the_ai_value_back_still_unmarks_a_kept_risk() -> None:
    original = original_report()
    answer = regenerated_report(risks=[new_risk("R2", "New risk.")])
    new_original, after = apply_regeneration(
        original, with_edited_first_risk(original), answer, ReportSection.RISKS
    )
    rows = risk_rows(after)
    rows[0]["mitigation"] = original.risks[0].mitigation

    assert not apply_risk_edits(new_original, after, rows).risks[0].human_adjusted


def save_regenerated(section: ReportSection) -> None:
    run = state.shown_live_run()
    assert run is not None
    info = run.run.model_copy(update={"regenerations": run.run.regenerations + 1})
    state.save_regeneration(section, original_report(), info)


@pytest.mark.usefixtures("session")
def test_regeneration_flags_the_related_sections() -> None:
    state.show_live_run(make_live_run())
    key = state.editor_key("risks")

    save_regenerated(ReportSection.RECOVERY_PLAN)

    flagged = {section for section in ReportSection if state.outdated_by(section)}
    assert flagged == {ReportSection.RACI, ReportSection.STAKEHOLDER_UPDATES}
    assert state.outdated_by(ReportSection.RACI) == (ReportSection.RECOVERY_PLAN,)
    run = state.shown_live_run()
    assert run is not None and run.run.regenerations == 1
    assert state.editor_key("risks") != key


@pytest.mark.usefixtures("session")
def test_flags_add_up_and_clear_when_the_section_is_regenerated_or_dismissed() -> None:
    state.show_live_run(make_live_run())
    for section in (ReportSection.RISKS, ReportSection.RECOVERY_PLAN, ReportSection.RISKS):
        save_regenerated(section)

    # The risks changed last, so they are listed last, once.
    assert state.outdated_by(ReportSection.STAKEHOLDER_UPDATES) == (
        ReportSection.RECOVERY_PLAN,
        ReportSection.RISKS,
    )
    save_regenerated(ReportSection.STAKEHOLDER_UPDATES)
    assert state.outdated_by(ReportSection.STAKEHOLDER_UPDATES) == ()

    assert state.outdated_by(ReportSection.HEALTH)
    state.dismiss_outdated(ReportSection.HEALTH)
    assert state.outdated_by(ReportSection.HEALTH) == ()
    assert state.outdated_by(ReportSection.RACI), "other flags stay"


@pytest.mark.usefixtures("session")
def test_showing_another_result_clears_flags_and_requests(session: dict[str, Any]) -> None:
    state.show_live_run(make_live_run())
    save_regenerated(ReportSection.RISKS)
    session["box"] = "Shorter."
    state.request_regeneration(ReportSection.RISKS, "box")

    state.show_sample(make_sample())

    assert not any(state.outdated_by(section) for section in ReportSection)
    assert state.regeneration_request() is None


@pytest.mark.usefixtures("session")
def test_a_sample_cannot_be_regenerated() -> None:
    state.show_sample(make_sample())

    with pytest.raises(LookupError, match="Only a Live report"):
        state.save_regeneration(ReportSection.RISKS, original_report(), make_live_run().run)


@pytest.mark.parametrize("blank", [None, "", "  \n "])
def test_blank_feedback_asks_for_nothing(session: dict[str, Any], blank: str | None) -> None:
    session["box"] = blank

    state.request_regeneration(ReportSection.RACI, "box")

    assert state.pending_live_action() is None
    assert state.regeneration_request() is None


def test_feedback_is_trimmed_and_capped(session: dict[str, Any]) -> None:
    session["box"] = "  " + "x" * (FEEDBACK_MAX_CHARS + 1)

    state.request_regeneration(ReportSection.RACI, "box")

    asked = state.regeneration_request()
    assert asked is not None and asked.feedback == "x" * FEEDBACK_MAX_CHARS
    assert state.pending_live_action() == state.REGENERATE


def test_feedback_is_kept_after_a_failure_and_dropped_after_success(
    session: dict[str, Any],
) -> None:
    session["box"] = "Shorter."
    state.request_regeneration(ReportSection.RACI, "box")

    state.finish_live_action("timeout")
    assert state.regeneration_request() is not None

    state.finish_live_action(None)
    assert state.regeneration_request() is None
