"""Use case: validate the drillhole database against the integrity rules."""

from collections.abc import Sequence

from porphyry_geomodel.application.ports import (
    DrillholeRepository,
    ValidationReportWriter,
    ValidationRule,
)
from porphyry_geomodel.application.results import ValidationReport
from porphyry_geomodel.application.validation import default_rules


class ValidateDatabase:
    """Runs every validation rule and hands the report to the writer."""

    def __init__(
        self,
        repository: DrillholeRepository,
        writer: ValidationReportWriter,
        rules: Sequence[ValidationRule] | None = None,
    ) -> None:
        """Wire the repository, the report writer and (optionally) a custom rule set."""
        self._repository = repository
        self._writer = writer
        self._rules = list(rules) if rules is not None else default_rules()

    def execute(self) -> ValidationReport:
        """Load the database, apply all rules, write and return the report."""
        database = self._repository.load()
        issues = [issue for rule in self._rules for issue in rule.check(database)]
        report = ValidationReport(
            issues=tuple(issues),
            tables_checked={
                "collar": len(database.collars),
                "survey": len(database.surveys),
                "assay": len(database.assays),
                "lithology": len(database.lithologies),
                "qc": len(database.qc_samples),
            },
        )
        self._writer.write(report)
        return report
