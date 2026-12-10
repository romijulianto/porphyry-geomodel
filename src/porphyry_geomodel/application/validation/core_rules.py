"""Recovery, RQD and density bounds."""

from porphyry_geomodel.application.validation.thresholds import ValidationThresholds
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.validation import DefectType, Severity, ValidationIssue

TOL = 1e-6


class RecoveryBoundsRule:
    """Recovery and RQD are percentages of the run, and RQD cannot exceed recovery."""

    defect_type = DefectType.RECOVERY_OUT_OF_BOUNDS
    severity = Severity.ERROR

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per core run outside 0 to 100 % or with RQD above recovery."""
        issues: list[ValidationIssue] = []
        for r in database.core_runs:
            problems = []
            if not -TOL <= r.recovery_pct <= 100.0 + TOL:
                problems.append(f"recovery {r.recovery_pct:g} % is outside 0 to 100")
            if not -TOL <= r.rqd_pct <= 100.0 + TOL:
                problems.append(f"RQD {r.rqd_pct:g} % is outside 0 to 100")
            elif r.rqd_pct > r.recovery_pct + TOL:
                problems.append(f"RQD {r.rqd_pct:g} % exceeds recovery {r.recovery_pct:g} %")
            if problems:
                issues.append(
                    ValidationIssue(
                        self.defect_type,
                        self.severity,
                        "recovery",
                        r.hole_id,
                        f"{r.hole_id}:{r.from_m:g}-{r.to_m:g}",
                        "; ".join(problems),
                    )
                )
        return issues


class DensityBoundsRule:
    """Bulk density of rock core within a physical range."""

    defect_type = DefectType.DENSITY_OUT_OF_BOUNDS
    severity = Severity.WARNING

    def __init__(self, thresholds: ValidationThresholds | None = None) -> None:
        """Use the range of ``thresholds`` (the defaults when omitted)."""
        t = thresholds or ValidationThresholds()
        self.low, self.high = t.density_min_t_m3, t.density_max_t_m3

    def check(self, database: DrillholeDatabase) -> list[ValidationIssue]:
        """One issue per measurement outside the range."""
        return [
            ValidationIssue(
                self.defect_type,
                self.severity,
                "density",
                d.hole_id,
                f"{d.hole_id}:{d.from_m:g}-{d.to_m:g}",
                f"density {d.density_t_m3:g} t/m3 is outside {self.low:g} to {self.high:g}",
            )
            for d in database.densities
            if not self.low <= d.density_t_m3 <= self.high
        ]
