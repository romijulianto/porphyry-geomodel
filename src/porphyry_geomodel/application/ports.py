"""Ports: the interfaces the use cases need from the outside world (``typing.Protocol``)."""

from collections.abc import Sequence
from typing import Protocol

from porphyry_geomodel.application.results import (
    CompositeResult,
    QaqcReview,
    ValidationReport,
)
from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.validation import DefectType, Severity, ValidationIssue


class DrillholeRepository(Protocol):
    """Loads the (unvalidated) drillhole database."""

    def load(self) -> DrillholeDatabase:
        """Read every table."""
        ...


class ValidationRule(Protocol):
    """One validation check, one defect type. New rules are added without touching the validator."""

    defect_type: DefectType
    severity: Severity

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """Return one issue per violation found."""
        ...


class ValidationReportWriter(Protocol):
    """Persists a validation report."""

    def write(self, report: ValidationReport) -> None:
        """Write ``validation_report.md`` and ``issues.csv`` (or equivalents)."""
        ...


class QaqcRenderer(Protocol):
    """Draws the QA/QC charts and summary of a review."""

    def render(self, review: QaqcReview) -> None:
        """Write CRM control charts, blank chart, duplicate scatter and HARD plot."""
        ...


class QaqcActionWriter(Protocol):
    """Persists what the QA/QC review asks for: the re-assay list and the impact analysis."""

    def write(self, review: QaqcReview) -> None:
        """Write the re-assay request list and the batch impact analysis."""
        ...


class CompositeStore(Protocol):
    """Persists composites."""

    def save(self, result: CompositeResult, composites: Sequence[Composite]) -> None:
        """Write the composites and the capping thresholds."""
        ...
