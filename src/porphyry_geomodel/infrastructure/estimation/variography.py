"""``GstoolsVariogramFitter``: directional experimental variograms (gstools) and a nested fit.

Experimental variograms are estimated with ``gstools.vario_estimate`` along three principal
directions of the anisotropy ellipsoid: the major axis (horizontal, along the stock elongation),
the semi-major axis (horizontal, perpendicular) and the vertical. The model is a nugget plus one
or two nested structures sharing the same orientation, fitted jointly to the three directions by
weighted least squares (weights proportional to pairs / model^2, Cressie 1985). One or two
structures are chosen by AIC. Grades are modelled in original units: no transform is applied
(``transform = none``).
"""

from dataclasses import dataclass

import gstools as gs
import numpy as np
from numpy.typing import NDArray
from scipy.optimize import least_squares

from porphyry_geomodel.application.estimation_models import (
    FittedVariogram,
    VariogramRequest,
    VariographyParams,
)
from porphyry_geomodel.domain.variography import (
    ExperimentalVariogram,
    Structure,
    VariogramModel,
    direction_vector,
    model_gamma_along,
)

Array = NDArray[np.float64]
DIRECTIONS = ("major", "semi-major", "vertical")


def experimental_variograms(
    xyz: Array, values: Array, p: VariographyParams
) -> tuple[ExperimentalVariogram, ...]:
    """Directional experimental semivariograms (gstools) along the three principal axes."""
    specs = (
        ("major", direction_vector(p.azimuth_deg, 0.0), p.lag_m, p.n_lags, p.bandwidth_m),
        (
            "semi-major",
            direction_vector(p.azimuth_deg + 90.0, 0.0),
            p.lag_m,
            p.n_lags,
            p.bandwidth_m,
        ),
        (
            "vertical",
            direction_vector(0.0, 90.0),
            p.vertical_lag_m,
            p.n_vertical_lags,
            p.bandwidth_m,
        ),
    )
    out = []
    for name, vec, lag, n_lags, bandwidth in specs:
        edges = np.arange(0.0, (n_lags + 1) * lag, lag)
        centres, gamma, counts = gs.vario_estimate(
            (xyz[:, 0], xyz[:, 1], xyz[:, 2]),
            values,
            edges,
            direction=vec[None, :],
            angles_tol=np.radians(p.angle_tolerance_deg),
            bandwidth=bandwidth,
            sampling_size=p.max_points if len(values) > p.max_points else None,
            sampling_seed=p.seed,
            return_counts=True,
        )
        out.append(
            ExperimentalVariogram(name, np.asarray(centres), np.asarray(gamma), np.asarray(counts))
        )
    return tuple(out)


@dataclass(frozen=True)
class _Layout:
    """Which axes carry their own range (the others are tied to the previous axis)."""

    own_semi: bool
    own_vertical: bool


def _build(
    theta: Array, k: int, layout: _Layout, p: VariographyParams, var: float
) -> VariogramModel:
    nugget = theta[0] * var
    structures = []
    pos = 1
    for _ in range(k):
        sill = theta[pos] * var
        ra = theta[pos + 1]
        pos += 2
        rb = theta[pos] if layout.own_semi else ra
        pos += int(layout.own_semi)
        rv = theta[pos] if layout.own_vertical else rb
        pos += int(layout.own_vertical)
        structures.append(
            Structure(p.structure_kind, float(sill), (float(ra), float(rb), float(rv)))
        )
    return VariogramModel(float(nugget), tuple(structures), p.azimuth_deg)


class GstoolsVariogramFitter:
    """Fit a nugget + 1..N structure anisotropic model to three directional variograms."""

    def fit(self, request: VariogramRequest) -> FittedVariogram:
        """Experimental variograms and the fitted model of one domain and element."""
        p = request.params
        xyz, values = request.xyz, request.values
        var = float(np.var(values))
        exp = experimental_variograms(xyz, values, p)
        usable = [(e.pairs >= p.min_pairs) & np.isfinite(e.gamma) & (e.lags > 0) for e in exp]
        layout = _Layout(own_semi=usable[1].sum() >= 3, own_vertical=usable[2].sum() >= 3)
        dirs = [
            direction_vector(p.azimuth_deg, 0.0),
            direction_vector(p.azimuth_deg + 90.0, 0.0),
            direction_vector(0.0, 90.0),
        ]
        fits = []
        for k in range(1, p.max_structures + 1):
            fits.append(
                self._fit_k(k, exp, usable, dirs, layout, p, var, fits[-1] if fits else None)
            )
        n_obs = int(sum(u.sum() for u in usable))
        best = min(fits, key=lambda f: self._aic(f[1], n_obs, f[2]))
        theta, sse, n_par = best[0], best[1], best[2]
        model = _build(theta, n_par, layout, p, var)
        k = len(model.structures)
        meta = {
            "n_structures": k,
            "structure_kind": p.structure_kind,
            "weighted_sse": float(sse),
            "aic": {str(i + 1): self._aic(f[1], n_obs, f[2]) for i, f in enumerate(fits)},
            "n_bins_used": n_obs,
            "vertical_range_tied_to_semi_major": not layout.own_vertical,
            "semi_major_range_tied_to_major": not layout.own_semi,
            "sample_variance": var,
            "n_samples": len(values),
        }
        model = VariogramModel(
            model.nugget,
            model.structures,
            p.azimuth_deg,
            request.element,
            request.domain,
            "none",
            meta,
        )
        return FittedVariogram(model, exp, len(values), var)

    @staticmethod
    def _aic(sse: float, n_obs: int, k: int) -> float:
        n_par = 1 + 4 * k
        return n_obs * float(np.log(max(sse, 1e-12) / max(n_obs, 1))) + 2 * n_par

    def _fit_k(
        self,
        k: int,
        exp: tuple[ExperimentalVariogram, ...],
        usable: list[NDArray[np.bool_]],
        dirs: list[Array],
        layout: _Layout,
        p: VariographyParams,
        var: float,
        previous: tuple[Array, float, int] | None,
    ) -> tuple[Array, float, int]:
        per = 1 + int(layout.own_semi) + int(layout.own_vertical)
        lo = np.concatenate([[0.0], np.tile([0.0, *([p.min_range_m] * per)], k)])
        hi = np.concatenate([[1.0], np.tile([2.0, *([p.max_range_m] * per)], k)])

        def residuals(theta: Array) -> Array:
            model = _build(theta, k, layout, p, var)
            res = []
            for e, u, d in zip(exp, usable, dirs, strict=True):
                if not u.any():
                    continue
                g = model_gamma_along(model, d, e.lags[u])
                g = np.maximum(g, 1e-9 * var)
                res.append((e.gamma[u] - g) * np.sqrt(e.pairs[u]) / g)
            excess = max(model.total_sill / var - p.max_sill_ratio, 0.0)
            res.append(np.array([50.0 * excess]))
            return np.concatenate(res)

        starts: list[Array] = []
        for scale in (0.5, 1.0, 2.0):
            r0 = np.clip(
                np.array([100.0, 100.0, 100.0][:per]) * scale, p.min_range_m * 2, p.max_range_m / 2
            )
            theta = [0.1]
            for i in range(k):
                theta += [(0.9 if k == 1 else 0.5), *(r0 * (1.0 + 2.0 * i))]
            starts.append(np.clip(np.array(theta), lo + 1e-6, hi - 1e-6))
        if previous is not None:
            prev_theta, _, prev_k = previous
            extra = np.concatenate([[0.3], np.full(per, p.max_range_m / 2)])
            starts.append(
                np.clip(
                    np.concatenate([prev_theta[: 1 + prev_k * (1 + per)], extra]),
                    lo + 1e-6,
                    hi - 1e-6,
                )
            )
        best: tuple[Array, float, int] | None = None
        for s in starts:
            sol = least_squares(residuals, s, bounds=(lo, hi), method="trf", max_nfev=300)
            sse = float(np.sum(sol.fun**2))
            if best is None or sse < best[1]:
                best = (sol.x, sse, k)
        assert best is not None
        return best
