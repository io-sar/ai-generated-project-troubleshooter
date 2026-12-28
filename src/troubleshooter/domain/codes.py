"""Fixed values used across the report.

Values are stored as these codes (in samples, LLM output and session state) and are
translated only for display, so a code must never change once samples are recorded.
"""

from enum import StrEnum


class ProjectType(StrEnum):
    SOFTWARE_DELIVERY = "software_delivery"
    AI_IMPLEMENTATION = "ai_implementation"
    SERVICE_MIGRATION = "service_migration"
    PRODUCT_LAUNCH = "product_launch"


class Dimension(StrEnum):
    SCHEDULE = "schedule"
    SCOPE = "scope"
    QUALITY = "quality"
    RISK_CONTROL = "risk_control"
    STAKEHOLDER_CONFIDENCE = "stakeholder_confidence"


class HealthLabel(StrEnum):
    GOOD = "good"
    PROBLEMATIC = "problematic"
    AT_RISK = "at_risk"


class EscalationLevel(StrEnum):
    TEAM = "team"
    PM = "pm"
    SPONSOR = "sponsor"
    STEERING = "steering"


class ReportSection(StrEnum):
    """The report's sections. Each value is the section's field name on `Report`."""

    HEALTH = "health"
    RISKS = "risks"
    RECOVERY_PLAN = "recovery_plan"
    STAKEHOLDER_UPDATES = "stakeholder_updates"
    DECISION_MEMO = "decision_memo"
    RACI = "raci"


class RaciCode(StrEnum):
    RESPONSIBLE = "R"
    ACCOUNTABLE = "A"
    CONSULTED = "C"
    INFORMED = "I"


class ReportSource(StrEnum):
    """Where a report came from. Shown to visitors as the report's badge."""

    RECORDED = "recorded"
    LIVE = "live"


class InputClassification(StrEnum):
    """What stage 1 decided the visitor's text is. See `triage.needs_report` for stage 2."""

    TROUBLED = "troubled"
    HEALTHY = "healthy"
    TOO_THIN = "too_thin"
    OFF_TOPIC = "off_topic"
