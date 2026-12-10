"""Proximal halo: where the halo grade still feels the stock (spec 004 AC70).

The Cu of the host rocks decays away from the porphyry stock. Estimating the whole halo as one
domain mixes that trend into one stationary mean. The halo is split at the distance from the
stock contact where the binned mean grade has fallen ``fraction`` of the way from the first bin
to the distal mean; inside it is the proximal halo, beyond it the distal halo. Distances are
3D, from a block or composite to the nearest block of the modelled stock.
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


@dataclass(frozen=True)
class DistanceProfile:
    """Mean grade per distance bin from the stock (one-sided)."""

    edges: Array
    mean: Array
    count: NDArray[np.int64]

    @property
    def centres(self) -> Array:
        """Bin centres."""
        return 0.5 * (self.edges[:-1] + self.edges[1:])


@dataclass(frozen=True)
class HaloDistance:
    """The chosen proximal-halo distance and the evidence."""

    distance_m: float
    near_mean: float
    distal_mean: float
    threshold: float
    fraction: float
    reason: str


@dataclass(frozen=True)
class Trend:
    """Grade trend with distance inside one interval: what the split should reduce."""

    lo_m: float
    hi_m: float
    n: int
    mean: float
    cv: float
    slope_per_100m: float  # least-squares change of the grade per 100 m of distance
    end_ratio: float  # mean of the first bin over the mean of the last bin


def distance_profile(distance: Array, values: Array, bin_m: float, max_m: float) -> DistanceProfile:
    """Mean of ``values`` in bins of ``bin_m`` from 0 to ``max_m``."""
    ok = np.isfinite(distance) & np.isfinite(values) & (distance >= 0)
    d, v = distance[ok], values[ok]
    edges = np.arange(0.0, max_m + 0.5 * bin_m, bin_m)
    k = np.digitize(d, edges) - 1
    inside = (k >= 0) & (k < len(edges) - 1)
    count = np.bincount(k[inside], minlength=len(edges) - 1).astype(np.int64)
    total = np.bincount(k[inside], weights=v[inside], minlength=len(edges) - 1)
    mean = np.where(count > 0, total / np.maximum(count, 1), np.nan)
    return DistanceProfile(edges, mean, count)


def choose_halo_distance(
    profile: DistanceProfile, fraction: float = 0.25, min_count: int = 20
) -> HaloDistance:
    """Lower edge of the first bin whose mean is at most ``fraction`` of the way to the first bin.

    The distal mean is the count-weighted mean of the last quarter of the bins; bins with fewer
    than ``min_count`` values are ignored.
    """
    ok = (profile.count >= min_count) & np.isfinite(profile.mean)
    idx = np.flatnonzero(ok)
    if idx.size < 4:
        raise ValueError("too few populated distance bins to place the proximal halo")
    near = float(profile.mean[idx[0]])
    tail = idx[-max(len(idx) // 4, 1) :]
    distal = float(np.average(profile.mean[tail], weights=profile.count[tail]))
    threshold = distal + fraction * (near - distal)
    below = [i for i in idx[1:] if profile.mean[i] <= threshold]
    edge = float(profile.edges[below[0]]) if below else float(profile.edges[idx[-1]])
    reason = (
        f"the halo mean falls from {near:.3f} next to the stock to a distal {distal:.3f}; it is "
        f"within {fraction:.0%} of that drop ({threshold:.3f}) from {edge:g} m on, so the "
        f"proximal halo is the halo within {edge:g} m of the stock"
    )
    return HaloDistance(edge, near, distal, threshold, fraction, reason)


def trend(distance: Array, values: Array, lo_m: float, hi_m: float, bin_m: float) -> Trend:
    """Trend of ``values`` with distance between ``lo_m`` and ``hi_m``."""
    sel = np.isfinite(distance) & np.isfinite(values) & (distance >= lo_m) & (distance < hi_m)
    d, v = distance[sel], values[sel]
    n = int(sel.sum())
    if n < 3:
        nan = float("nan")
        return Trend(lo_m, hi_m, n, nan, nan, nan, nan)
    slope = float(np.polyfit(d, v, 1)[0]) * 100.0 if np.ptp(d) > 0 else float("nan")
    prof = distance_profile(d - lo_m, v, bin_m, hi_m - lo_m)
    means = prof.mean[np.isfinite(prof.mean)]
    ratio = float(means[0] / means[-1]) if len(means) >= 2 and means[-1] > 0 else float("nan")
    mean = float(v.mean())
    cv = float(v.std() / mean) if mean > 0 else float("nan")
    return Trend(lo_m, hi_m, n, mean, cv, slope, ratio)
