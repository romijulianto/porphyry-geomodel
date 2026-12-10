"""Weighted univariate and bivariate statistics for exploratory data analysis."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


@dataclass(frozen=True)
class Summary:
    """Weighted summary of one variable."""

    n: int
    mean: float
    std: float
    cv: float
    minimum: float
    p10: float
    median: float
    p90: float
    maximum: float


def weighted_quantile(values: Array, weights: Array, q: float) -> float:
    """Weighted quantile (``q`` in 0..1) by linear interpolation of the cumulative weights."""
    order = np.argsort(values)
    v, w = values[order], weights[order]
    cum = (np.cumsum(w) - 0.5 * w) / w.sum()
    return float(np.interp(q, cum, v))


def summarise(values: Array, weights: Array | None = None) -> Summary:
    """Summary of the finite values, optionally declustered."""
    ok = ~np.isnan(values)
    v = values[ok]
    if v.size == 0:
        nan = float("nan")
        return Summary(0, nan, nan, nan, nan, nan, nan, nan, nan)
    w = np.ones(v.size) if weights is None else weights[ok]
    mean = float(np.average(v, weights=w))
    var = float(np.average((v - mean) ** 2, weights=w))
    std = var**0.5
    return Summary(
        n=int(v.size),
        mean=mean,
        std=std,
        cv=std / mean if mean > 0 else float("nan"),
        minimum=float(v.min()),
        p10=weighted_quantile(v, w, 0.10),
        median=weighted_quantile(v, w, 0.50),
        p90=weighted_quantile(v, w, 0.90),
        maximum=float(v.max()),
    )


def weighted_correlation(a: Array, b: Array, weights: Array | None = None) -> float:
    """Pearson correlation of two variables over the samples where both are finite."""
    ok = ~(np.isnan(a) | np.isnan(b))
    if ok.sum() < 3:
        return float("nan")
    w = np.ones(ok.sum()) if weights is None else weights[ok]
    x, y = a[ok], b[ok]
    mx, my = np.average(x, weights=w), np.average(y, weights=w)
    cov = np.average((x - mx) * (y - my), weights=w)
    sx = np.sqrt(np.average((x - mx) ** 2, weights=w))
    sy = np.sqrt(np.average((y - my) ** 2, weights=w))
    if sx == 0 or sy == 0:
        return float("nan")
    return float(cov / (sx * sy))
