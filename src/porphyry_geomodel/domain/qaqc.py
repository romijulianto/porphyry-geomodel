"""QA/QC statistics: CRM control limits, blank thresholds and duplicate precision."""

import math
from collections.abc import Sequence
from enum import StrEnum

import numpy as np


class QcStatus(StrEnum):
    """Outcome of a QC check against control limits."""

    OK = "ok"
    WARNING = "warning"
    FAILURE = "failure"
    CONSECUTIVE_WARNING = "consecutive_warning"
    MISLABEL = "mislabel"  # the result matches another CRM: a labelling error, not a lab failure


def z_score(measured: float, certified: float, sd: float) -> float:
    """Standardised deviation of a CRM result from its certified value."""
    return (measured - certified) / sd


def classify_z(z: float, warn_sd: float = 2.0, fail_sd: float = 3.0) -> QcStatus:
    """Single-result control limits: beyond 2 SD is a warning, beyond 3 SD a failure."""
    magnitude = abs(z)
    if magnitude > fail_sd:
        return QcStatus.FAILURE
    if magnitude > warn_sd:
        return QcStatus.WARNING
    return QcStatus.OK


def flag_series(
    z_scores: Sequence[float], warn_sd: float = 2.0, fail_sd: float = 3.0
) -> list[QcStatus]:
    """Classify a run-ordered series of z-scores of one CRM and element.

    Adds the consecutive-warning rule: two successive results beyond the warning limit on the
    same side of the certified value are a failure of the process (``CONSECUTIVE_WARNING``).
    """
    flags: list[QcStatus] = []
    for i, z in enumerate(z_scores):
        status = classify_z(z, warn_sd, fail_sd)
        if (
            status is QcStatus.WARNING
            and i > 0
            and abs(z_scores[i - 1]) > warn_sd
            and math.copysign(1.0, z_scores[i - 1]) == math.copysign(1.0, z)
        ):
            status = QcStatus.CONSECUTIVE_WARNING
        flags.append(status)
    return flags


def moving_average(values: Sequence[float], window: int) -> list[float]:
    """Trailing moving average (the first ``window - 1`` points average what is available)."""
    if window < 1:
        raise ValueError("window must be at least 1")
    out: list[float] = []
    for i in range(len(values)):
        chunk = values[max(0, i - window + 1) : i + 1]
        out.append(float(np.mean(chunk)))
    return out


def blank_threshold(detection_limit: float, multiplier: float = 5.0) -> float:
    """Blank action limit: ``multiplier`` times the detection limit."""
    return multiplier * detection_limit


def blank_exceeds(value: float, detection_limit: float, multiplier: float = 5.0) -> bool:
    """True when a blank result is above its action limit (contamination or carry-over)."""
    return value > blank_threshold(detection_limit, multiplier)


def relative_difference(a: float, b: float) -> float:
    """Absolute difference over the mean of the pair (0 when both are zero)."""
    mean = 0.5 * (a + b)
    return 0.0 if mean == 0.0 else abs(a - b) / mean


def hard(a: float, b: float) -> float:
    """Half absolute relative difference: ``|a - b| / (a + b)`` (half the relative difference)."""
    return 0.5 * relative_difference(a, b)


def hard_percentile(pairs: Sequence[tuple[float, float]], percentile: float = 90.0) -> float:
    """Percentile of HARD over duplicate pairs (``nan`` for no pairs); used for the HARD plot."""
    if not pairs:
        return float("nan")
    return float(np.percentile([hard(a, b) for a, b in pairs], percentile))
