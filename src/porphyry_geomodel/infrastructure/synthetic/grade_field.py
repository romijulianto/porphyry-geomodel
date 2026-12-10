"""True grade field: deterministic trend x zone multiplier x correlated lognormal residual."""

import gstools as gs
import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.geology import (
    BRX,
    DYK,
    LCH,
    OXD,
    PO2,
    SUP,
    GeologyModel,
)

Array = NDArray[np.float64]


def hash_normal(x: Array, y: Array, z: Array, seed: int) -> Array:
    """Deterministic, position-keyed standard-normal noise (the same point gives the same value).

    Used for the erratic small-scale Cu variability of leached rock, which has no spatial
    structure at the scale of a sample. A hash of the coordinates keeps point and grid evaluation
    consistent without a third random field.
    """
    phase = (
        x * 12.9898 + y * 78.233 + z * 37.719 + seed * 0.618
    )  # classic fract(sin()) hash; the 1e-9 clamp keeps the normal quantile finite
    u = np.mod(np.sin(phase) * 43758.5453, 1.0)
    u = np.clip(u, 1e-9, 1.0 - 1e-9)
    return np.asarray(_norm_ppf(u), dtype=float)


def _norm_ppf(u: Array) -> Array:
    from scipy.special import ndtri

    return np.asarray(ndtri(u), dtype=float)


class GradeField:
    """Evaluates the seeded true Cu (%) and Au (g/t) field anywhere in the model volume."""

    def __init__(self, cfg: SyntheticConfig, geology: GeologyModel) -> None:
        self.cfg = cfg
        self.geology = geology
        g = cfg.grade
        angle = np.radians(90.0 - cfg.stock.azimuth_deg)  # math angle of the stock's major axis
        model = gs.Spherical(
            dim=3,
            var=1.0,
            len_scale=[g.range_major, g.range_minor, g.range_vertical],
            angles=[float(angle), 0.0, 0.0],
        )
        self._srf = gs.SRF(model, mode_no=g.mode_no)
        self._seeds = (cfg.seed + 11, cfg.seed + 12)

    def _residuals(self, x: Array, y: Array, z: Array, structured: bool) -> tuple[Array, Array]:
        mesh = "structured" if structured else "unstructured"
        r1 = np.asarray(self._srf((x, y, z), mesh_type=mesh, seed=self._seeds[0]))
        r2 = np.asarray(self._srf((x, y, z), mesh_type=mesh, seed=self._seeds[1]))
        return r1, r2

    def contact_factor(self, s: Array, step: float) -> Array:
        """Grade multiplier across the early-stock contact: 1 inside, ``step`` right outside it,
        then a gradational halo that decays over ``halo_length_m``. The step is a short ramp."""
        g = self.cfg.grade
        inside = 1.0 / (1.0 + np.exp(-s / max(g.contact_transition_m / 4.0, 1e-6)))
        halo = step * np.exp(-np.maximum(-s, 0.0) / g.halo_length_m)
        return inside + (1.0 - inside) * halo

    def _rho(self, zone: Array) -> Array:
        w = self.cfg.weathering
        rho = np.full(zone.shape, w.rho_hypogene)
        rho = np.where(zone == SUP, w.rho_supergene, rho)
        rho = np.where(zone == OXD, w.rho_oxide, rho)
        return np.where(zone == LCH, w.rho_leached, rho)

    def _grades(self, x: Array, y: Array, z: Array, r1: Array, r2: Array) -> tuple[Array, Array]:
        g, w = self.cfg.grade, self.cfg.weathering
        geo = self.geology
        r = geo.radius(x, y, z)
        d = geo.depth_below_surface(x, y, z)
        depth_factor = (0.7 + 0.3 * np.minimum(np.maximum(d, 0.0) / 150.0, 1.0)) * np.exp(
            -np.maximum(d - 350.0, 0.0) / 500.0
        )
        sdist = geo.stock_contact_distance(x, y, z)
        unit = geo.unit(x, y, z)
        phase_cu = np.select(
            [unit == PO2, unit == BRX],
            [self.cfg.late_phase.cu_factor, self.cfg.breccia.cu_factor],
            1.0,
        )
        phase_au = np.select(
            [unit == PO2, unit == BRX],
            [self.cfg.late_phase.au_factor, self.cfg.breccia.au_factor],
            1.0,
        )
        cu = g.cu_background + (
            (g.cu_peak - g.cu_background)
            * np.exp(-((r / g.cu_core_radius) ** 2))
            * depth_factor
            * self.contact_factor(sdist, g.contact_step_cu)
            * phase_cu
        )
        au = g.au_background + (
            (g.au_peak - g.au_background)
            * np.exp(-((r / g.au_core_radius) ** 2))
            * depth_factor
            * self.contact_factor(sdist, g.contact_step_au)
            * phase_au
        )
        zone = geo.weathering(x, y, z)
        core = geo.core_factor(x, y, z)
        sup_factor = w.supergene_cu_min + (w.supergene_cu_max - w.supergene_cu_min) * core
        cu_mult = np.ones_like(cu)
        cu_mult[zone == LCH] = w.leached_cu_factor
        cu_mult[zone == OXD] = w.oxide_cu_factor
        cu_mult = np.where(zone == SUP, sup_factor, cu_mult)
        au_mult = np.where((zone == LCH) | (zone == OXD), w.leached_au_factor, 1.0)
        # Cu-Au coupling falls from hypogene to leached rock: Au gets a zone-dependent share of the
        # independent field; where Cu is mobile (LCH, OXD) it also carries erratic extra scatter.
        rho = self._rho(zone)
        r_cu = r1
        r_au = rho * r1 + np.sqrt(1.0 - rho**2) * r2
        extra = (
            np.select([zone == LCH, zone == OXD, zone == SUP], [1.0, 0.7, 0.5], 0.0)
            * w.leached_cu_sigma
        )
        noise = hash_normal(x, y, z, self.cfg.seed)
        cu = (
            cu
            * cu_mult
            * np.exp(g.sigma_cu * r_cu + extra * noise - 0.5 * (g.sigma_cu**2 + extra**2))
        )
        au = au * au_mult * np.exp(g.sigma_au * r_au - 0.5 * g.sigma_au**2)
        dyke = unit == DYK
        cu = np.where(dyke, g.dyke_cu * np.exp(g.sigma_cu * r_cu - 0.5 * g.sigma_cu**2), cu)
        au = np.where(dyke, g.dyke_au * np.exp(g.sigma_au * r_au - 0.5 * g.sigma_au**2), au)
        return np.minimum(cu, g.cu_max), np.minimum(au, g.au_max)

    def at_points(self, x: Array, y: Array, z: Array) -> tuple[Array, Array]:
        """Point-support true Cu and Au at scattered locations."""
        r_cu, r_au = self._residuals(x, y, z, structured=False)
        return self._grades(x, y, z, r_cu, r_au)

    def on_grid(self, xs: Array, ys: Array, zs: Array) -> tuple[Array, Array]:
        """Point-support true Cu and Au on a regular grid, array shape ``(nx, ny, nz)``."""
        r_cu, r_au = self._residuals(xs, ys, zs, structured=True)
        gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
        return self._grades(gx, gy, gz, r_cu, r_au)
