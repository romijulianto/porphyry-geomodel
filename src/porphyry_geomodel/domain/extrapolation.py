"""Extrapolation below the drilling: distance below the data and depth bands (spec 004 AC69).

A block's **distance below the data** is how far it lies below the deepest composite of its
estimation domain within a horizontal footprint around it (zero when a composite of that domain
in the footprint is at or below the block). Grade below that depth is not informed from below:
ordinary kriging projects the bottom-of-hole grade downward, so the estimate stops at a stated
limit below the data.
"""

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


def depth_below_data(blocks: Array, samples: Array, footprint_m: float, chunk: int = 2000) -> Array:
    """Distance (m) of each block below the deepest sample within ``footprint_m`` horizontally.

    ``nan`` where no sample lies within the footprint. Blocks sharing a column (same x, y) are
    computed once.
    """
    out = np.full(len(blocks), np.nan)
    if len(blocks) == 0 or len(samples) == 0:
        return out
    columns, inverse = np.unique(blocks[:, :2], axis=0, return_inverse=True)
    inverse = inverse.ravel()
    deepest = np.full(len(columns), np.nan)
    sxy, sz = samples[:, :2], samples[:, 2]
    r2 = footprint_m**2
    for start in range(0, len(columns), chunk):
        c = columns[start : start + chunk]
        d2 = ((c[:, None, :] - sxy[None, :, :]) ** 2).sum(axis=2)
        z = np.where(d2 <= r2, sz[None, :], np.inf)
        low = z.min(axis=1)
        deepest[start : start + chunk] = np.where(np.isfinite(low), low, np.nan)
    floor = deepest[inverse]
    out = np.maximum(floor - blocks[:, 2], 0.0)
    return np.where(np.isnan(floor), np.nan, out)


def nearest_sample_distance(points: Array, samples: Array, chunk: int = 1000) -> Array:
    """3D distance (m) from each point to its nearest sample; ``inf`` when there is no sample."""
    out = np.full(len(points), np.inf)
    if len(points) == 0 or len(samples) == 0:
        return out
    for start in range(0, len(points), chunk):  # chunked: points x samples distances
        p = points[start : start + chunk]
        d2 = ((p[:, None, :] - samples[None, :, :]) ** 2).sum(axis=2)
        out[start : start + chunk] = np.sqrt(d2.min(axis=1))
    return out


def depth_band(z: Array, band_m: float) -> NDArray[np.str_]:
    """Elevation band label of each block, for example ``RL 1200-1300``."""
    low = np.floor(z / band_m) * band_m
    return np.array([f"RL {lo:.0f}-{lo + band_m:.0f}" for lo in low])
