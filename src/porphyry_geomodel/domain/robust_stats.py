"""Robust statistics for geochemical data: log-scale median/MAD z-scores and additive indices."""

from collections.abc import Mapping

import numpy as np
from numpy.typing import ArrayLike, NDArray

Array = NDArray[np.float64]
MAD_TO_SD = 1.4826


def robust_zscores(values: ArrayLike, *, log: bool = True) -> Array:
    """Median/MAD z-scores (optionally on log10 values); constant data give zeros."""
    v = np.asarray(values, dtype=float)
    x = np.log10(np.maximum(v, 1e-12)) if log else v
    median = np.nanmedian(x)
    mad = np.nanmedian(np.abs(x - median)) * MAD_TO_SD
    if not np.isfinite(mad) or mad == 0.0:
        return np.zeros_like(x)
    return np.asarray((x - median) / mad, dtype=float)


def additive_index(
    columns: Mapping[str, ArrayLike],
    weights: Mapping[str, float],
    *,
    z_floor: float = -2.0,
    z_cap: float = 8.0,
) -> Array:
    """Weighted mean of robust z-scores of the listed elements, each clipped to [floor, cap].

    The cap stops one extreme sample from dominating; the floor stops depleted elements from
    cancelling a strong anomaly of the others.
    """
    total = float(sum(weights.values()))
    if total <= 0.0:
        raise ValueError("weights must sum to a positive number")
    acc: Array | None = None
    for name, weight in weights.items():
        z = np.clip(robust_zscores(columns[name]), z_floor, z_cap) * weight
        acc = z if acc is None else acc + z
    assert acc is not None
    return np.asarray(acc / total, dtype=float)
