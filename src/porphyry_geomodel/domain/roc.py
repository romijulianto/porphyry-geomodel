"""ROC analysis without scikit-learn: the AUC and its seeded bootstrap interval."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray


def _average_ranks(s: NDArray[np.float64]) -> NDArray[np.float64]:
    """1-based ranks of ``s`` with ties given their average rank (vectorised)."""
    order = np.argsort(s, kind="mergesort")
    sorted_s = s[order]
    starts = np.r_[True, sorted_s[1:] != sorted_s[:-1]]
    group = np.cumsum(starts) - 1
    first = np.nonzero(starts)[0]
    last = np.r_[first[1:] - 1, len(s) - 1]
    ranks = np.empty(len(s), dtype=float)
    ranks[order] = (0.5 * (first + last) + 1.0)[group]
    return ranks


def _auc(s: NDArray[np.float64], y: NDArray[np.bool_]) -> float:
    n_pos = int(y.sum())
    n_neg = len(y) - n_pos
    rank_sum_pos = float(_average_ranks(s)[y].sum())
    return (rank_sum_pos - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def roc_auc(scores: ArrayLike, labels: ArrayLike) -> float:
    """Area under the ROC curve = P(score of a positive > score of a negative), ties count 1/2.

    Computed from average ranks (Mann-Whitney U), O(n log n).
    """
    s = np.asarray(scores, dtype=float)
    y = np.asarray(labels, dtype=bool)
    n_pos, n_neg = int(y.sum()), int((~y).sum())
    if n_pos == 0 or n_neg == 0:
        raise ValueError("AUC needs at least one positive and one negative")
    return _auc(s, y)


@dataclass(frozen=True)
class AucInterval:
    """An AUC with a percentile bootstrap interval and what it rests on."""

    auc: float
    lower: float
    upper: float
    level: float
    n_boot: int
    n_valid: int  # resamples holding both classes; the others cannot be scored
    n_positive: int
    n_negative: int
    method: str  # "cell" (cells resampled one by one) or "block" (whole spatial blocks)


def bootstrap_auc(
    scores: ArrayLike,
    labels: ArrayLike,
    *,
    n_boot: int = 2000,
    seed: int,
    level: float = 0.95,
    groups: ArrayLike | None = None,
) -> AucInterval:
    """Percentile bootstrap interval of the AUC with a seeded generator.

    Without ``groups`` the cells are resampled one by one, which treats them as independent. On a
    map neighbouring cells are strongly correlated, so that interval is optimistic; passing a
    block id per cell resamples whole blocks instead. A resample that lacks positives or
    negatives has no AUC and is skipped (``n_valid`` counts the scored ones).
    """
    s = np.asarray(scores, dtype=float)
    y = np.asarray(labels, dtype=bool)
    n_pos = int(y.sum())
    if n_pos == 0 or n_pos == len(y):
        raise ValueError("AUC needs at least one positive and one negative")
    rng = np.random.default_rng(seed)
    n = len(s)
    values: list[float] = []
    if groups is None:
        for _ in range(n_boot):
            idx = rng.integers(0, n, n)
            yb = y[idx]
            if yb.any() and not yb.all():
                values.append(_auc(s[idx], yb))
        method = "cell"
    else:
        g = np.asarray(groups)
        _, inverse = np.unique(g, return_inverse=True)
        members = [np.nonzero(inverse == k)[0] for k in range(int(inverse.max()) + 1)]
        for _ in range(n_boot):
            idx = np.concatenate([members[k] for k in rng.integers(0, len(members), len(members))])
            yb = y[idx]
            if yb.any() and not yb.all():
                values.append(_auc(s[idx], yb))
        method = "block"
    if values:
        lo, hi = np.quantile(values, [(1.0 - level) / 2.0, 1.0 - (1.0 - level) / 2.0])
    else:
        lo = hi = float("nan")
    return AucInterval(
        auc=_auc(s, y),
        lower=float(lo),
        upper=float(hi),
        level=level,
        n_boot=n_boot,
        n_valid=len(values),
        n_positive=n_pos,
        n_negative=n - n_pos,
        method=method,
    )
