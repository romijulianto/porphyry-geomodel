"""Top-cut (capping) selection from the data, per domain and variable, instead of a percentile.

Three standard tools decide whether a domain needs a cap and where:

- **Log-probability plot.** Grades are sorted and plotted on a log scale against the normal
  score of their length-weighted cumulative probability. A lognormal population plots as a
  line. A line is fitted to the main population (by default the 50th to 95th percentiles); an
  upper tail that rises above that line by more than ``departure_log`` (natural log units) from
  some grade upwards is an outlier population. The cap is the last grade on the line.
- **Decile analysis** (Parrish 1997). The share of the metal (grade x length) held by the top
  decile and by each percentile inside it. A cap is warranted when the top percentile holds more
  than ``percentile_top`` of the metal, or when the top decile holds more than ``decile_top`` and
  the top percentile holds more than ``percentile_ratio`` times the metal of the 98-99th. The cap
  is then the highest grade that brings the top-percentile share down to ``percentile_top``.
- **Cutting curve.** Metal removed and the coefficient of variation for a range of candidate
  caps; it is reported for every domain so the choice can be checked.

Without an outlier population and without a metal concentration in the top percentile, no cap is
applied: a cap is a correction for a second population or a few extreme values, not a routine.
"""

from dataclasses import dataclass
from statistics import NormalDist

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]
_NORMAL = NormalDist()


@dataclass(frozen=True)
class TopCutRules:
    """Thresholds of the top-cut selection (see the module docstring)."""

    main_lower: float = 0.50
    main_upper: float = 0.95
    departure_log: float = 0.50
    decile_top: float = 0.40
    percentile_top: float = 0.10
    percentile_ratio: float = 2.0
    min_n: int = 30


@dataclass(frozen=True)
class DecileAnalysis:
    """Metal shares (0-1) of the top decile and of each percentile inside it (90-91 .. 99-100)."""

    top_decile_share: float
    percentile_shares: tuple[float, ...]

    @property
    def top_percentile_share(self) -> float:
        """Share of the metal held by the top percentile."""
        return self.percentile_shares[-1]


@dataclass(frozen=True)
class LogProbability:
    """Sorted grades with the normal score of their length-weighted cumulative probability."""

    values: Array
    probabilities: Array
    normal_scores: Array


@dataclass(frozen=True)
class CuttingCurve:
    """Metal removed (fraction), samples cut and capped CV for each candidate cap."""

    caps: Array
    metal_removed: Array
    samples_cut: NDArray[np.int64]
    cv: Array


@dataclass(frozen=True)
class TopCutChoice:
    """The chosen top-cut (``cap`` is ``None`` when no cap is needed) and its evidence."""

    n: int
    cap: float | None
    samples_cut: int
    metal_removed: float
    cv_raw: float
    cv_capped: float
    departure: bool
    departure_value: float | None
    deciles: DecileAnalysis
    line: tuple[float, float]  # slope and intercept of log(grade) against the normal score
    curve: CuttingCurve
    reason: str


def _clean(values: Array, lengths: Array) -> tuple[Array, Array]:
    if values.shape != lengths.shape:
        raise ValueError("values and lengths must have the same shape")
    ok = np.isfinite(values) & np.isfinite(lengths) & (lengths > 0)
    order = np.argsort(values[ok], kind="stable")
    return values[ok][order], lengths[ok][order]


def _cv(values: Array, lengths: Array) -> float:
    mean = float(np.average(values, weights=lengths))
    if mean <= 0:
        return float("nan")
    return float(np.sqrt(np.average((values - mean) ** 2, weights=lengths)) / mean)


def decile_analysis(values: Array, lengths: Array) -> DecileAnalysis:
    """Metal shares of the top decile and of its ten percentiles, by sample length."""
    v, w = _clean(values, lengths)
    cum_len = np.concatenate([[0.0], np.cumsum(w)])
    cum_metal = np.concatenate([[0.0], np.cumsum(v * w)])
    total_len, total_metal = cum_len[-1], cum_metal[-1]

    def metal_to(q: float) -> float:
        return float(np.interp(q * total_len, cum_len, cum_metal))

    shares = tuple(
        (metal_to(0.90 + 0.01 * (k + 1)) - metal_to(0.90 + 0.01 * k)) / total_metal
        for k in range(10)
    )
    return DecileAnalysis((total_metal - metal_to(0.90)) / total_metal, shares)


def log_probability(values: Array, lengths: Array) -> LogProbability:
    """Points of the log-probability plot (plotting position at the middle of each sample)."""
    v, w = _clean(values, lengths)
    p = (np.cumsum(w) - 0.5 * w) / w.sum()
    z = np.array([_NORMAL.inv_cdf(float(q)) for q in p])
    return LogProbability(v, p, z)


def cutting_curve(values: Array, lengths: Array, caps: Array) -> CuttingCurve:
    """Metal removed, number of samples cut and capped CV for each candidate cap."""
    v, w = _clean(values, lengths)
    metal = float((v * w).sum())
    removed, cut, cvs = [], [], []
    for c in caps:
        capped = np.minimum(v, c)
        removed.append(float(((v - capped) * w).sum()) / metal)
        cut.append(int((v > c).sum()))
        cvs.append(_cv(capped, w))
    return CuttingCurve(
        np.asarray(caps, dtype=float), np.array(removed), np.array(cut, dtype=np.int64),
        np.array(cvs),
    )  # fmt: skip


def _departure(lp: LogProbability, rules: TopCutRules) -> tuple[int | None, tuple[float, float]]:
    """Index of the first grade of a contiguous upper run above the main-population line."""
    positive = lp.values > 0
    main = (
        positive & (lp.probabilities >= rules.main_lower) & (lp.probabilities <= rules.main_upper)
    )
    if main.sum() < 3:
        return None, (float("nan"), float("nan"))
    slope, intercept = np.polyfit(lp.normal_scores[main], np.log(lp.values[main]), 1)
    with np.errstate(divide="ignore"):
        residual = np.log(np.where(positive, lp.values, np.nan)) - (
            slope * lp.normal_scores + intercept
        )
    above = (lp.probabilities > rules.main_upper) & (residual > rules.departure_log)
    if not above[-1]:
        return None, (float(slope), float(intercept))
    start = len(above) - 1
    while start > 0 and above[start - 1]:
        start -= 1
    return start, (float(slope), float(intercept))


def _parrish_triggered(d: DecileAnalysis, rules: TopCutRules) -> bool:
    shares = d.percentile_shares
    concentrated = d.top_decile_share > rules.decile_top and (
        shares[-1] > rules.percentile_ratio * shares[-2]
    )
    return d.top_percentile_share > rules.percentile_top or concentrated


def _parrish_cap(v: Array, w: Array, rules: TopCutRules) -> float:
    """Highest observed grade that brings the top-percentile share to the threshold."""
    candidates = np.unique(v[v >= np.quantile(v, 0.90)])[::-1]
    for c in candidates:
        d = decile_analysis(np.minimum(v, c), w)
        if d.top_percentile_share <= rules.percentile_top:
            return float(c)
    return float(candidates[-1])


def select_top_cut(values: Array, lengths: Array, rules: TopCutRules) -> TopCutChoice:
    """Decide whether the grades need a cap and where (see the module docstring)."""
    v, w = _clean(values, lengths)
    n = int(v.size)
    grid = np.unique(np.quantile(v, np.linspace(0.90, 1.0, 21))) if n else np.zeros(0)
    if n < rules.min_n:
        empty = DecileAnalysis(float("nan"), (float("nan"),) * 10)
        cv = _cv(v, w) if n else float("nan")
        curve = (
            cutting_curve(v, w, grid)
            if n
            else CuttingCurve(grid, grid, np.zeros(0, np.int64), grid)
        )
        return TopCutChoice(
            n, None, 0, 0.0, cv, cv, False, None, empty, (float("nan"), float("nan")), curve,
            f"not capped: {n} values are too few for a top-cut analysis",
        )  # fmt: skip
    deciles = decile_analysis(v, w)
    lp = log_probability(v, w)
    start, line = _departure(lp, rules)
    cv_raw = _cv(v, w)
    cap: float | None = None
    departure_value: float | None = None
    if start is not None and start > 0:
        departure_value = float(lp.values[start])
        cap = float(lp.values[start - 1])
        reason = (
            f"log-probability departure: the tail leaves the main-population line above "
            f"{departure_value:.4g}; capped at the last grade on the line"
        )
    elif _parrish_triggered(deciles, rules):
        cap = _parrish_cap(v, w, rules)
        reason = (
            f"decile analysis: the top percentile holds {100 * deciles.top_percentile_share:.1f} % "
            f"of the metal; capped where it falls to {100 * rules.percentile_top:.0f} %"
        )
    else:
        reason = (
            f"not capped: no outlier population on the log-probability plot, top percentile "
            f"{100 * deciles.top_percentile_share:.1f} % and top decile "
            f"{100 * deciles.top_decile_share:.1f} % of the metal, CV {cv_raw:.2f}"
        )
    curve = cutting_curve(v, w, np.unique(np.concatenate([grid, [cap] if cap else []])))
    if cap is None:
        return TopCutChoice(
            n, None, 0, 0.0, cv_raw, cv_raw, False, None, deciles, line, curve, reason
        )
    capped = np.minimum(v, cap)
    removed = float(((v - capped) * w).sum() / (v * w).sum())
    return TopCutChoice(
        n, cap, int((v > cap).sum()), removed, cv_raw, _cv(capped, w),
        departure_value is not None, departure_value, deciles, line, curve, reason,
    )  # fmt: skip
