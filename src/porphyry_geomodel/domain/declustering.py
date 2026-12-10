"""Cell declustering of clustered drillhole composites.

Each composite gets a weight inversely proportional to the number of composites that share its
cell, so densely drilled high-grade areas stop dominating the statistics. Because the weights
depend on where the cell grid starts, they are averaged over several shifted origins. The cell
size is the one that minimises the declustered mean (the usual choice when drilling is
concentrated in the high-grade core) among sizes between a lower and an upper bound.
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


@dataclass(frozen=True)
class DeclusterResult:
    """Chosen cell size, the weights (sum to ``n``) and the size / mean curve."""

    cell_size_m: float
    weights: Array
    sizes: tuple[float, ...]
    means: tuple[float, ...]
    naive_mean: float
    declustered_mean: float


def cell_weights(xyz: Array, cell_size: float, z_factor: float = 1.0, n_offsets: int = 4) -> Array:
    """Declustering weights for one cell size, normalised to sum to ``n``.

    ``z_factor`` scales the cell height relative to its width (holes are dense in depth).
    """
    n = len(xyz)
    if n == 0:
        return np.zeros(0)
    size = np.array([cell_size, cell_size, cell_size * z_factor])
    acc = np.zeros(n)
    for k in range(n_offsets):
        shift = size * (k / n_offsets)
        cells = np.floor((xyz - shift) / size).astype(np.int64)
        _, inverse, counts = np.unique(cells, axis=0, return_inverse=True, return_counts=True)
        acc += 1.0 / counts[inverse.ravel()]
    w = acc / n_offsets
    return w * (n / w.sum())


def weighted_mean(values: Array, weights: Array) -> float:
    """Weighted mean of the finite values."""
    ok = ~np.isnan(values)
    if not ok.any():
        return float("nan")
    return float(np.average(values[ok], weights=weights[ok]))


def decluster(
    xyz: Array,
    values: Array,
    sizes: tuple[float, ...],
    z_factor: float = 1.0,
    n_offsets: int = 4,
) -> DeclusterResult:
    """Choose the cell size with the minimum declustered mean and return its weights."""
    if not sizes:
        raise ValueError("at least one cell size is required")
    if len(xyz) < 2:
        w = np.ones(len(xyz))
        m = weighted_mean(values, w)
        return DeclusterResult(sizes[0], w, sizes, (m,) * len(sizes), m, m)
    curve = []
    all_weights = []
    for s in sizes:
        w = cell_weights(xyz, s, z_factor, n_offsets)
        all_weights.append(w)
        curve.append(weighted_mean(values, w))
    best = int(np.nanargmin(curve))
    naive = weighted_mean(values, np.ones(len(xyz)))
    return DeclusterResult(
        cell_size_m=sizes[best],
        weights=all_weights[best],
        sizes=tuple(sizes),
        means=tuple(float(c) for c in curve),
        naive_mean=naive,
        declustered_mean=float(curve[best]),
    )
