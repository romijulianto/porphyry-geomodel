"""Collar, survey and referential rules."""

import numpy as np

from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import Collar
from porphyry_geomodel.domain.geometry import plane_fit_residuals
from porphyry_geomodel.domain.validation import DefectType, Severity, ValidationIssue


class MissingSurveyRule:
    """Every collar needs at least one survey station to be desurveyed."""

    defect_type = DefectType.MISSING_SURVEY
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per hole without survey records."""
        surveyed = {s.hole_id for s in database.surveys}
        seen: set[str] = set()
        issues: list[ValidationIssue] = []
        for c in database.collars:
            if c.hole_id not in surveyed and c.hole_id not in seen:
                issues.append(
                    ValidationIssue(
                        self.defect_type,
                        self.severity,
                        "survey",
                        c.hole_id,
                        c.hole_id,
                        "no survey stations: the hole cannot be desurveyed",
                    )
                )
            seen.add(c.hole_id)
        return issues


class DuplicateCollarRule:
    """A hole id must appear once in the collar table."""

    defect_type = DefectType.DUPLICATE_COLLAR
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per extra collar record of a hole id."""
        seen: set[str] = set()
        issues: list[ValidationIssue] = []
        for c in database.collars:
            if c.hole_id in seen:
                issues.append(
                    ValidationIssue(
                        self.defect_type,
                        self.severity,
                        "collar",
                        c.hole_id,
                        c.hole_id,
                        "hole id appears more than once in the collar table",
                    )
                )
            seen.add(c.hole_id)
        return issues


class CollarElevationOutlierRule:
    """Collar elevation should follow the surrounding topography."""

    defect_type = DefectType.COLLAR_ELEVATION_OUTLIER
    severity = Severity.WARNING

    def __init__(self, threshold_m: float = 25.0, neighbours: int = 10) -> None:
        """Flag collars whose elevation differs from a robust local plane by ``threshold_m``."""
        self.threshold_m = threshold_m
        self.neighbours = neighbours

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per collar whose elevation residual exceeds the threshold."""
        first: dict[str, Collar] = {}
        for c in database.collars:
            first.setdefault(c.hole_id, c)
        unique = list(first.values())
        if len(unique) < 5:
            return []
        xy = np.array([[c.x, c.y] for c in unique])
        z = np.array([c.z for c in unique])
        residuals = plane_fit_residuals(xy, z, self.neighbours)
        return [
            ValidationIssue(
                self.defect_type,
                self.severity,
                "collar",
                c.hole_id,
                c.hole_id,
                f"elevation {c.z:.1f} differs by {r:+.1f} m from neighbouring collars",
            )
            for c, r in zip(unique, residuals, strict=True)
            if abs(r) > self.threshold_m
        ]


class OrphanRecordRule:
    """Child records must refer to an existing collar."""

    defect_type = DefectType.ORPHAN_RECORD
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per survey, assay or lithology record whose hole has no collar."""
        known = {c.hole_id for c in database.collars}
        issues: list[ValidationIssue] = []
        for table, records in (
            ("survey", database.surveys),
            ("assay", database.assays),
            ("lithology", database.lithologies),
        ):
            for r in records:
                if r.hole_id not in known:
                    issues.append(
                        ValidationIssue(
                            self.defect_type,
                            self.severity,
                            table,
                            r.hole_id,
                            r.hole_id,
                            "record refers to a hole without a collar",
                        )
                    )
        return issues
