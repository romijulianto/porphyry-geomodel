"""Interval integrity rules for assay and lithology tables."""

from collections.abc import Iterable
from itertools import groupby
from statistics import median

from porphyry_geomodel.application.validation.thresholds import ValidationThresholds
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import Interval
from porphyry_geomodel.domain.validation import DefectType, Severity, ValidationIssue

TOL = 1e-6


def _tables(database: DrillholeDatabase) -> Iterable[tuple[str, tuple[Interval, ...]]]:
    yield "assay", database.assays
    yield "lithology", database.lithologies


def _key(table: str, iv: Interval) -> str:
    sample = getattr(iv, "sample_id", None)
    return str(sample) if sample else f"{table}:{iv.from_m}-{iv.to_m}"


def _sorted_by_hole(intervals: tuple[Interval, ...]) -> Iterable[tuple[str, list[Interval]]]:
    ordered = sorted(
        intervals, key=lambda i: (i.hole_id, min(i.from_m, i.to_m), max(i.from_m, i.to_m))
    )
    for hole_id, group in groupby(ordered, key=lambda i: i.hole_id):
        yield hole_id, list(group)


class FromNotBelowToRule:
    """``from_m`` must be smaller than ``to_m``."""

    defect_type = DefectType.FROM_GE_TO
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per interval with ``from_m >= to_m``."""
        return [
            ValidationIssue(
                self.defect_type,
                self.severity,
                table,
                iv.hole_id,
                _key(table, iv),
                f"from_m {iv.from_m} is not below to_m {iv.to_m}",
            )
            for table, intervals in _tables(database)
            for iv in intervals
            if not iv.is_valid
        ]


class OverlappingIntervalsRule:
    """Intervals of one hole must not overlap (reversed intervals are normalised first)."""

    defect_type = DefectType.OVERLAPPING_INTERVAL
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per interval that starts before the running end of the previous ones."""
        issues: list[ValidationIssue] = []
        for table, intervals in _tables(database):
            for hole_id, group in _sorted_by_hole(intervals):
                running_end = float("-inf")
                for iv in group:
                    lo, hi = min(iv.from_m, iv.to_m), max(iv.from_m, iv.to_m)
                    if lo < running_end - TOL:
                        issues.append(
                            ValidationIssue(
                                self.defect_type,
                                self.severity,
                                table,
                                hole_id,
                                _key(table, iv),
                                f"interval {lo}-{hi} overlaps the previous one",
                            )
                        )
                    running_end = max(running_end, hi)
        return issues


class IntervalGapRule:
    """Consecutive intervals of one hole should be contiguous."""

    defect_type = DefectType.INTERVAL_GAP
    severity = Severity.WARNING

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per gap between consecutive intervals (the start of the hole is not a gap)."""
        issues: list[ValidationIssue] = []
        for table, intervals in _tables(database):
            for hole_id, group in _sorted_by_hole(intervals):
                running_end: float | None = None
                for iv in group:
                    lo, hi = min(iv.from_m, iv.to_m), max(iv.from_m, iv.to_m)
                    if running_end is not None and lo > running_end + TOL:
                        issues.append(
                            ValidationIssue(
                                self.defect_type,
                                self.severity,
                                table,
                                hole_id,
                                _key(table, iv),
                                f"gap of {lo - running_end:.2f} m before interval {lo}-{hi}",
                            )
                        )
                    running_end = hi if running_end is None else max(running_end, hi)
        return issues


class IntervalBeyondDepthRule:
    """Intervals must lie within the hole (0 to the collar's maximum depth)."""

    defect_type = DefectType.INTERVAL_BEYOND_DEPTH
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per interval outside ``[0, max_depth]``."""
        depth: dict[str, float] = {}
        for c in database.collars:
            depth.setdefault(c.hole_id, c.max_depth)
        issues: list[ValidationIssue] = []
        for table, intervals in _tables(database):
            for iv in intervals:
                limit = depth.get(iv.hole_id)
                if limit is None:
                    continue  # reported by the orphan rule
                if max(iv.from_m, iv.to_m) > limit + TOL or min(iv.from_m, iv.to_m) < -TOL:
                    issues.append(
                        ValidationIssue(
                            self.defect_type,
                            self.severity,
                            table,
                            iv.hole_id,
                            _key(table, iv),
                            f"interval {iv.from_m}-{iv.to_m} is beyond hole depth {limit}",
                        )
                    )
        return issues


class SampleLengthOutlierRule:
    """A sample much longer or shorter than the usual sample of its hole."""

    defect_type = DefectType.SAMPLE_LENGTH_OUTLIER
    severity = Severity.WARNING

    def __init__(self, thresholds: ValidationThresholds | None = None) -> None:
        """Use the factors of ``thresholds`` (the defaults when omitted)."""
        t = thresholds or ValidationThresholds()
        self.max_factor = t.sample_length_max_factor
        self.min_factor = t.sample_length_min_factor

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per assay length outside the factors of the hole's median length."""
        issues: list[ValidationIssue] = []
        for hole_id, group in _sorted_by_hole(database.assays):
            lengths = [iv.length for iv in group if iv.is_valid]  # reversed ones: another rule
            if len(lengths) < 3:
                continue
            usual = median(lengths)
            for iv in group:
                if not iv.is_valid:
                    continue
                ratio = iv.length / usual
                if ratio > self.max_factor or ratio < self.min_factor:
                    issues.append(
                        ValidationIssue(
                            self.defect_type,
                            self.severity,
                            "assay",
                            hole_id,
                            _key("assay", iv),
                            f"sample length {iv.length:.2f} m against a usual {usual:.2f} m",
                        )
                    )
        return issues
