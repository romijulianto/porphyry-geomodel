"""Plain parameter objects of the use cases (the CLI maps its configuration onto them)."""

from dataclasses import dataclass, field

from porphyry_geomodel.domain.compositing import CompositingParams
from porphyry_geomodel.domain.grades import DetectionLimits
from porphyry_geomodel.domain.qaqc_actions import FailedBatchPolicy, QaqcLimits
from porphyry_geomodel.domain.umpire import UmpireLimits


@dataclass(frozen=True)
class QaqcThresholds:
    """QA/QC control limits."""

    warn_sd: float = 2.0
    fail_sd: float = 3.0
    blank_multiplier: float = 5.0
    duplicate_hard_max: float = 0.10  # fallback for a duplicate without a declared type
    duplicate_min_dl_multiplier: float = 10.0
    # HARD limits per duplicate type: field duplicates carry sampling error, pulp duplicates only
    # analytical error, so their limits are different (assumed values, see docs/methodology.md).
    field_hard_max: float = 0.20
    coarse_hard_max: float = 0.10
    pulp_hard_max: float = 0.05
    mislabel_sd: float = 3.0
    moving_window: int = 5
    adjacent_samples: int = 2
    failed_batch_policy: FailedBatchPolicy = FailedBatchPolicy.QUARANTINE
    detection_limits: DetectionLimits = field(default_factory=DetectionLimits)
    umpire: UmpireLimits = field(default_factory=UmpireLimits)

    def duplicate_limit(self, duplicate_type: str | None) -> float:
        """HARD limit of a duplicate type."""
        return {
            "field": self.field_hard_max,
            "coarse": self.coarse_hard_max,
            "pulp": self.pulp_hard_max,
        }.get(duplicate_type or "", self.duplicate_hard_max)

    def limits(self) -> QaqcLimits:
        """The CRM, blank and mislabel limits as the domain object."""
        return QaqcLimits(
            warn_sd=self.warn_sd,
            fail_sd=self.fail_sd,
            mislabel_sd=self.mislabel_sd,
            blank_multiplier=self.blank_multiplier,
            cu_dl=self.detection_limits.cu_pct,
            au_dl=self.detection_limits.au_ppm,
            adjacent_samples=self.adjacent_samples,
        )


@dataclass(frozen=True)
class CompositeSettings:
    """Compositing, BDL and capping parameters."""

    compositing: CompositingParams = field(default_factory=CompositingParams)
    detection_limits: DetectionLimits = field(default_factory=DetectionLimits)
    cap_cu_percentile: float = 99.5
    cap_au_percentile: float = 99.5
    cap_min_count: int = 30
