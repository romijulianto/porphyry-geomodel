"""Assay value and identifier rules."""

from collections import Counter, defaultdict

import numpy as np

from porphyry_geomodel.application.validation.thresholds import ValidationThresholds
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import ValueFlag
from porphyry_geomodel.domain.validation import DefectType, Severity, ValidationIssue


class DuplicateSampleIdRule:
    """Sample ids must be unique across drill samples and QC inserts."""

    defect_type = DefectType.DUPLICATE_SAMPLE_ID
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per extra occurrence of a sample id."""
        ids = [a.sample_id for a in database.assays] + [q.sample_id for q in database.qc_samples]
        seen: Counter[str] = Counter()
        issues: list[ValidationIssue] = []
        owner = {a.sample_id: a.hole_id for a in database.assays}
        for sample_id in ids:
            seen[sample_id] += 1
            if seen[sample_id] > 1:
                issues.append(
                    ValidationIssue(
                        self.defect_type,
                        self.severity,
                        "assay",
                        owner.get(sample_id, ""),
                        sample_id,
                        "sample id is not unique",
                    )
                )
        return issues


class _FlaggedValueRule:
    flag: ValueFlag
    defect_type: DefectType
    severity: Severity
    message: str

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per assay cell carrying the flag (Cu and Au count separately)."""
        issues: list[ValidationIssue] = []
        for a in database.assays:
            for element, flag in (("cu_pct", a.cu_flag), ("au_ppm", a.au_flag)):
                if flag is self.flag:
                    issues.append(
                        ValidationIssue(
                            self.defect_type,
                            self.severity,
                            "assay",
                            a.hole_id,
                            a.sample_id,
                            f"{element}: {self.message}",
                        )
                    )
        return issues


class BelowDetectionStringRule(_FlaggedValueRule):
    """Values written as ``<DL`` strings must be converted under the BDL policy."""

    flag = ValueFlag.BELOW_DETECTION
    defect_type = DefectType.BDL_STRING
    severity = Severity.WARNING
    message = "below-detection string (use half the detection limit)"


class SentinelValueRule(_FlaggedValueRule):
    """Numeric sentinels such as -99 must never be treated as grades."""

    flag = ValueFlag.SENTINEL
    defect_type = DefectType.SENTINEL_VALUE
    severity = Severity.ERROR
    message = "sentinel value (-99) instead of a grade or a null"


class NegativeAssayValueRule:
    """A negative grade that is not a coded sentinel is an entry error.

    Sentinels (-99 and the like) are parsed into the ``SENTINEL`` flag and carry no value, so what
    reaches this rule as a negative number was never declared as "no result".
    """

    defect_type = DefectType.NEGATIVE_ASSAY_VALUE
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per assay cell with a negative value and an ``ok`` flag."""
        return [
            ValidationIssue(
                self.defect_type,
                self.severity,
                "assay",
                a.hole_id,
                a.sample_id,
                f"{element}: negative value {value:g} that is not a coded sentinel",
            )
            for a in database.assays
            for element, value, flag in (
                ("cu_pct", a.cu_pct, a.cu_flag),
                ("au_ppm", a.au_ppm, a.au_flag),
            )
            if flag is ValueFlag.OK and value is not None and value < 0.0
        ]


class AssayAboveBoundRule:
    """Cu or Au above a bound that the deposit type cannot reach (ppm or ppb read as % or g/t)."""

    defect_type = DefectType.ASSAY_ABOVE_BOUND
    severity = Severity.WARNING

    def __init__(self, thresholds: ValidationThresholds | None = None) -> None:
        """Use the bounds of ``thresholds`` (the defaults when omitted)."""
        t = thresholds or ValidationThresholds()
        self.cu_max, self.au_max = t.cu_pct_max, t.au_ppm_max

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per assay cell above its bound."""
        issues: list[ValidationIssue] = []
        for a in database.assays:
            for element, value, flag, bound in (
                ("cu_pct", a.cu_pct, a.cu_flag, self.cu_max),
                ("au_ppm", a.au_ppm, a.au_flag, self.au_max),
            ):
                if flag is ValueFlag.OK and value is not None and value > bound:
                    issues.append(
                        ValidationIssue(
                            self.defect_type,
                            self.severity,
                            "assay",
                            a.hole_id,
                            a.sample_id,
                            f"{element}: {value:g} is above the bound {bound:g} (unit error?)",
                        )
                    )
        return issues


class AssayUnitConfusionRule:
    """A batch whose median grade is orders of magnitude from the rest points at a unit change.

    Catches what stays under the absolute bounds, for example a g/t to ppb change of 100. A batch
    needs a minimum number of results to be judged.
    """

    defect_type = DefectType.ASSAY_UNIT_CONFUSION
    severity = Severity.WARNING

    def __init__(self, thresholds: ValidationThresholds | None = None) -> None:
        """Use the ratio and the batch size of ``thresholds`` (the defaults when omitted)."""
        t = thresholds or ValidationThresholds()
        self.ratio = t.batch_median_ratio_max
        self.min_samples = t.batch_min_samples

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per batch and element whose median is beyond the ratio of the global median."""
        issues: list[ValidationIssue] = []
        for element in ("cu_pct", "au_ppm"):
            by_batch: dict[str, list[float]] = defaultdict(list)
            for a in database.assays:
                value, flag = (
                    (a.cu_pct, a.cu_flag) if element == "cu_pct" else (a.au_ppm, a.au_flag)
                )
                if flag is ValueFlag.OK and value is not None and value > 0.0 and a.batch_id:
                    by_batch[a.batch_id].append(value)
            everything = [v for values in by_batch.values() for v in values]
            if not everything:
                continue
            overall = float(np.median(everything))
            for batch, values in sorted(by_batch.items()):
                if len(values) < self.min_samples:
                    continue
                median = float(np.median(values))
                factor = median / overall
                if factor > self.ratio or factor < 1.0 / self.ratio:
                    issues.append(
                        ValidationIssue(
                            self.defect_type,
                            self.severity,
                            "assay",
                            "",
                            batch,
                            f"{element}: batch median {median:g} is {factor:g} times the median of "
                            "all assays (unit change?)",
                        )
                    )
        return issues
