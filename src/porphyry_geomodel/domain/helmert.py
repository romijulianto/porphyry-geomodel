"""Least-squares 2D Helmert (similarity, four parameters) mine grid -> UTM from control points.

Model, with ``a = s cos t`` and ``b = s sin t`` (the convention of ``MineGridTransform``)::

    E = tx + a x + b y
    N = ty - b x + a y

The system is linear in ``(a, b, tx, ty)``; the solution is the ordinary least-squares one. The
mine-grid coordinates are treated as error free: all misclosure lands on the UTM side, which is
the usual way a mine grid is tied to a national grid from a handful of surveyed control points.

Standard errors: on centred coordinates the normal matrix of ``(a, b)`` is ``S I`` with
``S = sum((x - mean x)^2 + (y - mean y)^2)``, so ``var(a) = var(b) = sigma0^2 / S`` and, through
the Jacobian of ``s = hypot(a, b)`` and ``t = atan2(b, a)``, ``sd(s) = sigma0 / sqrt(S)`` and
``sd(t) = sigma0 / (s sqrt(S))`` radians. They describe the fit to the control points only: a
systematic error common to all control points does not show in them.
"""

import math
from dataclasses import dataclass

import numpy as np

from porphyry_geomodel.domain.crs import MineGridTransform


@dataclass(frozen=True)
class ControlPoint:
    """A station coordinated in the mine grid and in the national grid (UTM, metres)."""

    point_id: str
    mine_x: float
    mine_y: float
    utm_e: float
    utm_n: float


@dataclass(frozen=True)
class ControlResidual:
    """Observed minus fitted UTM position of one control point (metres)."""

    point_id: str
    d_easting: float
    d_northing: float

    @property
    def horizontal_m(self) -> float:
        """Length of the residual vector."""
        return math.hypot(self.d_easting, self.d_northing)


@dataclass(frozen=True)
class HelmertFit:
    """Result of the adjustment: parameters, residuals and their RMS."""

    rotation_deg: float
    scale: float
    tx: float
    ty: float
    residuals: tuple[ControlResidual, ...]
    n_observations: int
    centred_spread_m2: float = 0.0  # S = sum of squared mine-grid distances from the centroid

    @property
    def degrees_of_freedom(self) -> int:
        """Observations minus the four unknowns."""
        return self.n_observations - 4

    @property
    def rms_m(self) -> float:
        """Root mean square of all residual components (E and N), in metres."""
        sq = [r.d_easting**2 + r.d_northing**2 for r in self.residuals]
        return math.sqrt(sum(sq) / (2 * len(self.residuals)))

    @property
    def sigma0_m(self) -> float | None:
        """A-posteriori standard deviation of unit weight (needs redundancy)."""
        if self.degrees_of_freedom <= 0:
            return None
        sq = sum(r.d_easting**2 + r.d_northing**2 for r in self.residuals)
        return math.sqrt(sq / self.degrees_of_freedom)

    @property
    def scale_sd(self) -> float | None:
        """Standard error of the scale, ``sigma0 / sqrt(S)`` (needs redundancy)."""
        if self.sigma0_m is None or self.centred_spread_m2 <= 0.0:
            return None
        return self.sigma0_m / math.sqrt(self.centred_spread_m2)

    @property
    def rotation_sd_deg(self) -> float | None:
        """Standard error of the rotation, ``sigma0 / (s sqrt(S))``, in degrees."""
        sd = self.scale_sd
        return None if sd is None else math.degrees(sd / self.scale)

    def to_transform(
        self, mine_e0: float, mine_n0: float, rl_offset: float = 1000.0
    ) -> MineGridTransform:
        """The fitted similarity as a ``MineGridTransform`` anchored at ``(mine_e0, mine_n0)``."""
        t = math.radians(self.rotation_deg)
        a, b = self.scale * math.cos(t), self.scale * math.sin(t)
        utm_e0 = self.tx + a * mine_e0 + b * mine_n0
        utm_n0 = self.ty - b * mine_e0 + a * mine_n0
        return MineGridTransform(
            mine_e0=mine_e0,
            mine_n0=mine_n0,
            utm_e0=utm_e0,
            utm_n0=utm_n0,
            rotation_deg=self.rotation_deg,
            rl_offset=rl_offset,
            scale=self.scale,
        )


def fit_helmert_2d(points: list[ControlPoint] | tuple[ControlPoint, ...]) -> HelmertFit:
    """Fit the four-parameter transform to at least three control points."""
    if len(points) < 3:
        raise ValueError("a 2D Helmert fit needs at least 3 control points")
    x = np.array([p.mine_x for p in points])
    y = np.array([p.mine_y for p in points])
    e = np.array([p.utm_e for p in points])
    n = np.array([p.utm_n for p in points])
    if np.linalg.matrix_rank(np.column_stack([x - x.mean(), y - y.mean()]), tol=1e-6) < 2:
        raise ValueError("control points are collinear: rotation and scale are not determined")
    k = len(points)
    # Work on centred coordinates: UTM northings are ~1e7 m and would swamp the unknowns.
    xm, ym, em, nm = x.mean(), y.mean(), e.mean(), n.mean()
    xc, yc = x - xm, y - ym
    design = np.zeros((2 * k, 2))
    design[:k] = np.column_stack([xc, yc])
    design[k:] = np.column_stack([yc, -xc])
    rhs = np.concatenate([e - em, n - nm])
    solution, *_ = np.linalg.lstsq(design, rhs, rcond=None)
    a, b = float(solution[0]), float(solution[1])
    tx = float(em - a * xm - b * ym)
    ty = float(nm + b * xm - a * ym)
    resid = rhs - design @ solution
    residuals = tuple(
        ControlResidual(p.point_id, float(resid[i]), float(resid[k + i]))
        for i, p in enumerate(points)
    )
    return HelmertFit(
        rotation_deg=math.degrees(math.atan2(b, a)) % 360.0,
        scale=math.hypot(a, b),
        tx=tx,
        ty=ty,
        residuals=residuals,
        n_observations=2 * k,
        centred_spread_m2=float(np.sum(xc * xc + yc * yc)),
    )
