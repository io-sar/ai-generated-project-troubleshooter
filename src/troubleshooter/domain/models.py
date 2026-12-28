"""The report schema that every engine returns.

Model docstrings become schema descriptions that the LLM reads, so they describe the data
only. Notes for developers go in comments.

Models are frozen, so only `ui/state.py` changes a report, by making an updated copy.
Unknown fields are rejected, so LLM output can't carry extra data past validation.
Derived values (labels, overall rating, risk score) are calculated in `scoring`, not stored.
"""

from datetime import date, datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    StringConstraints,
    field_validator,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from troubleshooter.domain.codes import (
    EscalationLevel,
    InputClassification,
    ProjectType,
    RaciCode,
    ReportSource,
)

SCENARIO_MAX_CHARS = 4000
FEEDBACK_MAX_CHARS = 500
SCORE_MIN, SCORE_MAX = 0, 100
RATING_MIN, RATING_MAX = 1, 5

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Score = Annotated[int, Field(ge=SCORE_MIN, le=SCORE_MAX)]
Rating = Annotated[int, Field(ge=RATING_MIN, le=RATING_MAX)]

# Human edits live on the report so the app and the export read one object (ADR 0005).
# They are left out of the JSON Schema, so the LLM is never offered them.
HumanAdjusted = SkipJsonSchema[bool]
HumanNote = SkipJsonSchema[Text | None]
# The schema hides these, but Pydantic still accepts them, so an LLM answer that sets any of
# them is rejected before validation.
HUMAN_FIELDS = frozenset({"human_adjusted", "note"})


class DomainModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Scenario(DomainModel):
    project_type: ProjectType
    text: Annotated[Text, StringConstraints(max_length=SCENARIO_MAX_CHARS)]
    # Only samples have key points; a Live scenario is the visitor's free text.
    key_points: list[Text] = []


class Signal(DomainModel):
    """One fact from the scenario that points to a problem. Risks link back by `id`."""

    id: Text
    observation: Text
    evidence: Text


class Diagnosis(DomainModel):
    classification: InputClassification
    summary: Text
    signals: list[Signal]
    things_to_watch: list[Text]


class DimensionHealth(DomainModel):
    score: Score
    rationale: Text
    human_adjusted: HumanAdjusted = False
    # The visitor's note sits beside the AI rationale, which stays unchanged.
    note: HumanNote = None


class HealthScores(DomainModel):
    schedule: DimensionHealth
    scope: DimensionHealth
    quality: DimensionHealth
    risk_control: DimensionHealth
    stakeholder_confidence: DimensionHealth


class Risk(DomainModel):
    id: Text
    description: Text
    likelihood: Rating
    impact: Rating
    owner: Text
    mitigation: Text
    escalation: EscalationLevel
    signal_ids: list[Text]
    human_adjusted: HumanAdjusted = False


class Action(DomainModel):
    description: Text
    owner: Text
    success_signal: Text


class Sprint(DomainModel):
    goal: Text
    actions: Annotated[list[Action], Field(min_length=1)]


class RecoveryPlan(DomainModel):
    """Three two-week sprints over six weeks, in this order."""

    stabilize: Sprint
    recover: Sprint
    sustain: Sprint


class StakeholderUpdates(DomainModel):
    executive: Text
    delivery_team: Text
    customer: Text


class DecisionOption(DomainModel):
    title: Text
    trade_offs: Text


class DecisionMemo(DomainModel):
    context: Text
    options: Annotated[list[DecisionOption], Field(min_length=2, max_length=4)]
    recommendation: Text
    success_metrics: Annotated[list[Text], Field(min_length=1)]


class RaciAssignment(DomainModel):
    role: Text
    code: RaciCode


class RaciRow(DomainModel):
    """One activity. Roles left out have no part in it."""

    # The one-A rule is checked in `raci`, not here, because a broken row must still load
    # so the app can show a warning instead of rejecting the report.
    activity: Text
    assignments: list[RaciAssignment]
    human_adjusted: HumanAdjusted = False


# Structured output needs an object at the top, so these wrap the two sections that are lists
# when one of them is regenerated on its own.
class RiskRegister(DomainModel):
    risks: list[Risk]


class RaciMatrix(DomainModel):
    raci: list[RaciRow]


class Report(DomainModel):
    health: HealthScores
    risks: list[Risk]
    recovery_plan: RecoveryPlan
    stakeholder_updates: StakeholderUpdates
    decision_memo: DecisionMemo
    raci: list[RaciRow]


# Not sent to an LLM, so these docstrings are for developers.
class RunInfo(DomainModel):
    """How a sample was recorded: the model and prompt versions behind its diagnosis and draft.

    `prompt_versions` maps each stage's prompt ID to its version, such as {"diagnose": "v1"}.
    `prompt_fingerprints` maps the same IDs to the SHA-256 of the prompt file used, so a
    later edit to that file can be caught.
    """

    provider: Text
    model: Text
    prompt_versions: dict[Text, Text]
    prompt_fingerprints: dict[Text, Text]
    recorded_on: date


class Sample(DomainModel):
    """A stored demo run: the scenario, the AI's diagnosis and draft, and the final version.

    `changes` is the "What I changed" note, in Markdown. `run` says how it was recorded.
    `draft` and `final` are both missing for a project that got no full report, such as a
    healthy one.
    `covered_by` says where the final version covers each key point, in the same order
    as `scenario.key_points`. The author writes it while reviewing the sample.
    """

    id: Text
    title: Text
    badge: ReportSource
    scenario: Scenario
    diagnosis: Diagnosis
    draft: Report | None = None
    final: Report | None = None
    changes: Text
    covered_by: list[Text] = []
    run: RunInfo

    @model_validator(mode="after")
    def _draft_and_final_come_together(self) -> Sample:
        if (self.draft is None) != (self.final is None):
            raise ValueError("a sample has both a draft and a final version, or neither")
        if self.covered_by and len(self.covered_by) != len(self.scenario.key_points):
            raise ValueError("covered_by needs one entry per key point, in the same order")
        return self

    @field_validator("badge")
    @classmethod
    def _badge_is_not_live(cls, badge: ReportSource) -> ReportSource:
        if badge is ReportSource.LIVE:
            raise ValueError("a sample is a stored run, so its badge can't be live")
        return badge


class LiveRunInfo(DomainModel):
    """How a Live run was made, shown under the hood so a reader can trace it.

    `prompt_versions` maps each stage's prompt ID to its version, as in `RunInfo`.
    `generate_ms` is None when stage 2 didn't run or didn't finish. The token counts cover
    every model call of the run, repair calls and regenerated sections included.
    `regenerations` counts the sections written again with the visitor's feedback.
    `language` is the code of the language the analysis is written in, such as "en".
    """

    provider: Text
    model: Text
    language: Text
    prompt_versions: dict[Text, Text]
    ran_at: datetime
    diagnose_ms: NonNegativeInt
    generate_ms: NonNegativeInt | None = None
    input_tokens: NonNegativeInt
    output_tokens: NonNegativeInt
    regenerations: NonNegativeInt = 0


class LiveRun(DomainModel):
    """A visitor's Live run: their scenario, the AI's diagnosis and, if one was written, its
    report.

    `report` is None for a project that needs no full report, and while stage 2 is still to
    run or has failed. The engine decides which projects get a report (`triage`), so it
    isn't checked again here. Kept only in the visitor's session.
    """

    scenario: Scenario
    diagnosis: Diagnosis
    report: Report | None = None
    run: LiveRunInfo
