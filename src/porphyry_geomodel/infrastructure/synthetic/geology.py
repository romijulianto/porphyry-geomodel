"""Deterministic geometry of the synthetic deposit: topography, units, weathering, distances."""

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig

Array = NDArray[np.float64]

UNIT_CODES = ("AND", "VCL", "POR", "DYK")  # andesite lava, volcaniclastic, porphyry, dyke
WEATHERING_CODES = ("LCH", "OXD", "SUP", "HYP")  # leached, oxide, supergene, hypogene
AND, VCL, POR, DYK = 0, 1, 2, 3
LCH, OXD, SUP, HYP = 0, 1, 2, 3


def _unit_h(azimuth_deg: float) -> tuple[float, float]:
    a = np.radians(azimuth_deg)
    return float(np.sin(a)), float(np.cos(a))


class GeologyModel:
    """Vectorised geology in mine-grid coordinates (x east, y north, z = RL)."""

    def __init__(self, cfg: SyntheticConfig) -> None:
        self.cfg = cfg
        self.cx = cfg.mine_grid.centre_e
        self.cy = cfg.mine_grid.centre_n
        self._major = _unit_h(cfg.stock.azimuth_deg)
        self._minor = _unit_h(cfg.stock.azimuth_deg + 90.0)
        self._drift = _unit_h(cfg.stock.drift_azimuth_deg)
        self._contact_dd = _unit_h(cfg.host.dip_azimuth_deg)
        dyke = cfg.dyke
        dd = _unit_h(dyke.strike_deg + 90.0)  # dip direction is 90 degrees clockwise of strike
        self._dyke_strike = _unit_h(dyke.strike_deg)
        self._dyke_normal = (
            np.sin(np.radians(dyke.dip_deg)) * dd[0],
            np.sin(np.radians(dyke.dip_deg)) * dd[1],
            np.cos(np.radians(dyke.dip_deg)),
        )
        self._phase = np.random.default_rng(cfg.seed + 101).uniform(0, 2 * np.pi, size=4)

    def topography(self, x: Array, y: Array) -> Array:
        """Smooth synthetic topography (RL) with a gentle regional slope."""
        t = self.cfg.topography
        u, v = x - self.cx, y - self.cy
        k = 2 * np.pi / t.wavelength
        undulation = np.sin(k * u + self._phase[0]) * np.cos(
            k * 0.8 * v + self._phase[1]
        ) + 0.5 * np.sin(k * 1.7 * (u + v) / 1.414 + self._phase[2])
        return t.mean_rl + t.slope_e * u + t.slope_n * v + t.amplitude * undulation / 1.5

    def _axis_offset(self, z: Array) -> tuple[Array, Array]:
        depth = np.maximum(self.cfg.stock.apex_rl - z, 0.0)
        d = self.cfg.stock.drift_per_m * depth
        return d * self._drift[0], d * self._drift[1]

    def _stock_uv(self, x: Array, y: Array, z: Array) -> tuple[Array, Array]:
        ox, oy = self._axis_offset(z)
        dx, dy = x - self.cx - ox, y - self.cy - oy
        u = dx * self._major[0] + dy * self._major[1]
        v = dx * self._minor[0] + dy * self._minor[1]
        return u, v

    def radius(self, x: Array, y: Array, z: Array) -> Array:
        """Normalised elliptical distance from the stock axis (potassic core = 0)."""
        g = self.cfg.grade
        u, v = self._stock_uv(x, y, z)
        return np.sqrt((u / g.r_ref_major) ** 2 + (v / g.r_ref_minor) ** 2)

    def in_stock(self, x: Array, y: Array, z: Array) -> NDArray[np.bool_]:
        """True inside the diorite porphyry stock."""
        s = self.cfg.stock
        depth = s.apex_rl - z
        grow = 1.0 - np.exp(-np.maximum(depth, 0.0) / s.growth_depth)
        a = s.a_min + (s.a_max - s.a_min) * grow
        b = s.b_min + (s.b_max - s.b_min) * grow
        u, v = self._stock_uv(x, y, z)
        return (depth >= 0.0) & ((u / a) ** 2 + (v / b) ** 2 <= 1.0)

    def in_dyke(self, x: Array, y: Array, z: Array) -> NDArray[np.bool_]:
        """True inside the planar late dyke (thickness varies along strike)."""
        d = self.cfg.dyke
        px, py = x - (self.cx + d.offset_e), y - (self.cy + d.offset_n)
        n = self._dyke_normal
        dist = n[0] * px + n[1] * py + n[2] * (z - self.cfg.host.contact_rl)
        along = px * self._dyke_strike[0] + py * self._dyke_strike[1]
        frac = np.clip((along + 600.0) / 1200.0, 0.0, 1.0)
        half = 0.5 * (d.thickness_min + (d.thickness_max - d.thickness_min) * frac)
        return np.abs(dist) <= half

    def unit(self, x: Array, y: Array, z: Array) -> NDArray[np.int8]:
        """Rock unit code: dyke over stock over host (upper volcaniclastic / lower andesite)."""
        h = self.cfg.host
        slope = np.tan(np.radians(h.dip_deg))
        contact = h.contact_rl - slope * (
            (x - self.cx) * self._contact_dd[0] + (y - self.cy) * self._contact_dd[1]
        )
        out = np.where(z > contact, VCL, AND).astype(np.int8)
        out = np.where(self.in_stock(x, y, z), np.int8(POR), out)
        return np.where(self.in_dyke(x, y, z), np.int8(DYK), out).astype(np.int8)

    def core_factor(self, x: Array, y: Array, z: Array) -> Array:
        """0..1 intensity of the porphyry system at a point; drives weathering thickness."""
        return np.exp(-((self.radius(x, y, z) / 1.3) ** 2))

    def depth_below_surface(self, x: Array, y: Array, z: Array) -> Array:
        """Vertical depth below topography."""
        return self.topography(x, y) - z

    def weathering(self, x: Array, y: Array, z: Array) -> NDArray[np.int8]:
        """Weathering zone parallel to topography: leached, oxide, supergene, hypogene."""
        w = self.cfg.weathering
        g = self.core_factor(x, y, z)
        d = self.depth_below_surface(x, y, z)
        leach = w.leach_base_min + (w.leach_base_max - w.leach_base_min) * g
        oxide = leach + w.oxide_thickness
        sup = (
            oxide
            + w.supergene_thickness_min
            + (w.supergene_thickness_max - w.supergene_thickness_min) * g
        )
        out = np.full(d.shape, HYP, dtype=np.int8)
        out[d < sup] = SUP
        out[d < oxide] = OXD
        out[d < leach] = LCH
        return out
