"""Plain parameter objects of the use cases (the CLI maps its configuration onto them)."""

from dataclasses import dataclass, field

from porphyry_geomodel.domain.compositing import CompositingParams
from porphyry_geomodel.domain.grades import DetectionLimits


@dataclass(frozen=True)
class QaqcThresholds:
    """QA/QC control limits."""

    warn_sd: float = 2.0
    fail_sd: float = 3.0
    blank_multiplier: float = 5.0
    duplicate_hard_max: float = 0.10
    duplicate_min_dl_multiplier: float = 10.0
    detection_limits: DetectionLimits = field(default_factory=DetectionLimits)


@dataclass(frozen=True)
class CompositeSettings:
    """Compositing, BDL and capping parameters."""

    compositing: CompositingParams = field(default_factory=CompositingParams)
    detection_limits: DetectionLimits = field(default_factory=DetectionLimits)
    cap_cu_percentile: float = 99.5
    cap_au_percentile: float = 99.5
    cap_min_count: int = 30
