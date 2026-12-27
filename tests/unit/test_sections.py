import pytest

from troubleshooter.domain.codes import ReportSection
from troubleshooter.domain.models import Report
from troubleshooter.domain.sections import related_sections


def test_every_section_is_a_report_field_in_reading_order() -> None:
    assert [section.value for section in ReportSection] == list(Report.model_fields)


@pytest.mark.parametrize("section", list(ReportSection))
def test_a_section_never_outdates_itself(section: ReportSection) -> None:
    assert section not in related_sections(section)


def test_stakeholder_updates_outdate_nothing() -> None:
    assert related_sections(ReportSection.STAKEHOLDER_UPDATES) == ()


def test_new_risks_may_outdate_health_the_plan_and_the_updates() -> None:
    assert set(related_sections(ReportSection.RISKS)) == {
        ReportSection.HEALTH,
        ReportSection.RECOVERY_PLAN,
        ReportSection.STAKEHOLDER_UPDATES,
    }
