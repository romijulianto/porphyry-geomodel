"""Integrity rules of the normalised assay store: samples, dispatches and results (ADR-0031).

A database loaded from the flat layout has no store records, so none of these rules fires there.
"""

from porphyry_geomodel.domain.assay_store import ELEMENT_UNITS, ResultType
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.validation import DefectType, Severity, ValidationIssue


def _hole_of(database: DrillholeDatabase) -> dict[str, str]:
    owner: dict[str, str] = {}
    for s in database.samples:
        owner.setdefault(s.sample_id, s.hole_id)
    return owner


class ResultWithoutDispatchRule:
    """A result belongs to a sample that was sent to that batch."""

    defect_type = DefectType.RESULT_WITHOUT_DISPATCH
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per result whose ``(sample_id, batch_id)`` has no dispatch."""
        sent = {(d.sample_id, d.batch_id) for d in database.dispatches}
        owner = _hole_of(database)
        return [
            ValidationIssue(
                self.defect_type,
                self.severity,
                "result",
                owner.get(r.sample_id, ""),
                r.result_id,
                f"sample {r.sample_id} was never dispatched to batch {r.batch_id}",
            )
            for r in database.results
            if (r.sample_id, r.batch_id) not in sent
        ]


class DispatchWithoutSampleRule:
    """A dispatch names a sample interval of the database."""

    defect_type = DefectType.DISPATCH_WITHOUT_SAMPLE
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per dispatch whose sample id is not a sample."""
        known = {s.sample_id for s in database.samples}
        if not known:
            return []
        return [
            ValidationIssue(
                self.defect_type,
                self.severity,
                "dispatch",
                "",
                f"{d.sample_id}:{d.batch_id}",
                f"dispatch of {d.sample_id}, which is not a sample",
            )
            for d in database.dispatches
            if d.sample_id not in known
        ]


class ResultUnitMismatchRule:
    """An element is Cu in percent or Au in ppm; anything else is a unit or element error."""

    defect_type = DefectType.RESULT_UNIT_MISMATCH
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per result with an unknown element or a unit other than the convention."""
        owner = _hole_of(database)
        issues: list[ValidationIssue] = []
        for r in database.results:
            expected = ELEMENT_UNITS.get(r.element)
            if expected is None:
                message = f"unknown element {r.element!r}"
            elif r.unit != expected:
                message = f"{r.element} is reported in {r.unit}, the convention is {expected}"
            else:
                continue
            issues.append(
                ValidationIssue(
                    self.defect_type,
                    self.severity,
                    "result",
                    owner.get(r.sample_id, ""),
                    r.result_id,
                    message,
                )
            )
        return issues


class CheckWithoutOriginalRule:
    """A re-assay, umpire or duplicate result checks something: the original must exist."""

    defect_type = DefectType.CHECK_WITHOUT_ORIGINAL
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per non-original result of a sample and element with no original result."""
        original = {
            (r.sample_id, r.element)
            for r in database.results
            if r.result_type is ResultType.ORIGINAL
        }
        owner = _hole_of(database)
        return [
            ValidationIssue(
                self.defect_type,
                self.severity,
                "result",
                owner.get(r.sample_id, ""),
                r.result_id,
                f"{r.result_type.value} result of {r.sample_id} {r.element} has no original",
            )
            for r in database.results
            if r.result_type is not ResultType.ORIGINAL and (r.sample_id, r.element) not in original
        ]
