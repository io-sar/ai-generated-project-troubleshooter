"""Which report sections depend on each other. The one place this rule lives."""

from troubleshooter.domain.codes import ReportSection

# When the key section is regenerated, the sections listed may no longer match it.
_RELATED: dict[ReportSection, tuple[ReportSection, ...]] = {
    ReportSection.HEALTH: (ReportSection.STAKEHOLDER_UPDATES, ReportSection.DECISION_MEMO),
    ReportSection.RISKS: (
        ReportSection.HEALTH,
        ReportSection.RECOVERY_PLAN,
        ReportSection.STAKEHOLDER_UPDATES,
    ),
    ReportSection.RECOVERY_PLAN: (ReportSection.RACI, ReportSection.STAKEHOLDER_UPDATES),
    ReportSection.STAKEHOLDER_UPDATES: (),
    ReportSection.DECISION_MEMO: (ReportSection.RECOVERY_PLAN, ReportSection.STAKEHOLDER_UPDATES),
    ReportSection.RACI: (ReportSection.RECOVERY_PLAN,),
}


def related_sections(section: ReportSection) -> tuple[ReportSection, ...]:
    """Return the sections that may be out of date once `section` is regenerated."""
    return _RELATED[section]
