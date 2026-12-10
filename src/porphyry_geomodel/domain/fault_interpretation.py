"""A fault interpreted from the drillhole data, never taken from the generator (spec 004 AC73).

A fault zone shows in the core as broken rock: runs with poor recovery and low RQD. In fresh
rock nothing else breaks the core that badly, so every such run in hypogene rock is a point of
the fault zone. The interpretation is the one a geologist makes from the logs:

1. **Plane.** A plane through the broken-core runs of fresh rock (each hole carries equal weight,
   whatever the length of its intersection): a least-median-of-squares plane picks the inliers,
   runs farther than three robust sigma from it are rejected and the plane is refitted. Its
   normal is turned upward, toward the hanging wall of a normal fault.
2. **Throw.** The host contact (base of the volcaniclastic unit) is a gently dipping planar
   horizon. One plane is fitted to all its picks with a step on the hanging-wall side,
   ``z = a + b x + c y + t H``; the step ``-t`` is the vertical throw, with its standard error.

The interpretation is accepted only if it is well supported: enough holes, a plane that the runs
fit tightly, a horizon picked on both sides and a throw larger than twice its standard error.
Otherwise the caller falls back on a stated alternative (a perturbed plane, or no fault).
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.core_records import CoreRun
from porphyry_geomodel.domain.drillhole import LithologyInterval
from porphyry_geomodel.domain.structural import FaultSurface

Array = NDArray[np.float64]


@dataclass(frozen=True)
class FaultCriteria:
    """What counts as fault rock and when the interpretation is accepted."""

    max_recovery_pct: float = 75.0  # fresh core recovers about 97 %
    max_rqd_pct: float = 30.0  # fresh core has an RQD of about 84 %
    zones: tuple[str, ...] = ("HYP",)  # weathered core is broken for other reasons
    min_holes: int = 4
    max_rms_m: float = 10.0  # the broken zone is a few metres to tens of metres wide
    min_picks_per_side: int = 3
    min_throw_m: float = 5.0  # a smaller step is not resolved by picks that scatter a few metres
    min_throw_t: float = 2.0  # throw / standard error


@dataclass(frozen=True)
class BrokenRun:
    """A core run that meets the fault-rock criteria, with its midpoint position."""

    hole_id: str
    from_m: float
    to_m: float
    xyz: tuple[float, float, float]


@dataclass(frozen=True)
class FaultInterpretation:
    """The plane and throw read from the data, the evidence and whether it is accepted.

    ``surface`` is ``None`` when the interpretation is rejected; ``reason`` says why either way.
    """

    surface: FaultSurface | None
    accepted: bool
    reason: str
    n_runs: int
    n_holes: int
    n_runs_used: int
    rms_m: float
    dip_deg: float
    dip_azimuth_deg: float
    throw_m: float
    throw_se_m: float
    n_picks_hanging: int
    n_picks_foot: int


def broken_runs(
    runs: Iterable[CoreRun], logs: Iterable[LithologyInterval], criteria: FaultCriteria
) -> list[tuple[str, float, float]]:
    """``(hole, from, to)`` of every run of fault rock: poor recovery and RQD in a fresh zone.

    The weathering zone is the logged one at the run midpoint; a run outside the log is skipped.
    """
    by_hole: dict[str, list[LithologyInterval]] = {}
    for iv in logs:
        by_hole.setdefault(iv.hole_id, []).append(iv)
    out = []
    for r in runs:
        if r.recovery_pct >= criteria.max_recovery_pct or r.rqd_pct >= criteria.max_rqd_pct:
            continue
        mid = r.midpoint
        hit = next((i for i in by_hole.get(r.hole_id, ()) if i.from_m <= mid < i.to_m), None)
        if hit is not None and hit.weathering in criteria.zones:
            out.append((r.hole_id, r.from_m, r.to_m))
    return out


def _weighted_plane(points: Array, weights: Array) -> tuple[Array, Array, Array]:
    """Weighted centroid, unit normal and singular values of the plane through ``points``."""
    w = weights / weights.sum()
    centre = (w[:, None] * points).sum(axis=0)
    _, s, vt = np.linalg.svd(np.sqrt(w)[:, None] * (points - centre), full_matrices=False)
    normal = vt[-1] / np.linalg.norm(vt[-1])
    return centre, normal, s


def _weighted_median(values: Array, weights: Array) -> float:
    order = np.argsort(values)
    cum = np.cumsum(weights[order])
    return float(values[order][np.searchsorted(cum, 0.5 * cum[-1])])


def _robust_scale(resid: Array, weights: Array | None = None) -> tuple[float, float]:
    """Weighted median and MAD-based sigma (at least 0.5 m) of residuals."""
    w = np.ones(len(resid)) if weights is None else weights
    centre = _weighted_median(resid, w)
    return centre, max(1.4826 * _weighted_median(np.abs(resid - centre), w), 0.5)


def _trim_plane(pts: Array, weights: Array, trials: int = 600) -> NDArray[np.bool_]:
    """Inliers of a least-median-of-squares plane (Rousseeuw 1984), hole-weighted.

    A single stray run (broken core that is not the fault) carries a whole hole's weight and has
    enough leverage to tilt a least-squares plane toward itself, so the inliers are chosen from
    the plane through three runs that has the smallest weighted median residual (a seeded search,
    runs drawn in proportion to their weight); the runs within three robust sigma of it are kept,
    the plane is refitted to them by least squares and the inliers are taken once more.
    """
    n = len(pts)
    if n <= 3:
        return np.ones(n, dtype=bool)
    rng = np.random.default_rng(20261211)
    prob = weights / weights.sum()
    best, best_cost = None, np.inf
    for _ in range(trials):
        i = rng.choice(n, 3, replace=False, p=prob)
        normal = np.cross(pts[i[1]] - pts[i[0]], pts[i[2]] - pts[i[0]])
        norm = float(np.linalg.norm(normal))
        if norm < 1e-6:
            continue
        resid = (pts - pts[i[0]]) @ (normal / norm)
        cost = _weighted_median(np.abs(resid), weights)
        if cost < best_cost:
            best, best_cost = (pts[i[0]], normal / norm), cost
    if best is None:
        return np.ones(n, dtype=bool)
    resid = (pts - best[0]) @ best[1]
    keep = np.abs(resid) <= 3.0 * max(1.4826 * best_cost, 0.5)
    for _ in range(2):
        centre, normal, _ = _weighted_plane(pts[keep], weights[keep])
        resid = (pts - centre) @ normal
        mid, sigma = _robust_scale(resid[keep], weights[keep])
        now = np.abs(resid - mid) <= 3.0 * sigma
        if now.sum() < 3 or np.array_equal(now, keep):
            break
        keep = now
    return np.asarray(keep, dtype=bool)


def _reject(criteria: FaultCriteria, runs: Sequence[BrokenRun], reason: str) -> FaultInterpretation:
    nan = float("nan")
    holes = len({r.hole_id for r in runs})
    return FaultInterpretation(
        None, False, reason, len(runs), holes, 0, nan, nan, nan, nan, nan, 0, 0
    )


def interpret_fault(
    runs: Sequence[BrokenRun], host_picks: Array, criteria: FaultCriteria | None = None
) -> FaultInterpretation:
    """Fault plane from the broken runs and throw from the host contact picks (n, 3)."""
    c = criteria or FaultCriteria()
    holes = sorted({r.hole_id for r in runs})
    if len(holes) < c.min_holes:
        return _reject(
            c, runs, f"broken core in fresh rock in {len(holes)} holes; at least {c.min_holes}"
        )
    pts = np.array([r.xyz for r in runs], dtype=float)
    hole_of = np.array([holes.index(r.hole_id) for r in runs])
    count = np.bincount(hole_of, minlength=len(holes)).astype(float)
    weights = 1.0 / count[hole_of]  # every hole counts once
    keep = _trim_plane(pts, weights)
    centre, normal, sv = _weighted_plane(pts[keep], weights[keep])
    if sv[1] < 0.1 * sv[0]:
        return _reject(c, runs, "the broken runs lie along a line: the plane is undetermined")
    if normal[2] < 0:
        normal = -normal  # toward the hanging wall, which lies above a normal fault
    resid = (pts[keep] - centre) @ normal
    w = weights[keep] / weights[keep].sum()
    rms = float(np.sqrt((w * resid**2).sum()))
    dip = float(np.degrees(np.arccos(np.clip(normal[2], -1.0, 1.0))))
    dip_az = float(np.degrees(np.arctan2(normal[0], normal[1])) % 360.0)
    used_holes = len(set(hole_of[keep].tolist()))
    throw, se, n_hang, n_foot = _throw(host_picks, centre, normal)
    base: dict[str, Any] = {
        "n_runs": len(runs),
        "n_holes": len(holes),
        "n_runs_used": int(keep.sum()),
        "rms_m": rms,
        "dip_deg": dip,
        "dip_azimuth_deg": dip_az,
        "throw_m": throw,
        "throw_se_m": se,
        "n_picks_hanging": n_hang,
        "n_picks_foot": n_foot,
    }
    problems = []
    if used_holes < c.min_holes:
        problems.append(f"only {used_holes} holes fit the plane")
    if rms > c.max_rms_m:
        problems.append(f"the runs scatter {rms:.1f} m about the plane (limit {c.max_rms_m:g} m)")
    if min(n_hang, n_foot) < c.min_picks_per_side:
        problems.append(
            f"host contact picked {n_hang} times in the hanging wall and {n_foot} in the "
            f"footwall (at least {c.min_picks_per_side} each)"
        )
    elif not (throw >= c.min_throw_m and throw >= c.min_throw_t * se):
        problems.append(
            f"throw {throw:+.1f} m is not a normal offset of at least {c.min_throw_m:g} m and "
            f"{c.min_throw_t:g} standard errors ({se:.1f} m)"
        )
    if problems:
        return FaultInterpretation(None, False, "; ".join(problems), **base)
    surface = FaultSurface(
        (float(centre[0]), float(centre[1]), float(centre[2])),
        (float(normal[0]), float(normal[1]), float(normal[2])),
        float(throw),
    )
    reason = (
        f"plane through {int(keep.sum())} broken runs of fresh core in {used_holes} holes "
        f"(rms {rms:.1f} m), throw from {n_hang + n_foot} host contact picks"
    )
    return FaultInterpretation(surface, True, reason, **base)


def _throw(picks: Array, centre: Array, normal: Array) -> tuple[float, float, int, int]:
    """Vertical throw (positive: hanging wall down) and its standard error from a stepped plane."""
    nan = float("nan")
    pts = np.asarray(picks, dtype=float).reshape(-1, 3)
    hanging = ((pts - centre) @ normal) > 0.0
    n_hang, n_foot = int(hanging.sum()), int((~hanging).sum())
    if n_hang < 1 or n_foot < 1 or len(pts) < 5:
        return nan, nan, n_hang, n_foot
    x0 = pts[:, :2].mean(axis=0)
    design = np.column_stack(
        [np.ones(len(pts)), pts[:, 0] - x0[0], pts[:, 1] - x0[1], hanging.astype(float)]
    )
    keep = np.ones(len(pts), dtype=bool)
    for _ in range(5):
        coef = np.linalg.lstsq(design[keep], pts[keep, 2], rcond=None)[0]
        resid = pts[:, 2] - design @ coef
        mid, sigma = _robust_scale(resid[keep])
        now = np.abs(resid - mid) <= 3.0 * sigma
        if now.sum() < 5 or np.array_equal(now, keep):
            break
        keep = now
    a = design[keep]
    coef = np.linalg.lstsq(a, pts[keep, 2], rcond=None)[0]
    resid = pts[keep, 2] - a @ coef
    dof = max(int(keep.sum()) - a.shape[1], 1)
    sigma2 = float(resid @ resid) / dof
    try:
        cov = sigma2 * np.linalg.inv(a.T @ a)
        se = float(np.sqrt(cov[3, 3]))
    except np.linalg.LinAlgError:
        se = nan
    return -float(coef[3]), se, int((hanging & keep).sum()), int((~hanging & keep).sum())


def perturbed_fault(
    point: tuple[float, float, float],
    dip_deg: float,
    dip_azimuth_deg: float,
    throw_m: float,
    shifts: tuple[float, float, float],
    seed: int,
) -> tuple[FaultSurface, tuple[float, float, float]]:
    """A deliberately wrong plane: dip, position (along the normal) and throw shifted.

    ``shifts`` are the magnitudes (degrees of dip, metres of position, metres of throw); a seeded
    generator picks the sign of each, so the error is known in size and reproducible. Returns the
    surface and the signed shifts applied.
    """
    rng = np.random.default_rng(seed)
    signs = rng.choice([-1.0, 1.0], size=3)
    d_dip, d_pos, d_throw = (float(s * m) for s, m in zip(signs, shifts, strict=True))
    base = FaultSurface.from_dip(point, dip_deg, dip_azimuth_deg, throw_m)
    moved = tuple(float(p + d_pos * n) for p, n in zip(point, base.normal, strict=True))
    surface = FaultSurface.from_dip(
        (moved[0], moved[1], moved[2]),
        float(np.clip(dip_deg + d_dip, 1.0, 89.0)),
        dip_azimuth_deg,
        max(throw_m + d_throw, 0.0),
    )
    return surface, (d_dip, d_pos, d_throw)


def fault_variants(
    surface: FaultSurface, shifts: tuple[float, float, float]
) -> dict[str, FaultSurface | None]:
    """The interpreted fault and one-at-a-time shifts of it, plus no fault (sensitivity runs).

    The dip turns about the strike line through the plane's point; the position moves along the
    normal; the throw changes alone.
    """
    n = np.array(surface.normal)
    dip = float(np.degrees(np.arccos(np.clip(n[2], -1.0, 1.0))))
    dip_az = float(np.degrees(np.arctan2(n[0], n[1])) % 360.0)
    d_dip, d_pos, d_throw = shifts
    p = surface.point
    out: dict[str, FaultSurface | None] = {"interpreted": surface}
    for sign, tag in ((-1.0, "-"), (1.0, "+")):
        out[f"dip {tag}{d_dip:g} deg"] = FaultSurface.from_dip(
            p, float(np.clip(dip + sign * d_dip, 1.0, 89.0)), dip_az, surface.throw_m
        )
        moved = tuple(float(v + sign * d_pos * k) for v, k in zip(p, n, strict=True))
        out[f"position {tag}{d_pos:g} m"] = FaultSurface(
            (moved[0], moved[1], moved[2]), surface.normal, surface.throw_m
        )
        out[f"throw {tag}{d_throw:g} m"] = FaultSurface(
            p, surface.normal, max(surface.throw_m + sign * d_throw, 0.0)
        )
    out["no fault"] = None
    return out
