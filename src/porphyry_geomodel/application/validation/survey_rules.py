"""Survey sanity rules: dogleg severity, azimuth jumps, dip envelope and stations below the hole."""

from collections import defaultdict
from itertools import pairwise

import numpy as np

from porphyry_geomodel.application.validation.thresholds import ValidationThresholds
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.desurvey import direction_vector
from porphyry_geomodel.domain.drillhole import Collar, SurveyStation
from porphyry_geomodel.domain.validation import DefectType, Severity, ValidationIssue

TOL = 1e-6


def _by_hole(database: DrillholeDatabase) -> dict[str, list[SurveyStation]]:
    grouped: dict[str, list[SurveyStation]] = defaultdict(list)
    for s in database.surveys:
        grouped[s.hole_id].append(s)
    return {h: sorted(v, key=lambda s: s.depth) for h, v in grouped.items()}


def _first_collars(database: DrillholeDatabase) -> dict[str, Collar]:
    first: dict[str, Collar] = {}
    for c in database.collars:
        first.setdefault(c.hole_id, c)
    return first


class DoglegSeverityRule:
    """Dogleg severity (degrees of bend per 30 m between consecutive stations) above a limit."""

    defect_type = DefectType.DOGLEG_SEVERITY
    severity = Severity.WARNING

    def __init__(self, thresholds: ValidationThresholds | None = None) -> None:
        """Use the limit of ``thresholds`` (the defaults when omitted)."""
        self.limit = (thresholds or ValidationThresholds()).dogleg_max_deg_per_30m

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per pair of consecutive stations that bends more than the limit."""
        issues: list[ValidationIssue] = []
        for hole_id, stations in _by_hole(database).items():
            for a, b in pairwise(stations):
                length = b.depth - a.depth
                if length <= TOL:
                    continue  # a repeated depth has no length to normalise by
                va = direction_vector(a.azimuth, a.dip)
                vb = direction_vector(b.azimuth, b.dip)
                angle = float(np.degrees(np.arccos(np.clip(float(np.dot(va, vb)), -1.0, 1.0))))
                severity = angle / length * 30.0
                if severity > self.limit:
                    issues.append(
                        ValidationIssue(
                            self.defect_type,
                            self.severity,
                            "survey",
                            hole_id,
                            f"{hole_id}@{b.depth:g}",
                            f"dogleg severity {severity:.1f} deg/30 m between {a.depth:g} m and "
                            f"{b.depth:g} m exceeds {self.limit:g}",
                        )
                    )
        return issues


class AzimuthJumpRule:
    """Azimuth that changes by more than a limit between stations (not tested near vertical)."""

    defect_type = DefectType.AZIMUTH_JUMP
    severity = Severity.WARNING

    def __init__(self, thresholds: ValidationThresholds | None = None) -> None:
        """Use the limits of ``thresholds`` (the defaults when omitted)."""
        t = thresholds or ValidationThresholds()
        self.limit = t.azimuth_jump_max_deg
        self.max_dip = t.azimuth_jump_max_dip_deg

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per pair of stations whose wrapped azimuth difference exceeds the limit."""
        issues: list[ValidationIssue] = []
        for hole_id, stations in _by_hole(database).items():
            for a, b in pairwise(stations):
                if abs(a.dip) >= self.max_dip or abs(b.dip) >= self.max_dip:
                    continue
                jump = abs((b.azimuth - a.azimuth + 180.0) % 360.0 - 180.0)
                if jump > self.limit:
                    issues.append(
                        ValidationIssue(
                            self.defect_type,
                            self.severity,
                            "survey",
                            hole_id,
                            f"{hole_id}@{b.depth:g}",
                            f"azimuth changes by {jump:.1f} deg between {a.depth:g} m and "
                            f"{b.depth:g} m (limit {self.limit:g})",
                        )
                    )
        return issues


class DipEnvelopeRule:
    """Measured dip outside the planned dip of the collar plus or minus an envelope."""

    defect_type = DefectType.DIP_OUTSIDE_ENVELOPE
    severity = Severity.WARNING

    def __init__(self, thresholds: ValidationThresholds | None = None) -> None:
        """Use the envelope of ``thresholds`` (the defaults when omitted)."""
        self.envelope = (thresholds or ValidationThresholds()).dip_envelope_deg

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per station whose dip leaves the envelope; holes without a plan are skipped."""
        collars = _first_collars(database)
        issues: list[ValidationIssue] = []
        for hole_id, stations in _by_hole(database).items():
            collar = collars.get(hole_id)
            if collar is None or collar.plan_dip is None:
                continue
            for s in stations:
                if abs(s.dip - collar.plan_dip) > self.envelope:
                    issues.append(
                        ValidationIssue(
                            self.defect_type,
                            self.severity,
                            "survey",
                            hole_id,
                            f"{hole_id}@{s.depth:g}",
                            f"dip {s.dip:g} differs from the planned {collar.plan_dip:g} by more "
                            f"than {self.envelope:g} deg",
                        )
                    )
        return issues


class SurveyBeyondDepthRule:
    """A survey station below the final depth of its hole."""

    defect_type = DefectType.SURVEY_BEYOND_DEPTH
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per station deeper than the collar's maximum depth."""
        collars = _first_collars(database)
        issues: list[ValidationIssue] = []
        for hole_id, stations in _by_hole(database).items():
            collar = collars.get(hole_id)
            if collar is None:
                continue  # reported by the orphan rule
            for s in stations:
                if s.depth > collar.max_depth + TOL:
                    issues.append(
                        ValidationIssue(
                            self.defect_type,
                            self.severity,
                            "survey",
                            hole_id,
                            f"{hole_id}@{s.depth:g}",
                            f"station at {s.depth:g} m is below the hole depth "
                            f"{collar.max_depth:g}",
                        )
                    )
        return issues
