"""Umpire check statistics: pairs of an original result and the result of a second laboratory.

An umpire check asks whether the routine laboratory and a second one agree on the same pulps. Per
element the analysis reports:

* the **mean relative difference** (``bias_pct``): the mean over the pairs of
  ``(umpire - original) / mean of the pair``, in percent, with its 95 % Student-t interval. A
  positive value means the umpire reads higher. The pair mean is the denominator so that neither
  laboratory is taken as the truth;
* a **reduced major axis** (RMA, also called standardised major axis) regression of umpire on
  original: the slope is ``sign(r) * sd(umpire) / sd(original)``. Unlike least squares it treats
  both laboratories as measured with error, and ``rma(x, y).slope * rma(y, x).slope == 1``;
* the **HARD** (half absolute relative difference) at the 50th, 90th and 95th percentile
  (``domain.qaqc.hard``);
* a pass or fail against ``UmpireLimits``.

The limits are assumed alert levels, not regulatory ones: a project with real data replaces them.
Pairs whose mean is below ``min_dl_multiplier`` times the detection limit are left out because the
relative difference of two values near the limit measures the limit, not the laboratories.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from porphyry_geomodel.domain.qaqc import hard

MIN_PAIRS_FOR_REGRESSION = 3


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction of the incomplete beta function (modified Lentz)."""
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-14:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    """Regularised incomplete beta function ``I_x(a, b)``."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    front = math.exp(
        math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def _t_cdf(t: float, df: float) -> float:
    tail = 0.5 * _betainc(df / 2.0, 0.5, df / (df + t * t))
    return 1.0 - tail if t > 0 else tail


def t_quantile(p: float, df: float) -> float:
    """Quantile of Student's t distribution (bisection on the exact distribution function)."""
    if not 0.0 < p < 1.0:
        raise ValueError("p must lie strictly between 0 and 1")
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -t_quantile(1.0 - p, df)
    low, high = 0.0, 1.0
    while _t_cdf(high, df) < p:
        high *= 2.0
        if high > 1e12:
            break
    for _ in range(200):
        mid = 0.5 * (low + high)
        if _t_cdf(mid, df) < p:
            low = mid
        else:
            high = mid
        if high - low < 1e-12 * max(1.0, high):
            break
    return 0.5 * (low + high)


@dataclass(frozen=True)
class RmaFit:
    """Reduced major axis fit of ``y`` on ``x`` with 95 % intervals (approximate, large sample)."""

    slope: float
    intercept: float
    slope_ci: tuple[float, float]
    intercept_ci: tuple[float, float]
    r: float


def rma_regression(x: Sequence[float], y: Sequence[float]) -> RmaFit:
    """Fit ``y = a + b x`` by reduced major axis.

    ``SE(b) = |b| sqrt((1 - r^2) / n)`` and ``SE(a)^2 = sd_y^2 (1 - r^2) / n + mean(x)^2 SE(b)^2``
    (Ricker 1973 for the slope; the intercept term is the usual first-order propagation).
    """
    xs, ys = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    n = len(xs)
    if n < MIN_PAIRS_FOR_REGRESSION:
        raise ValueError("a regression needs at least 3 pairs")
    sx, sy = float(xs.std(ddof=1)), float(ys.std(ddof=1))
    r = float(np.corrcoef(xs, ys)[0, 1])
    slope = math.copysign(sy / sx, r)
    intercept = float(ys.mean()) - slope * float(xs.mean())
    se_b = abs(slope) * math.sqrt(max(1.0 - r * r, 0.0) / n)
    se_a = math.sqrt(sy * sy * max(1.0 - r * r, 0.0) / n + float(xs.mean()) ** 2 * se_b**2)
    t = t_quantile(0.975, n - 2)
    return RmaFit(
        slope,
        intercept,
        (slope - t * se_b, slope + t * se_b),
        (intercept - t * se_a, intercept + t * se_a),
        r,
    )


@dataclass(frozen=True)
class UmpireLimits:
    """Alert levels of the umpire check (assumed; not a regulatory or published standard)."""

    bias_pct_max: float = 5.0  # |mean relative difference|, percent
    hard_p90_max: float = 0.10  # HARD at the 90th percentile (a ratio, 0.10 = 10 %)
    slope_tolerance: float = 0.05  # |RMA slope - 1|
    min_pairs: int = 20  # fewer pairs give no verdict
    min_dl_multiplier: float = 5.0  # pairs whose mean is below this many detection limits are out


@dataclass(frozen=True)
class UmpireStatistics:
    """Paired statistics and verdict of one element."""

    element: str
    n_pairs: int
    n_excluded: int
    mean_original: float
    mean_umpire: float
    mean_difference: float  # umpire - original, in the unit of the element
    bias_pct: float
    bias_ci_pct: tuple[float, float]
    bias_significant: bool  # the 95 % interval excludes zero
    weighted_bias_pct: float  # sum(umpire - original) / sum(original): metal-weighted
    rma: RmaFit
    hard_p50: float
    hard_p90: float
    hard_p95: float
    limits: UmpireLimits
    failures: tuple[str, ...]  # subset of ``bias``, ``hard``, ``slope``, or ``pairs``

    @property
    def passed(self) -> bool:
        """True when no limit is exceeded and there are enough pairs."""
        return not self.failures


def umpire_statistics(
    pairs: Sequence[tuple[float, float]],
    element: str,
    limits: UmpireLimits,
    detection_limit: float,
) -> UmpireStatistics:
    """Statistics of ``(original, umpire)`` pairs and the verdict against ``limits``."""
    floor = limits.min_dl_multiplier * detection_limit
    kept = [(o, u) for o, u in pairs if o >= 0 and u >= 0 and 0.5 * (o + u) >= floor]
    n_excluded = len(pairs) - len(kept)
    nan = float("nan")
    if len(kept) < max(limits.min_pairs, MIN_PAIRS_FOR_REGRESSION):
        empty = RmaFit(nan, nan, (nan, nan), (nan, nan), nan)
        return UmpireStatistics(
            element=element,
            n_pairs=len(kept),
            n_excluded=n_excluded,
            mean_original=nan,
            mean_umpire=nan,
            mean_difference=nan,
            bias_pct=nan,
            bias_ci_pct=(nan, nan),
            bias_significant=False,
            weighted_bias_pct=nan,
            rma=empty,
            hard_p50=nan,
            hard_p90=nan,
            hard_p95=nan,
            limits=limits,
            failures=("pairs",),
        )
    o = np.array([p[0] for p in kept])
    u = np.array([p[1] for p in kept])
    n = len(kept)
    rel = 100.0 * (u - o) / (0.5 * (u + o))
    mean_rel = float(rel.mean())
    half = t_quantile(0.975, n - 1) * float(rel.std(ddof=1)) / math.sqrt(n)
    ci = (mean_rel - half, mean_rel + half)
    fit = rma_regression(o.tolist(), u.tolist())
    h = np.array([hard(float(a), float(b)) for a, b in kept])
    p50, p90, p95 = (float(np.percentile(h, q)) for q in (50, 90, 95))
    failures = tuple(
        name
        for name, bad in (
            ("bias", abs(mean_rel) > limits.bias_pct_max),
            ("hard", p90 > limits.hard_p90_max),
            ("slope", abs(fit.slope - 1.0) > limits.slope_tolerance),
        )
        if bad
    )
    return UmpireStatistics(
        element=element,
        n_pairs=n,
        n_excluded=n_excluded,
        mean_original=float(o.mean()),
        mean_umpire=float(u.mean()),
        mean_difference=float((u - o).mean()),
        bias_pct=mean_rel,
        bias_ci_pct=ci,
        bias_significant=ci[0] > 0.0 or ci[1] < 0.0,
        weighted_bias_pct=100.0 * float((u - o).sum() / o.sum()),
        rma=fit,
        hard_p50=p50,
        hard_p90=p90,
        hard_p95=p95,
        limits=limits,
        failures=failures,
    )
