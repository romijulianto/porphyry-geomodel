"""Contact analysis: grade against distance to a domain contact along the holes (ADR-0009).

For holes that cross the contact between domain A and domain B, the distance of each composite
to the nearest change of domain in that hole is signed (negative in A, positive in B). The mean
grade per distance bin shows whether the grade changes abruptly at the contact (a hard
boundary: each domain is estimated from its own samples) or gradually across it (a soft
boundary: samples of the neighbour within the sharing distance inform the estimate).
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


def contact_distances(
    hole_index: NDArray[np.int64], along_m: Array, side_b: NDArray[np.bool_]
) -> Array:
    """Signed along-hole distance to the nearest A/B change in the same hole (``nan`` if none)."""
    out = np.full(len(along_m), np.nan)
    for hole in np.unique(hole_index):
        sel = np.flatnonzero(hole_index == hole)
        order = sel[np.argsort(along_m[sel])]
        a, b = along_m[order], side_b[order]
        change = np.flatnonzero(b[1:] != b[:-1])
        if change.size == 0:
            continue
        contacts = 0.5 * (a[change] + a[change + 1])
        dist = np.min(np.abs(a[:, None] - contacts[None, :]), axis=1)
        out[order] = np.where(b, dist, -dist)
    return out


@dataclass(frozen=True)
class ContactProfile:
    """Mean grade per signed-distance bin, and the far-field means of both sides."""

    edges: Array
    mean: Array
    count: NDArray[np.int64]
    far_a: float
    far_b: float

    @property
    def centres(self) -> Array:
        """Bin centres (negative: domain A)."""
        return 0.5 * (self.edges[:-1] + self.edges[1:])


def contact_profile(distance: Array, values: Array, bin_m: float, max_m: float) -> ContactProfile:
    """Mean grade in bins of ``bin_m`` up to ``max_m`` on each side; far means beyond ``max_m``."""
    ok = np.isfinite(distance) & np.isfinite(values)
    d, v = distance[ok], values[ok]
    edges = np.arange(-max_m, max_m + 0.5 * bin_m, bin_m)
    k = np.digitize(d, edges) - 1
    inside = (k >= 0) & (k < len(edges) - 1)
    count = np.bincount(k[inside], minlength=len(edges) - 1).astype(np.int64)
    total = np.bincount(k[inside], weights=v[inside], minlength=len(edges) - 1)
    mean = np.where(count > 0, total / np.maximum(count, 1), np.nan)
    half = (len(edges) - 1) // 2
    far_a = v[d < -max_m]
    far_b = v[d > max_m]
    return ContactProfile(
        edges, mean, count,
        _mean(far_a) if far_a.size else _mean(mean[:half]),
        _mean(far_b) if far_b.size else _mean(mean[half:]),
    )  # fmt: skip


def _mean(values: Array) -> float:
    finite = values[np.isfinite(values)]
    return float(finite.mean()) if finite.size else float("nan")


@dataclass(frozen=True)
class BoundaryChoice:
    """Hard or soft boundary, the sharing distance and the evidence."""

    kind: str  # "hard" or "soft"
    distance_m: float
    jump: float  # mean of the first B bin minus mean of the last A bin
    contrast: float  # far B mean minus far A mean
    reason: str


def choose_boundary(profile: ContactProfile, jump_ratio: float = 0.5) -> BoundaryChoice:
    """Hard if the step at the contact is at least ``jump_ratio`` of the far-field contrast.

    For a soft boundary the sharing distance is the farthest bin, on the side where it is
    shorter, whose mean is still closer to the contact mean than to the far mean of its side.
    If no bin qualifies on one side the sharing distance is zero, nothing would be shared, and
    the boundary is reported as hard.
    """
    c = profile.centres
    half = len(c) // 2
    last_a, first_b = profile.mean[half - 1], profile.mean[half]
    jump = float(first_b - last_a)
    contrast = profile.far_b - profile.far_a
    if not np.isfinite(jump) or not np.isfinite(contrast):
        return BoundaryChoice(
            "hard", 0.0, jump, contrast, "too few holes cross the contact to profile the grade"
        )
    if abs(jump) >= jump_ratio * abs(contrast):
        return BoundaryChoice(
            "hard", 0.0, jump, contrast,
            f"step {jump:+.3f} at the contact is {_ratio(jump, contrast)} of the far-field "
            f"contrast {contrast:+.3f}: the grade changes at the contact",
        )  # fmt: skip
    contact = 0.5 * (last_a + first_b)
    reach = []
    for side, far in (
        (slice(half - 1, None, -1), profile.far_a),
        (slice(half, None), profile.far_b),
    ):
        dist = 0.0
        for centre, m in zip(np.abs(c[side]), profile.mean[side], strict=True):
            if not np.isfinite(m) or abs(m - contact) >= abs(m - far):
                break
            dist = float(centre)
        reach.append(dist)
    distance = min(reach)
    if distance <= 0.0:
        # a soft boundary that shares no sample is a hard boundary: say so, do not call it soft
        return BoundaryChoice(
            "hard", 0.0, jump, contrast,
            f"step {jump:+.3f} at the contact is only {_ratio(jump, contrast)} of the far-field "
            f"contrast {contrast:+.3f}, but next to the contact one side is already closer to "
            "its own far-field mean than to the contact mean, so no samples would be shared: "
            "each domain uses its own samples",
        )  # fmt: skip
    return BoundaryChoice(
        "soft", distance, jump, contrast,
        f"step {jump:+.3f} at the contact is only {_ratio(jump, contrast)} of the far-field "
        f"contrast {contrast:+.3f}: the grade is gradational; samples within {distance:g} m "
        "of the contact are shared",
    )  # fmt: skip


def _ratio(jump: float, contrast: float) -> str:
    return f"{100 * abs(jump) / abs(contrast):.0f} %" if contrast else "n/a"
