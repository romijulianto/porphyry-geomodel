"""Grade policies: detection limits, below-detection handling and capping."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.drillhole import ValueFlag


@dataclass(frozen=True)
class DetectionLimits:
    """Laboratory detection limits (spec 001 §5)."""

    cu_pct: float = 0.001
    au_ppm: float = 0.005


def effective_grade(value: float | None, flag: ValueFlag, detection_limit: float) -> float | None:
    """Return the grade used in estimation, applying the BDL policy.

    Policy: a value reported below detection, or at or below the detection limit, is replaced by
    half the detection limit. Sentinels, missing values and negative numbers (such as -99)
    carry no grade and return ``None``.
    """
    if flag in (ValueFlag.SENTINEL, ValueFlag.MISSING, ValueFlag.QUARANTINED):
        return None
    if flag is ValueFlag.BELOW_DETECTION:
        return detection_limit / 2.0
    if value is None or value < 0.0:
        return None
    if value <= detection_limit:
        return detection_limit / 2.0
    return value


def cap_threshold(values: NDArray[np.float64], percentile: float) -> float:
    """Capping threshold: the given percentile of the non-missing values (``nan`` if none)."""
    if not 0.0 <= percentile <= 100.0:
        raise ValueError(f"percentile must be within [0, 100], got {percentile}")
    finite = values[~np.isnan(values)]
    if finite.size == 0:
        return float("nan")
    return float(np.percentile(finite, percentile))


def apply_cap(
    values: NDArray[np.float64], threshold: float | NDArray[np.float64]
) -> NDArray[np.float64]:
    """Limit values to the threshold (scalar or one per value); missing values stay missing."""
    return np.where(np.isnan(values), values, np.minimum(values, threshold))
