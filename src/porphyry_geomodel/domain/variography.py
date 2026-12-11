"""Variogram models, experimental variograms along holes, nugget and fit acceptance.

Geometry: the first (major) axis points along ``azimuth_deg`` (clockwise from north) and plunges
``plunge_deg`` below the horizontal; the second axis starts horizontal and perpendicular to the
first, the third completes the right-handed frame (vertical when the plunge is zero); both turn
by ``rotation_deg`` about the major axis. With plunge and rotation zero this is the original
horizontal-major / horizontal-across / vertical frame. Each structure has one range per axis.
``exponential`` structures use the *practical* range (the distance at which the correlation falls
to 5 %), ``spherical`` ones the true range. Coordinates are east, north, RL in metres.

The three axes form the *fitting frame*: they are numbered in the order of the orientation that
was fitted (fans or the geological prior), not in the order of their ranges, so the first axis is
not necessarily the longest. :mod:`porphyry_geomodel.domain.variogram_axes` gives the ordered
(major, semi-major, minor) form of each structure (spec 005 AC94).

Every range is finite. A direction without a resolved range (zonal) carries a declared finite cap
and is flagged in ``Structure.zonal``; :func:`zonal_departure` states how far the capped structure
departs from a truly zonal one within a given reach.
"""

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]
KINDS = ("spherical", "exponential")


@dataclass(frozen=True)
class Structure:
    """One nested structure: partial sill and ranges along the three axes of the fitting frame.

    ``zonal`` flags the axes along which the data resolve no range (for example across a thin
    blanket modelled in two dimensions): their range is a declared finite cap, far beyond any
    separation the estimate uses, so the structure adds almost no variance along that axis. A
    zonal range is stated, not fitted, and the fit acceptance does not test it against a bound.
    """

    kind: str
    sill: float
    ranges: tuple[float, float, float]
    zonal: tuple[bool, bool, bool] = (False, False, False)

    def __post_init__(self) -> None:
        """Reject unknown shapes, non-finite or non-positive ranges and negative sills."""
        if self.kind not in KINDS:
            raise ValueError(f"unknown structure {self.kind!r}; use one of {KINDS}")
        if not all(np.isfinite(r) for r in self.ranges):
            raise ValueError(
                "ranges must be finite: a zonal axis takes a declared cap (zonal_range_m), "
                "which no package confuses with a fitted range"
            )
        if self.sill < 0 or min(self.ranges) <= 0:
            raise ValueError("sill must be >= 0 and ranges > 0")


def zonal_departure(kind: str, range_m: float, reach_m: float) -> float:
    """Loss of correlation ``1 - corr(reach)`` of a structure of ``range_m`` at ``reach_m``.

    A capped zonal axis keeps ``1 - zonal_departure`` of the structure's covariance at the
    largest separation the estimate uses, so the capped model departs from the zonal one by at
    most this fraction of that structure's sill.
    """
    return float(1.0 - _shape(kind, np.array([reach_m / range_m]))[0])


def _shape(kind: str, h: Array) -> Array:
    """Correlation (1 at zero lag) of a unit-range structure at reduced distance ``h``."""
    if kind == "spherical":
        return np.where(h < 1.0, 1.0 - 1.5 * h + 0.5 * h**3, 0.0)
    return np.exp(-3.0 * h)


@dataclass(frozen=True)
class VariogramModel:
    """``gamma(h) = nugget + sum sill_i * (1 - corr_i(h))`` for ``h > 0``."""

    nugget: float
    structures: tuple[Structure, ...]
    azimuth_deg: float = 315.0
    element: str = ""
    domain: str = ""
    transform: str = "none"
    meta: dict[str, Any] = field(default_factory=dict, compare=False)
    plunge_deg: float = 0.0
    rotation_deg: float = 0.0

    @property
    def total_sill(self) -> float:
        """Nugget plus the partial sills."""
        return self.nugget + sum(s.sill for s in self.structures)

    @property
    def structural_sill(self) -> float:
        """Sum of the partial sills (the continuous part of the covariance)."""
        return sum(s.sill for s in self.structures)

    def axes(self) -> Array:
        """Rows are the unit vectors of the three axes (see the module docstring)."""
        return rotation_axes(self.azimuth_deg, self.plunge_deg, self.rotation_deg)

    def _reduced(self, d: Array, s: Structure) -> Array:
        local = d @ self.axes().T
        return np.sqrt(np.sum((local / np.asarray(s.ranges)) ** 2, axis=-1))

    def structural_covariance(self, d: Array) -> Array:
        """Covariance of the structures only (no nugget) for separation vectors ``d (..., 3)``."""
        out = np.zeros(d.shape[:-1])
        for s in self.structures:
            out = out + s.sill * _shape(s.kind, self._reduced(d, s))
        return out

    def covariance(self, d: Array) -> Array:
        """Full covariance: the nugget applies only at zero separation."""
        c = self.structural_covariance(d)
        zero = np.all(d == 0.0, axis=-1)
        return np.where(zero, c + self.nugget, c)

    def variogram(self, d: Array) -> Array:
        """Semivariogram for separation vectors ``d (..., 3)`` (0 at zero lag)."""
        g = self.structural_sill - self.structural_covariance(d) + self.nugget
        return np.where(np.all(d == 0.0, axis=-1), 0.0, g)

    def effective_ranges(self) -> tuple[float, float, float]:
        """Largest range along each axis over the structures."""
        r = np.max([s.ranges for s in self.structures], axis=0)
        return (float(r[0]), float(r[1]), float(r[2]))

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dictionary."""
        return {
            "element": self.element,
            "domain": self.domain,
            "transform": self.transform,
            "azimuth_deg": self.azimuth_deg,
            "plunge_deg": self.plunge_deg,
            "rotation_deg": self.rotation_deg,
            "nugget": self.nugget,
            "structures": [
                {
                    "kind": s.kind,
                    "sill": s.sill,
                    "ranges_m": list(s.ranges),
                    "zonal_axes": list(s.zonal),
                }
                for s in self.structures
            ],
            "total_sill": self.total_sill,
            "effective_ranges_m": list(self.effective_ranges()),
            "meta": self.meta,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VariogramModel":
        """Inverse of :meth:`to_dict`."""
        return cls(
            nugget=float(data["nugget"]),
            structures=tuple(
                Structure(
                    s["kind"],
                    float(s["sill"]),
                    tuple(float(r) for r in s["ranges_m"]),  # type: ignore[arg-type]
                    tuple(bool(z) for z in s.get("zonal_axes", (False, False, False))),  # type: ignore[arg-type]
                )
                for s in data["structures"]
            ),
            azimuth_deg=float(data["azimuth_deg"]),
            element=str(data.get("element", "")),
            domain=str(data.get("domain", "")),
            transform=str(data.get("transform", "none")),
            meta=dict(data.get("meta", {})),
            plunge_deg=float(data.get("plunge_deg", 0.0)),
            rotation_deg=float(data.get("rotation_deg", 0.0)),
        )


@dataclass(frozen=True)
class ExperimentalVariogram:
    """Experimental semivariogram of one direction (lag centres, values, pair counts)."""

    direction: str
    lags: Array
    gamma: Array
    pairs: NDArray[np.int64] | Array


def rotation_axes(azimuth_deg: float, plunge_deg: float = 0.0, rotation_deg: float = 0.0) -> Array:
    """Rows: unit vectors of the major, second and third axes of an anisotropy ellipsoid.

    The result is cached per orientation and read-only: a variogram fit evaluates the model
    thousands of times in one orientation.
    """
    return _rotation_axes(float(azimuth_deg), float(plunge_deg), float(rotation_deg))


@lru_cache(maxsize=1024)
def _rotation_axes(azimuth_deg: float, plunge_deg: float, rotation_deg: float) -> Array:
    major = direction_vector(azimuth_deg, plunge_deg)
    across = direction_vector(azimuth_deg + 90.0, 0.0)
    normal = np.cross(across, major)
    r = np.radians(rotation_deg)
    second = np.cos(r) * across + np.sin(r) * normal
    third = -np.sin(r) * across + np.cos(r) * normal
    axes = np.array([major, second, third])
    axes.setflags(write=False)
    return axes


def direction_vector(azimuth_deg: float, dip_deg: float) -> Array:
    """Unit vector of a direction: azimuth clockwise from north, dip positive downwards."""
    a, d = np.radians(azimuth_deg), np.radians(dip_deg)
    return np.array([np.sin(a) * np.cos(d), np.cos(a) * np.cos(d), -np.sin(d)])


def model_gamma_along(model: VariogramModel, direction: Array, lags: Array) -> Array:
    """Model semivariogram along a direction at the given lags."""
    d = lags[:, None] * np.asarray(direction)[None, :]
    return model.variogram(d)


def nugget_from_downhole(
    e: ExperimentalVariogram, n_first: int = 3, min_pairs: int = 30
) -> float | None:
    """Intercept at zero lag of a pair-weighted line through the first downhole lags.

    The result is clipped to ``[0, gamma(first lag)]``. ``None`` when fewer than two of the first
    lags have ``min_pairs`` pairs.
    """
    use = np.flatnonzero((e.pairs >= min_pairs) & np.isfinite(e.gamma))[:n_first]
    if use.size < 2:
        return None
    _, intercept = np.polyfit(e.lags[use], e.gamma[use], 1, w=np.sqrt(e.pairs[use]))
    return float(np.clip(intercept, 0.0, e.gamma[use[0]]))


def relative_error_variance(a: Array, b: Array) -> float:
    """Relative error variance of one measurement from duplicate pairs (``0`` without pairs)."""
    ok = np.isfinite(a) & np.isfinite(b) & (a + b > 0)
    if not ok.any():
        return 0.0
    rel = (a[ok] - b[ok]) / (0.5 * (a[ok] + b[ok]))
    return float(np.mean(rel**2)) / 2.0


def measurement_nugget(
    relative_variance: float, values: Array, samples_per_composite: float
) -> float:
    """Error variance of a composite from a relative error variance of its samples.

    A multiplicative error of relative variance ``r`` adds ``r * E[z^2]`` to the variance of one
    sample; a composite averages ``samples_per_composite`` independent errors.
    """
    v = values[np.isfinite(values)]
    if v.size == 0:
        return 0.0
    return relative_variance * float(np.mean(v**2)) / max(samples_per_composite, 1.0)


def extent_along(xyz: Array, direction: Array) -> float:
    """Spread of the points projected on a direction (max minus min)."""
    if len(xyz) == 0:
        return 0.0
    proj = np.asarray(xyz) @ np.asarray(direction)
    return float(proj.max() - proj.min())


def continuity(e: ExperimentalVariogram, reference_m: float, min_pairs: int = 1) -> float:
    """Mean of ``gamma`` over the lags up to ``reference_m``: lower means more continuous.

    Every lag with at least ``min_pairs`` pairs counts once, so the short lags, which carry the
    anisotropy, weigh as much as the long ones, which hold most of the pairs.
    """
    use = (e.lags <= reference_m + 1e-9) & (e.pairs >= min_pairs) & np.isfinite(e.gamma)
    if not use.any():
        return float("nan")
    return float(np.mean(e.gamma[use]))


@dataclass(frozen=True)
class FitCriteria:
    """Acceptance criteria of a variogram fit, in units of the sample variance (sill = 1)."""

    sill_band: tuple[float, float] = (0.8, 1.2)
    max_misfit: float = 0.10
    bound_margin: float = 0.02
    min_range_m: float = 5.0


@dataclass(frozen=True)
class FitAssessment:
    """Outcome of the acceptance criteria of one fit."""

    misfit: tuple[float, ...]  # pair-weighted mean |experimental - model| per direction
    sill: float
    sill_ok: bool
    ranges_inside: bool
    criteria: FitCriteria

    @property
    def misfit_ok(self) -> bool:
        """Every direction fits within the misfit limit (``nan``: no usable lag, ignored)."""
        return all(not m > self.criteria.max_misfit for m in self.misfit)

    @property
    def passed(self) -> bool:
        """All criteria are met."""
        return self.sill_ok and self.ranges_inside and self.misfit_ok

    def summary(self) -> str:
        """One line naming each criterion and its result."""
        c = self.criteria
        worst = max((m for m in self.misfit if m == m), default=float("nan"))
        return (
            f"sill {self.sill:.2f} in [{c.sill_band[0]:g}, {c.sill_band[1]:g}]: "
            f"{'yes' if self.sill_ok else 'NO'}; misfit {worst:.3f} <= {c.max_misfit:g}: "
            f"{'yes' if self.misfit_ok else 'NO'}; ranges inside bounds: "
            f"{'yes' if self.ranges_inside else 'NO'}"
        )


def assess_fit(
    model: VariogramModel,
    experimental: tuple[ExperimentalVariogram, ...],
    directions: list[Array],
    upper_bounds: tuple[float, float, float],
    criteria: FitCriteria,
) -> FitAssessment:
    """Check a (normalised) model against its experimental points and its range bounds."""
    misfit = []
    for e, d in zip(experimental, directions, strict=True):
        use = (e.pairs > 0) & np.isfinite(e.gamma) & (e.lags > 0)
        if not use.any():
            misfit.append(float("nan"))
            continue
        g = model_gamma_along(model, d, e.lags[use])
        misfit.append(float(np.average(np.abs(e.gamma[use] - g), weights=e.pairs[use])))
    margin = criteria.bound_margin
    inside = all(
        criteria.min_range_m * (1 + margin) < r < ub * (1 - margin)
        for s in model.structures
        for r, ub, zonal in zip(s.ranges, upper_bounds, s.zonal, strict=True)
        if not zonal  # a zonal axis carries a declared cap, not a fitted range
    )
    lo, hi = criteria.sill_band
    return FitAssessment(
        tuple(misfit), model.total_sill, lo <= model.total_sill <= hi, inside, criteria
    )


@dataclass(frozen=True)
class HoleGeometry:
    """Mean drilling direction through a domain and the domain thickness along the holes."""

    direction: Array  # unit vector, pointing down the holes
    along_hole_p50: float
    along_hole_p90: float
    vertical_thickness_p50: float
    vertical_thickness_p90: float


def hole_geometry(
    hole_index: NDArray[np.int64], along_m: Array, xyz: Array, lengths: Array
) -> HoleGeometry:
    """Mean direction of the holes (from consecutive composites) and the intersected thickness.

    The thickness of a hole is the along-hole span of its composites plus one composite length;
    the vertical thickness is that span projected on the vertical.
    """
    vectors = []
    spans, vertical = [], []
    for h in np.unique(hole_index):
        sel = np.flatnonzero(hole_index == h)
        order = sel[np.argsort(along_m[sel])]
        a, p = along_m[order], xyz[order]
        span = float(a[-1] - a[0] + np.mean(lengths[order]))
        spans.append(span)
        if order.size > 1:
            d = (p[-1] - p[0]) / max(float(a[-1] - a[0]), 1e-9)
            vectors.append(d / max(float(np.linalg.norm(d)), 1e-12))
            vertical.append(span * abs(float(vectors[-1][2])))
        else:
            vertical.append(span)
    mean = np.mean(vectors, axis=0) if vectors else np.array([0.0, 0.0, -1.0])
    mean = mean / max(float(np.linalg.norm(mean)), 1e-12)
    return HoleGeometry(
        mean,
        float(np.percentile(spans, 50)),
        float(np.percentile(spans, 90)),
        float(np.percentile(vertical, 50)),
        float(np.percentile(vertical, 90)),
    )


def _correlogram(
    k: NDArray[np.int64], head: Array, tail: Array, n_lags: int
) -> tuple[Array, NDArray[np.int64]]:
    """``1 - rho`` per lag index from head and tail values (lag means and variances removed)."""
    inside = (k >= 0) & (k < n_lags)
    k, h, t = k[inside], head[inside], tail[inside]
    n = np.bincount(k, minlength=n_lags).astype(np.int64)

    def total(x: Array) -> Array:
        return np.bincount(k, weights=x, minlength=n_lags)

    m = np.maximum(n, 1)
    mh, mt = total(h) / m, total(t) / m
    vh = total(h * h) / m - mh**2
    vt = total(t * t) / m - mt**2
    cov = total(h * t) / m - mh * mt
    ok = (n >= 2) & (vh > 1e-12) & (vt > 1e-12)
    rho = np.where(ok, cov / np.sqrt(np.where(ok, vh * vt, 1.0)), np.nan)
    return 1.0 - rho, n


def directional_correlogram(
    vectors: Array,
    head: Array,
    tail: Array,
    direction: Array,
    lag: float,
    n_lags: int,
    tolerance_deg: float,
    bandwidth_m: float,
    name: str = "",
) -> ExperimentalVariogram:
    """Standardised variogram ``1 - rho(h)`` along a direction from pair separation vectors.

    A pair belongs to the direction when its separation makes at most ``tolerance_deg`` with it
    (either sense) and lies within ``bandwidth_m`` of its line; lag ``k`` (``k = 1 .. n_lags``)
    holds the separations within half a lag of ``k lag``. The correlogram removes the
    head and tail means and variances of each lag, so its sill is 1 by construction and it is
    less sensitive to a trend or a proportional effect than the semivariogram.
    """
    d = np.asarray(direction, dtype=float)
    dist = np.linalg.norm(vectors, axis=1)
    along = vectors @ d
    perp = np.sqrt(np.maximum(dist**2 - along**2, 0.0))
    keep = (np.abs(along) >= np.cos(np.radians(tolerance_deg)) * dist) & (perp <= bandwidth_m)
    keep &= dist > 0
    flip = along < 0
    h = np.where(flip, tail, head)[keep]
    t = np.where(flip, head, tail)[keep]
    k = np.rint(dist[keep] / lag).astype(np.int64) - 1
    gamma, n = _correlogram(k, h, t, n_lags)
    return ExperimentalVariogram(name, lag * np.arange(1, n_lags + 1, dtype=np.float64), gamma, n)


def downhole_correlogram(
    hole_index: NDArray[np.int64], along_m: Array, values: Array, lag: float, n_lags: int
) -> ExperimentalVariogram:
    """Standardised downhole variogram ``1 - rho``: pairs in the same hole by along-hole distance.

    Lag ``k`` (``k = 1 .. n_lags``) collects the pairs whose midpoint distance rounds to ``k``
    lags.
    """
    ks, heads, tails = [], [], []
    ok = np.isfinite(values)
    for hole in np.unique(hole_index[ok]):
        sel = ok & (hole_index == hole)
        a, v = along_m[sel], values[sel]
        i, j = np.triu_indices(a.size, 1)
        ks.append(np.rint(np.abs(a[i] - a[j]) / lag).astype(np.int64) - 1)
        heads.append(v[i])
        tails.append(v[j])
    if not ks:
        return ExperimentalVariogram(
            "downhole", lag * np.arange(1, n_lags + 1, dtype=np.float64), np.full(n_lags, np.nan),
            np.zeros(n_lags, dtype=np.int64),
        )  # fmt: skip
    gamma, n = _correlogram(
        np.concatenate(ks), np.concatenate(heads), np.concatenate(tails), n_lags
    )
    return ExperimentalVariogram(
        "downhole", lag * np.arange(1, n_lags + 1, dtype=np.float64), gamma, n
    )


def stationary_window(e: ExperimentalVariogram, upper: float, min_pairs: int) -> NDArray[np.bool_]:
    """Lags used in a fit: enough pairs, and before the first lag rising above ``upper``.

    A standardised variogram well above its sill of 1 at long lags shows a trend (grade
    falling away from the stock) rather than spatial correlation; those lags stay on the
    figure but are left out of the fit and of its acceptance.
    """
    usable = (e.pairs >= min_pairs) & np.isfinite(e.gamma) & (e.lags > 0)
    above = usable & (e.gamma > upper)
    if above.any():
        usable &= np.arange(e.lags.size) < int(np.argmax(above))
    return usable


def base_points(
    hole_index: NDArray[np.int64], xyz: Array, lengths: Array, hole_direction: Array
) -> tuple[Array, Array]:
    """Plan position and elevation of the base of a domain in each hole that crosses it.

    The base is the bottom of the deepest composite: its centre minus half its length along
    the drilling direction.
    """
    xy, z = [], []
    dz = abs(float(hole_direction[2]))
    for hole in np.unique(hole_index):
        sel = np.flatnonzero(hole_index == hole)
        low = sel[int(np.argmin(xyz[sel, 2]))]
        xy.append(xyz[low, :2])
        z.append(float(xyz[low, 2] - 0.5 * lengths[low] * dz))
    return np.array(xy), np.array(z)


@dataclass(frozen=True)
class UnfoldedFrame:
    """Coordinates relative to a domain base: ``z' = z - base(x, y)`` (unfolding of a sheet).

    The base is interpolated in plan from the base points of the holes (inverse distance
    squared over the ``neighbours`` nearest holes), so samples and blocks share one reference
    and a thin, undulating sheet becomes flat for variography and the search.
    """

    xy: Array
    z: Array
    neighbours: int = 8

    def base_at(self, xy: Array) -> Array:
        """Base elevation at plan positions ``(n, 2)``."""
        out = np.empty(len(xy))
        k = min(self.neighbours, len(self.z))
        for start in range(0, len(xy), 20000):
            chunk = xy[start : start + 20000]
            d = np.linalg.norm(chunk[:, None, :] - self.xy[None, :, :], axis=2)
            idx = np.argpartition(d, k - 1, axis=1)[:, :k]
            dk = np.take_along_axis(d, idx, axis=1)
            w = 1.0 / np.maximum(dk, 1e-6) ** 2
            out[start : start + 20000] = (w * self.z[idx]).sum(axis=1) / w.sum(axis=1)
        return out

    def unfold(self, xyz: Array) -> Array:
        """Same points with the elevation replaced by the height above the base."""
        out = np.array(xyz, dtype=float, copy=True)
        out[:, 2] = xyz[:, 2] - self.base_at(xyz[:, :2])
        return out
