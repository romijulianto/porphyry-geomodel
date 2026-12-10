"""Collar, survey and referential rules."""

from collections.abc import Callable

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.curation import Terrain
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import Collar
from porphyry_geomodel.domain.validation import DefectType, Severity, ValidationIssue

# Mine-grid positions in, one boolean per position out: True where inside the permit.
Containment = Callable[[NDArray[np.float64], NDArray[np.float64]], NDArray[np.bool_]]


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
    """Collar elevation must agree with the DTM.

    The check is against the terrain surface, not against neighbouring collars: with hundreds of
    metres of relief the neighbours say nothing about a collar's own RL. Without a terrain model
    there is nothing to check against and the rule reports nothing.
    """

    defect_type = DefectType.COLLAR_ELEVATION_OUTLIER
    severity = Severity.WARNING

    def __init__(self, terrain: Terrain | None = None, threshold_m: float = 10.0) -> None:
        """Flag collars whose RL differs from the DTM level by more than ``threshold_m``."""
        self.terrain = terrain
        self.threshold_m = threshold_m

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per collar whose departure from the DTM exceeds the threshold."""
        if self.terrain is None:
            return []
        first: dict[str, Collar] = {}
        for c in database.collars:
            first.setdefault(c.hole_id, c)
        unique = list(first.values())
        if not unique:
            return []
        residuals = np.array([c.z for c in unique]) - np.asarray(
            self.terrain(np.array([c.x for c in unique]), np.array([c.y for c in unique])),
            dtype=float,
        )
        return [
            ValidationIssue(
                self.defect_type,
                self.severity,
                "collar",
                c.hole_id,
                c.hole_id,
                f"elevation {c.z:.1f} differs by {r:+.1f} m from the DTM",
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


class CollarOutsidePermitRule:
    """A collar must lie inside the permit boundary.

    ``permit`` answers, for mine-grid positions, whether they are inside the permit; the adapter
    that builds it owns the CRS chain. Without a permit there is nothing to check against.
    """

    defect_type = DefectType.COLLAR_OUTSIDE_PERMIT
    severity = Severity.WARNING

    def __init__(self, permit: Containment | None = None) -> None:
        """``permit`` is ``None`` when no boundary is known."""
        self.permit = permit

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per hole whose (first) collar record is outside the permit."""
        if self.permit is None:
            return []
        first: dict[str, Collar] = {}
        for c in database.collars:
            first.setdefault(c.hole_id, c)
        unique = list(first.values())
        if not unique:
            return []
        inside = np.asarray(
            self.permit(np.array([c.x for c in unique]), np.array([c.y for c in unique])),
            dtype=bool,
        )
        return [
            ValidationIssue(
                self.defect_type,
                self.severity,
                "collar",
                c.hole_id,
                c.hole_id,
                f"collar at ({c.x:.1f}, {c.y:.1f}) is outside the permit boundary",
            )
            for c, ok in zip(unique, inside, strict=True)
            if not ok
        ]
