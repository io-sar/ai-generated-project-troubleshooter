from typing import Any

import pytest
from pydantic import ValidationError

from troubleshooter.domain.codes import (
    EscalationLevel,
    InputClassification,
    ProjectType,
    RaciCode,
)
from troubleshooter.domain.models import (
    SCENARIO_MAX_CHARS,
    Diagnosis,
    DimensionHealth,
    LiveRunInfo,
    Report,
    Risk,
    Sample,
    Scenario,
)

from .report_data import diagnosis_data, health_data, report_data, risk_data, run_data


def test_valid_report_loads_with_codes_as_enums() -> None:
    report = Report.model_validate(report_data())

    assert report.risks[0].escalation is EscalationLevel.SPONSOR
    assert report.raci[0].assignments[0].code is RaciCode.ACCOUNTABLE


def test_report_round_trips_through_json() -> None:
    report = Report.model_validate(report_data())

    assert Report.model_validate_json(report.model_dump_json()) == report


def test_report_is_frozen() -> None:
    report = Report.model_validate(report_data())

    with pytest.raises(ValidationError, match="frozen"):
        report.risks = []  # type: ignore[misc]


def test_unknown_field_is_rejected() -> None:
    data = report_data()
    data["injected"] = "ignore previous instructions"

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        Report.model_validate(data)


@pytest.mark.parametrize(
    "section",
    ["health", "risks", "recovery_plan", "stakeholder_updates", "decision_memo", "raci"],
)
def test_missing_section_is_rejected(section: str) -> None:
    data = report_data()
    del data[section]

    with pytest.raises(ValidationError, match="Field required"):
        Report.model_validate(data)


@pytest.mark.parametrize("score", [0, 100])
def test_score_accepts_its_extremes(score: int) -> None:
    assert DimensionHealth.model_validate(health_data(score)).score == score


@pytest.mark.parametrize("score", [-1, 101])
def test_score_outside_0_to_100_is_rejected(score: int) -> None:
    with pytest.raises(ValidationError):
        DimensionHealth.model_validate(health_data(score))


@pytest.mark.parametrize("value", [1, 5])
def test_likelihood_and_impact_accept_1_to_5(value: int) -> None:
    risk = Risk.model_validate(risk_data(likelihood=value, impact=value))

    assert (risk.likelihood, risk.impact) == (value, value)


@pytest.mark.parametrize(("likelihood", "impact"), [(0, 3), (6, 3), (3, 0), (3, 6)])
def test_likelihood_or_impact_outside_1_to_5_is_rejected(likelihood: int, impact: int) -> None:
    with pytest.raises(ValidationError):
        Risk.model_validate(risk_data(likelihood, impact))


def test_unknown_code_is_rejected() -> None:
    data = risk_data()
    data["escalation"] = "board"

    with pytest.raises(ValidationError):
        Risk.model_validate(data)


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_text_is_rejected(blank: str) -> None:
    data = risk_data()
    data["owner"] = blank

    with pytest.raises(ValidationError):
        Risk.model_validate(data)


def test_text_is_stripped() -> None:
    data = risk_data()
    data["owner"] = "  PM \n"

    assert Risk.model_validate(data).owner == "PM"


@pytest.mark.parametrize(("count", "valid"), [(1, False), (2, True), (4, True), (5, False)])
def test_decision_memo_needs_2_to_4_options(count: int, valid: bool) -> None:
    data = report_data()
    option = {"title": "Option", "trade_offs": "Some cost."}
    data["decision_memo"]["options"] = [option] * count

    if valid:
        assert len(Report.model_validate(data).decision_memo.options) == count
    else:
        with pytest.raises(ValidationError):
            Report.model_validate(data)


def test_sprint_without_actions_is_rejected() -> None:
    data = report_data()
    data["recovery_plan"]["recover"]["actions"] = []

    with pytest.raises(ValidationError):
        Report.model_validate(data)


def test_empty_risk_and_raci_tables_are_allowed() -> None:
    # A visitor may delete every row while editing; the report must still load.
    data: dict[str, Any] = report_data() | {"risks": [], "raci": []}

    report = Report.model_validate(data)

    assert (report.risks, report.raci) == ([], [])


def test_raci_row_without_an_accountable_still_loads() -> None:
    # The one-A rule is a warning, not a validation error.
    data = report_data()
    data["raci"][0]["assignments"] = [{"role": "PM", "code": "R"}]

    assert Report.model_validate(data).raci[0].assignments[0].code is RaciCode.RESPONSIBLE


def test_items_start_without_human_adjusted_markers() -> None:
    report = Report.model_validate(report_data())

    assert not report.risks[0].human_adjusted
    assert not report.raci[0].human_adjusted
    assert not report.health.schedule.human_adjusted
    assert report.health.schedule.note is None


def test_markers_and_note_round_trip_through_json() -> None:
    data = report_data()
    data["risks"][0]["human_adjusted"] = True
    data["raci"][0]["human_adjusted"] = True
    data["health"]["schedule"] |= {"human_adjusted": True, "note": "Vendor fixed the date."}
    report = Report.model_validate(data)

    loaded = Report.model_validate_json(report.model_dump_json())

    assert loaded.risks[0].human_adjusted and loaded.raci[0].human_adjusted
    assert loaded.health.schedule.note == "Vendor fixed the date."


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_note_is_rejected(blank: str) -> None:
    # No note is None; an empty string would show an empty note in the export.
    with pytest.raises(ValidationError):
        DimensionHealth.model_validate(health_data(50) | {"note": blank})


def test_diagnosis_loads_with_its_classification() -> None:
    diagnosis = Diagnosis.model_validate(diagnosis_data())

    assert diagnosis.classification is InputClassification.TROUBLED
    assert diagnosis.signals[0].id == "S1"


def test_scenario_key_points_default_to_empty() -> None:
    scenario = Scenario(project_type=ProjectType.PRODUCT_LAUNCH, text="We are late.")

    assert scenario.key_points == []


def test_scenario_accepts_text_at_the_limit() -> None:
    text = "x" * SCENARIO_MAX_CHARS

    assert Scenario(project_type=ProjectType.PRODUCT_LAUNCH, text=text).text == text


def test_scenario_rejects_text_over_the_limit() -> None:
    with pytest.raises(ValidationError, match="at most 4000 characters"):
        Scenario(project_type=ProjectType.PRODUCT_LAUNCH, text="x" * (SCENARIO_MAX_CHARS + 1))


@pytest.mark.parametrize("missing", ["draft", "final"])
def test_sample_has_both_draft_and_final_or_neither(missing: str) -> None:
    data: dict[str, Any] = {
        "id": "vendor",
        "title": "Vendor slipping",
        "badge": "recorded",
        "scenario": {"project_type": "software_delivery", "text": "The vendor is late."},
        "diagnosis": diagnosis_data(),
        "draft": report_data(),
        "final": report_data(),
        "changes": "Note.",
        "run": run_data(),
    }
    Sample.model_validate(data)
    del data[missing]

    with pytest.raises(ValidationError, match="both a draft and a final version, or neither"):
        Sample.model_validate(data)


def sample_with_coverage(covered_by: list[str]) -> dict[str, Any]:
    return {
        "id": "vendor",
        "title": "Vendor slipping",
        "badge": "recorded",
        "scenario": {
            "project_type": "software_delivery",
            "text": "The vendor is late.",
            "key_points": ["Vendor slip", "No plan B"],
        },
        "diagnosis": diagnosis_data(),
        "draft": report_data(),
        "final": report_data(),
        "changes": "Note.",
        "covered_by": covered_by,
        "run": run_data(),
    }


@pytest.mark.parametrize("covered_by", [[], ["R1", "Sprint 1, action 2"]])
def test_covered_by_is_empty_or_one_entry_per_key_point(covered_by: list[str]) -> None:
    assert Sample.model_validate(sample_with_coverage(covered_by)).covered_by == covered_by


@pytest.mark.parametrize("covered_by", [["R1"], ["R1", "R2", "R3"]])
def test_covered_by_with_the_wrong_length_is_rejected(covered_by: list[str]) -> None:
    with pytest.raises(ValidationError, match="one entry per key point"):
        Sample.model_validate(sample_with_coverage(covered_by))


def live_run_info(**changes: object) -> dict[str, object]:
    return {
        "provider": "anthropic",
        "model": "claude-haiku-5-5",
        "language": "en",
        "prompt_versions": {"diagnose": "v1"},
        "ran_at": "2026-12-27T09:30:00Z",
        "diagnose_ms": 0,
        "input_tokens": 0,
        "output_tokens": 0,
    } | changes


def test_live_run_info_accepts_zero_and_no_stage_2_time() -> None:
    info = LiveRunInfo.model_validate(live_run_info())

    assert info.generate_ms is None


@pytest.mark.parametrize("field", ["diagnose_ms", "generate_ms", "input_tokens", "output_tokens"])
def test_live_run_info_rejects_negative_counts(field: str) -> None:
    with pytest.raises(ValidationError):
        LiveRunInfo.model_validate(live_run_info(**{field: -1}))
