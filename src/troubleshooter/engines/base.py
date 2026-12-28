"""The engine contracts: analysis, shared by every mode, and regeneration, for Live mode."""

from typing import Protocol

from troubleshooter.domain.codes import ReportSection
from troubleshooter.domain.models import Diagnosis, Report, Scenario


class AnalysisEngine(Protocol):
    """Turns a scenario into a diagnosis, then into the AI's report."""

    def diagnose(self, scenario: Scenario) -> Diagnosis:
        """Return what is wrong with the project, and whether it's a troubled project at all."""
        ...

    def generate(self, scenario: Scenario, diagnosis: Diagnosis) -> Report:
        """Return the AI's report for a troubled project."""
        ...


class SectionRegenerator(Protocol):
    """Writes one section of a report again, following the visitor's feedback."""

    def regenerate(
        self,
        scenario: Scenario,
        diagnosis: Diagnosis,
        report: Report,
        section: ReportSection,
        feedback: str,
    ) -> Report:
        """Return `report` with the AI's new version of `section`; the rest is unchanged.

        The new section may lack human-adjusted items. `ui.state` puts them back.
        """
        ...
