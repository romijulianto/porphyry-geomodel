"""Date logic of the laboratory chain: drilled, received, reported."""

from datetime import date

from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.validation import DefectType, Severity, ValidationIssue


class ReportedBeforeReceivedRule:
    """A laboratory cannot report a batch before it received it."""

    defect_type = DefectType.REPORTED_BEFORE_RECEIVED
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per assay whose report date is before its receipt date."""
        return [
            ValidationIssue(
                self.defect_type,
                self.severity,
                "assay",
                a.hole_id,
                a.sample_id,
                f"reported {a.reported_on} before it was received {a.received_on}",
            )
            for a in database.assays
            if a.received_on is not None
            and a.reported_on is not None
            and a.reported_on < a.received_on
        ]


class ReceivedBeforeDrilledRule:
    """A sample cannot reach the laboratory before its hole was drilled.

    The collar table carries ``drilled_on``; a hole without a date is not tested.
    """

    defect_type = DefectType.RECEIVED_BEFORE_DRILLED
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per assay received before the collar's drilling date."""
        drilled: dict[str, date] = {}
        for c in database.collars:
            if c.drilled_on is not None:
                drilled.setdefault(c.hole_id, c.drilled_on)
        return [
            ValidationIssue(
                self.defect_type,
                self.severity,
                "assay",
                a.hole_id,
                a.sample_id,
                f"received {a.received_on} before the hole was drilled {drilled[a.hole_id]}",
            )
            for a in database.assays
            if a.received_on is not None
            and a.hole_id in drilled
            and a.received_on < drilled[a.hole_id]
        ]
