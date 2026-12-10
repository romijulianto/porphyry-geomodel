"""Validation maths of an estimate: global mean check, swath profiles, error against the truth."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


@dataclass(frozen=True)
class ErrorMetrics:
    """Error of an estimate against a reference (estimate minus truth)."""

    n: int
    rmse: float
    bias: float
    mae: float
    correlation: float


def error_metrics(estimate: Array, truth: Array) -> ErrorMetrics:
    """RMSE, bias (mean error), MAE and correlation over the points where both are finite."""
    ok = ~(np.isnan(estimate) | np.isnan(truth))
    if not ok.any():
        nan = float("nan")
        return ErrorMetrics(0, nan, nan, nan, nan)
    e, t = estimate[ok], truth[ok]
    err = e - t
    corr = (
        float(np.corrcoef(e, t)[0, 1])
        if ok.sum() > 2 and e.std() > 0 and t.std() > 0
        else float("nan")
    )
    return ErrorMetrics(
        int(ok.sum()),
        float(np.sqrt(np.mean(err**2))),
        float(err.mean()),
        float(np.abs(err).mean()),
        corr,
    )


def relative_difference(estimate_mean: float, reference_mean: float) -> float:
    """``(estimate - reference) / reference``; ``nan`` when the reference is not positive."""
    if not reference_mean > 0:
        return float("nan")
    return (estimate_mean - reference_mean) / reference_mean


@dataclass(frozen=True)
class SwathProfile:
    """Mean of several named series in slices along one axis (``nan`` where a slice is empty)."""

    centres: Array
    counts: dict[str, NDArray[np.int64]]
    means: dict[str, Array]


def swath_profile(series: dict[str, tuple[Array, Array]], edges: Array) -> SwathProfile:
    """Mean per slice for each series given as ``(position along the axis, values)``."""
    centres = 0.5 * (edges[:-1] + edges[1:])
    counts: dict[str, NDArray[np.int64]] = {}
    means: dict[str, Array] = {}
    for name, (pos, val) in series.items():
        ok = ~np.isnan(val)
        idx = np.digitize(pos[ok], edges) - 1
        inside = (idx >= 0) & (idx < len(centres))
        n = np.bincount(idx[inside], minlength=len(centres)).astype(np.int64)
        s = np.bincount(idx[inside], weights=val[ok][inside], minlength=len(centres))
        counts[name] = n
        means[name] = np.where(n > 0, s / np.maximum(n, 1), np.nan)
    return SwathProfile(centres, counts, means)
