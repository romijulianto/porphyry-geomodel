"""Assay value and identifier rules."""

from collections import Counter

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
