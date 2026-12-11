"""``CorrelogramVariogramFitter``: fans, standardised directional variograms and an accepted fit.

Steps for one domain and element (ADR-0008):

1. Pairs within the largest lag are found once with a KD-tree (scipy) on at most
   ``max_points`` composites; every directional variogram is a standardised variogram
   ``1 - rho(h)`` (correlogram, sill = 1) computed from those pairs.
2. Downhole correlogram (pairs along the hole, one composite length apart) and its intercept:
   the nugget, never below the measurement-error variance of the duplicates.
3. Orientation from fans: the most continuous horizontal azimuth, then the most continuous
   plunge in the vertical plane of that azimuth, then the most continuous direction across the
   major axis. A thin sheet (``request.thin``, already unfolded against its base by the use
   case) only gets the horizontal fan; its third axis is vertical.
4. Experimental variograms along the three axes, lags to ``lag_fraction`` of the extent of the
   domain along each axis, plus the downhole correlogram along the mean drilling direction.
5. Nugget fixed; one or two nested structures fitted by weighted least squares (weights
   pairs / model^2, Cressie 1985) on the lags of the stationary window (``stationary_window``).
   The simplest model that meets the acceptance criteria (``FitCriteria``) is kept; if none
   does, the one with the smallest worst misfit is kept and flagged.
"""

from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import least_squares
from scipy.spatial import cKDTree

from porphyry_geomodel.application.estimation_models import (
    Fan,
    FittedVariogram,
    VariogramRequest,
    VariographyParams,
)
from porphyry_geomodel.domain.variography import (
    ExperimentalVariogram,
    FitAssessment,
    FitCriteria,
    HoleGeometry,
    Structure,
    VariogramModel,
    assess_fit,
    continuity,
    direction_vector,
    directional_correlogram,
    downhole_correlogram,
    extent_along,
    hole_geometry,
    nugget_from_downhole,
    rotation_axes,
    stationary_window,
)

Array = NDArray[np.float64]
#: The axes of the fitting frame, in the order of the orientation (not ranked by range: the
#: ordered major / semi-major / minor form is ``domain.variogram_axes``, spec 005 AC94).
AXIS_NAMES = ("axis 1", "axis 2", "axis 3")


@dataclass(frozen=True)
class PairSet:
    """Separation vectors and head/tail values of every pair closer than ``max_distance``."""

    vectors: Array
    head: Array
    tail: Array
    max_distance: float

    @classmethod
    def build(
        cls, xyz: Array, values: Array, max_distance: float, max_points: int, seed: int
    ) -> "PairSet":
        if len(values) > max_points:
            keep = np.sort(
                np.random.default_rng(seed).choice(len(values), max_points, replace=False)
            )
            xyz, values = xyz[keep], values[keep]
        pairs = cKDTree(xyz).query_pairs(max_distance, output_type="ndarray")
        i, j = pairs[:, 0], pairs[:, 1]
        return cls(xyz[j] - xyz[i], values[i], values[j], max_distance)

    def along(
        self, direction: Array, lag: float, n_lags: int, p: VariographyParams, name: str = ""
    ) -> ExperimentalVariogram:
        return directional_correlogram(
            self.vectors, self.head, self.tail, direction, lag, n_lags,
            p.angle_tolerance_deg, p.bandwidth_m, name,
        )  # fmt: skip


@dataclass(frozen=True)
class _Setup:
    """Standardised evidence, geometry and bounds shared by the fits of one request."""

    nugget: float
    nugget_source: str
    geometry: HoleGeometry
    orientation: tuple[float, float, float]
    experimental: tuple[ExperimentalVariogram, ...]
    windows: tuple[NDArray[np.bool_], ...]
    directions: tuple[Array, ...]
    downhole: ExperimentalVariogram
    upper: tuple[float, float, float]
    fans: tuple[Fan, ...]
    variance: float
    n: int


class CorrelogramVariogramFitter:
    """Fit a standardised nested model with the nugget from the downhole correlogram."""

    def fit(self, request: VariogramRequest) -> FittedVariogram:
        """Experimental evidence, fitted model and acceptance for one domain and element.

        The experimental parameters (angle tolerance, largest lag) are taken from
        ``params.experimental_schedule``, narrowest first; the first set whose fit meets the
        acceptance criteria is kept, otherwise the set and shape with the smallest worst misfit.
        """
        base = request.params
        schedule = base.experimental_schedule or ((base.angle_tolerance_deg, base.lag_m),)
        tried: list[tuple[_Setup, VariographyParams, VariogramModel, FitAssessment, float]] = []
        for tolerance, lag in schedule:
            p = replace(base, angle_tolerance_deg=tolerance, lag_m=lag)
            s = self._setup(replace(request, params=p))
            model, assessment, sse = self._fit_setup(s, request.thin, p)
            tried.append((s, p, model, assessment, sse))
            if assessment.passed:
                break
        s, p, model, assessment, sse = (
            tried[-1]
            if tried[-1][3].passed
            else min(tried, key=lambda t: max(_finite(t[3].misfit)))
        )
        var = s.variance
        az, plunge, rotation = s.orientation
        meta = {
            "experimental": "standardised variogram 1 - rho(h) (correlogram), sill 1",
            "n_structures": len(model.structures),
            "zonal_axes": [
                [AXIS_NAMES[a] for a in range(3) if st.zonal[a]] for st in model.structures
            ],
            "zonal_range_m": p.zonal_range_m,
            "structure_kind": p.structure_kind,
            "weighted_sse": float(sse),
            "normalised_nugget": s.nugget,
            "nugget_source": s.nugget_source,
            "thin_domain": request.thin,
            "unfolded": request.thin and p.unfold_thin,
            "orientation_from": "fans" if request.orientation is None and p.use_fans else "given",
            "range_upper_bounds_m": list(s.upper),
            "angle_tolerance_deg": p.angle_tolerance_deg,
            "lag_cap_m": p.lag_m,
            "schedule_tried": len(tried),
            "acceptance": {
                "passed": assessment.passed,
                "misfit": list(assessment.misfit),
                "sill": assessment.sill,
                "ranges_inside": assessment.ranges_inside,
                "summary": assessment.summary(),
            },
            "hole_direction": [float(v) for v in s.geometry.direction],
            "thickness_p50_m": s.geometry.vertical_thickness_p50,
            "sample_variance": var,
            "n_samples": s.n,
        }
        scaled = VariogramModel(
            model.nugget * var,
            tuple(
                Structure(st.kind, st.sill * var, st.ranges, st.zonal) for st in model.structures
            ),
            az, request.element, request.domain, "none", meta, plunge, rotation,
        )  # fmt: skip
        return FittedVariogram(
            scaled, s.experimental, s.n, var, None, s.directions, s.downhole, s.fans, assessment,
            s.nugget_source, s.upper, request.thin, s.windows,
        )  # fmt: skip

    def _fit_setup(
        self, s: _Setup, thin: bool, p: VariographyParams
    ) -> tuple[VariogramModel, FitAssessment, float]:
        """Fit every candidate shape on one set of experimental variograms; keep the simplest pass."""
        criteria = FitCriteria(p.sill_band, p.max_misfit, p.bound_margin, p.min_range_m)
        windowed = tuple(
            replace(e, gamma=np.where(w, e.gamma, np.nan))
            for e, w in zip(s.experimental, s.windows, strict=True)
        )
        candidates: list[tuple[VariogramModel, FitAssessment, float]] = []
        for spec in _specs(thin, p):
            model, sse = self._fit_spec(spec, s, windowed, p)
            assessment = assess_fit(model, windowed, list(s.directions), s.upper, criteria)
            candidates.append((model, assessment, sse))
            if assessment.passed:
                return candidates[-1]
        return min(candidates, key=lambda c: max(_finite(c[1].misfit)))

    def _setup(self, request: VariogramRequest) -> _Setup:
        p = request.params
        ok = np.isfinite(request.values)
        xyz, values = request.xyz[ok], request.values[ok]
        n = len(values)
        var = float(np.var(values))
        holes = request.hole_index[ok] if request.hole_index.size else np.zeros(n, np.int64)
        along = request.along_m[ok] if request.along_m.size else np.arange(n, dtype=float)
        lengths = request.lengths[ok] if request.lengths.size else np.full(n, p.downhole_lag_m)
        geometry = hole_geometry(holes, along, xyz, lengths)
        downhole = downhole_correlogram(holes, along, values, p.downhole_lag_m, p.downhole_lags)
        nugget = nugget_from_downhole(downhole, p.nugget_lags, p.min_pairs)
        source = "downhole intercept"
        if nugget is None:
            nugget, source = 0.0, "no downhole pairs: nugget 0"
        floor = request.nugget_floor / var if var > 0 else 0.0
        if floor > nugget:
            nugget, source = floor, "duplicate measurement error (above the downhole intercept)"
        pairs = PairSet.build(xyz, values, p.lag_m * (p.max_lags + 0.5), p.max_points, p.seed)
        fans: tuple[Fan, ...] = ()
        if request.orientation is not None:
            orientation = request.orientation
        elif p.use_fans:
            orientation, fans = self._orientation(pairs, request.thin, p)
        else:
            orientation = (p.azimuth_deg, 0.0, 0.0)
        axes = rotation_axes(*orientation)
        exps, dirs, upper = [], [], []
        for i, name in enumerate(AXIS_NAMES):
            extent = extent_along(xyz, axes[i])
            if request.thin and i == 2:
                upper.append(max(geometry.vertical_thickness_p90, 2 * p.min_range_m))
                continue
            upper.append(float(np.clip(extent, 2 * p.min_range_m, p.max_range_m)))
            max_lag = p.lag_fraction * extent
            lag = float(np.clip(max_lag / 8.0, p.min_lag_m, p.lag_m))
            n_lags = int(np.clip(np.floor(max_lag / lag), 1, p.max_lags))
            exps.append(pairs.along(axes[i], lag, n_lags, p, name))
            dirs.append(axes[i])
        thickness = geometry.along_hole_p90 if request.thin else geometry.along_hole_p50
        n_dh = int(
            np.clip(np.floor(p.lag_fraction * thickness / p.downhole_lag_m), 2, p.downhole_lags)
        )
        exps.append(
            ExperimentalVariogram(
                "downhole", downhole.lags[:n_dh], downhole.gamma[:n_dh], downhole.pairs[:n_dh]
            )
        )
        dirs.append(geometry.direction)
        windows = tuple(stationary_window(e, p.sill_band[1], p.min_pairs) for e in exps)
        return _Setup(
            nugget, source, geometry, orientation, tuple(exps), windows, tuple(dirs), downhole,
            (upper[0], upper[1], upper[2]), fans, var, n,
        )  # fmt: skip

    @staticmethod
    def _orientation(
        pairs: PairSet, thin: bool, p: VariographyParams
    ) -> tuple[tuple[float, float, float], tuple[Fan, ...]]:
        n_lags = max(round(p.fan_reference_m / p.lag_m), 1)

        def score(vec: Array) -> float:
            return continuity(pairs.along(vec, p.lag_m, n_lags, p), p.fan_reference_m, p.min_pairs)

        steps = np.arange(0.0, 180.0, p.fan_step_deg)
        h = np.array([score(direction_vector(a, 0.0)) for a in steps])
        az = float(steps[int(np.nanargmin(h))])
        fans = [Fan("horizontal", steps, h, az)]
        if thin:
            return (az, 0.0, 0.0), tuple(fans)
        plunges = np.arange(-90.0 + p.fan_step_deg, 90.0 + 1e-9, p.fan_step_deg)
        v = np.array([score(direction_vector(az, pl)) for pl in plunges])
        plunge = float(plunges[int(np.nanargmin(v))])
        fans.append(Fan("vertical", plunges, v, plunge))
        if plunge < 0:
            az, plunge = (az + 180.0) % 360.0, -plunge
        base = rotation_axes(az, plunge, 0.0)
        c = np.array(
            [
                score(np.cos(np.radians(r)) * base[1] + np.sin(np.radians(r)) * base[2])
                for r in steps
            ]
        )
        rotation = float(steps[int(np.nanargmin(c))])
        fans.append(Fan("across", steps, c, rotation))
        return (az, plunge, rotation), tuple(fans)

    @staticmethod
    def _fit_spec(
        spec: tuple[tuple[bool, bool, bool], ...],
        s: _Setup,
        windowed: tuple[ExperimentalVariogram, ...],
        p: VariographyParams,
    ) -> tuple[VariogramModel, float]:
        """Fit the structures of ``spec`` (``True`` marks a zonal axis: range at the cap).

        A zonal axis is not fitted: its range is the declared ``zonal_range_m``, finite so that
        every package can take the model as typed, and far enough beyond the search reach that
        the structure stays practically constant along that axis (``zonal_departure``).
        """
        k = len(spec)
        c0 = s.nugget
        az, plunge, rotation = s.orientation
        sill_lo = max(p.sill_band[0] - c0, 0.0)
        sill_hi = max(p.sill_band[1] - c0, sill_lo + 1e-6)
        free = [(i, a) for i, zonal in enumerate(spec) for a in range(3) if not zonal[a]]
        # theta: total partial sill, (k - 1) split fractions, then the free ranges
        lo = np.array([sill_lo, *([0.05] * (k - 1)), *([p.min_range_m] * len(free))])
        hi = np.array([sill_hi, *([0.95] * (k - 1)), *(s.upper[a] for _, a in free)])

        def build(theta: Array) -> VariogramModel:
            sills, left = [], float(theta[0])
            for f in theta[1:k]:
                sills.append(left * float(f))
                left -= sills[-1]
            sills.append(left)
            ranges = [[p.zonal_range_m] * 3 for _ in range(k)]
            for (i, a), r in zip(free, theta[k:], strict=True):
                ranges[i][a] = float(r)
            structures = tuple(
                Structure(
                    p.structure_kind, sills[i], (ranges[i][0], ranges[i][1], ranges[i][2]),
                    (spec[i][0], spec[i][1], spec[i][2]),
                )
                for i in range(k)
            )  # fmt: skip
            return VariogramModel(c0, structures, az, plunge_deg=plunge, rotation_deg=rotation)

        # every fitted lag of every direction as one array: one model evaluation per residual
        used = [
            (e, np.asarray(d), np.isfinite(e.gamma))
            for e, d in zip(windowed, s.directions, strict=True)
        ]
        sep = np.concatenate(
            [np.zeros((0, 3))] + [e.lags[u][:, None] * d[None, :] for e, d, u in used]
        )
        observed = np.concatenate([np.zeros(0)] + [e.gamma[u] for e, _, u in used])
        weight = np.concatenate([np.zeros(0)] + [np.sqrt(e.pairs[u]) for e, _, u in used])

        def residuals(theta: Array) -> Array:
            g = np.maximum(build(theta).variogram(sep), 0.05)
            return np.concatenate([np.zeros(1), (observed - g) * weight / g])

        starts = []
        for frac in (0.2, 0.5, 0.9):
            theta = [float(np.clip(1.0 - c0, sill_lo, sill_hi)), *([0.5] * (k - 1))]
            theta += [frac * (i + 1) / k * s.upper[a] for i, a in free]
            starts.append(np.clip(np.array(theta), lo + 1e-6, hi - 1e-6))
        best: tuple[Array, float] | None = None
        for start in starts:
            sol = least_squares(residuals, start, bounds=(lo, hi), method="trf", max_nfev=400)
            sse = float(np.sum(sol.fun**2))
            if best is None or sse < best[1]:
                best = (sol.x, sse)
        assert best is not None
        model = build(best[0])
        ordered = tuple(sorted(model.structures, key=lambda st: (st.ranges[0], st.ranges[1])))
        return (
            VariogramModel(c0, ordered, az, plunge_deg=plunge, rotation_deg=rotation),
            best[1],
        )


def _specs(thin: bool, p: VariographyParams) -> list[tuple[tuple[bool, bool, bool], ...]]:
    """Candidate model shapes, simplest first (``True`` marks a zonal axis).

    One to ``max_structures`` geometric structures, then, if allowed, a geometric structure
    nested with one that is zonal along the major, the semi-major or (not for a sheet) the minor
    axis: a direction whose variogram stays below the sill across the whole domain. A thin sheet
    is zonal across the sheet in every structure.
    """
    across = thin
    geometric = (False, False, across)
    specs = [(geometric,) * k for k in range(1, p.max_structures + 1)]
    if p.allow_zonal and p.max_structures >= 2:
        specs.append((geometric, (True, False, across)))
        specs.append((geometric, (False, True, across)))
        if not thin:
            specs.append((geometric, (False, False, True)))
    return specs


def _finite(values: tuple[float, ...]) -> list[float]:
    out = [v for v in values if v == v]
    return out or [float("inf")]
