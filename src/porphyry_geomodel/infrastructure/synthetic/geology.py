"""Deterministic geometry of the synthetic deposit: topography, units, weathering, alteration.

Units: andesite lava (AND) and volcaniclastics (VCL) as host, the early diorite porphyry stock
(POR), a late low-grade porphyry phase (PO2) that cuts it, a hydrothermal breccia pipe (BRX) at the
stock margin and a late barren dyke (DYK). One post-mineral normal fault drops its hanging wall and
displaces the host contact and the dyke. Weathering is controlled by a paleo-water table that is
flatter than the topography.
"""

from statistics import NormalDist

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig

Array = NDArray[np.float64]

UNIT_CODES = ("AND", "VCL", "POR", "DYK", "PO2", "BRX")  # lava, volcaniclastic, early porphyry, ...
WEATHERING_CODES = ("LCH", "OXD", "SUP", "HYP")  # leached, oxide, supergene, hypogene
ALTERATION_CODES = ("POT", "PHY", "ARG", "PRO", "UNA")  # potassic, phyllic, argillic, ...
AND, VCL, POR, DYK, PO2, BRX = 0, 1, 2, 3, 4, 5
LCH, OXD, SUP, HYP = 0, 1, 2, 3
POT, PHY, ARG, PRO, UNA = 0, 1, 2, 3, 4
INTRUSIVE_UNITS = (POR, PO2, BRX)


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
        self._patch_phase = np.random.default_rng(cfg.seed + 102).uniform(0, 2 * np.pi, size=(3, 2))
        f = cfg.fault
        dip_dir = _unit_h(
            cfg.stock.azimuth_deg + 90.0
        )  # the fault dips toward the stock's minor axis
        sd = np.sin(np.radians(f.dip_deg))
        self._fault_normal = (
            sd * dip_dir[0],
            sd * dip_dir[1],
            float(np.cos(np.radians(f.dip_deg))),
        )
        self._fault_point = (
            self.cx + f.distance_m * dip_dir[0],
            self.cy + f.distance_m * dip_dir[1],
            cfg.host.contact_rl,
        )
        t = cfg.weathering
        # amplitude threshold so that ``supergene_presence`` of the mineralised area has a blanket
        self._patch_threshold = NormalDist(0.0, 0.41).inv_cdf(1.0 - t.supergene_presence)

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

    def _fault_hanging(self, x: Array, y: Array, z: Array) -> NDArray[np.bool_]:
        """True in the hanging wall of the fault (the block that dropped)."""
        if not self.cfg.fault.enabled:
            return np.zeros(np.broadcast(x, y, z).shape, dtype=bool)
        n, p = self._fault_normal, self._fault_point
        return bool_array(n[0] * (x - p[0]) + n[1] * (y - p[1]) + n[2] * (z - p[2]) > 0.0)

    def fault_distance(self, x: Array, y: Array, z: Array) -> Array:
        """Signed perpendicular distance to the fault plane (positive in the hanging wall)."""
        n, p = self._fault_normal, self._fault_point
        return n[0] * (x - p[0]) + n[1] * (y - p[1]) + n[2] * (z - p[2])

    def stratigraphic_z(self, x: Array, y: Array, z: Array) -> Array:
        """Elevation of a point in unfaulted stratigraphic position (hanging wall lifted back)."""
        return z + self.cfg.fault.throw_m * self._fault_hanging(x, y, z)

    def in_dyke(self, x: Array, y: Array, z: Array) -> NDArray[np.bool_]:
        """True inside the planar late dyke (thickness varies along strike); the fault offsets it."""
        d = self.cfg.dyke
        ze = self.stratigraphic_z(x, y, z)
        px, py = x - (self.cx + d.offset_e), y - (self.cy + d.offset_n)
        n = self._dyke_normal
        dist = n[0] * px + n[1] * py + n[2] * (ze - self.cfg.host.contact_rl)
        along = px * self._dyke_strike[0] + py * self._dyke_strike[1]
        frac = np.clip((along + 600.0) / 1200.0, 0.0, 1.0)
        half = 0.5 * (d.thickness_min + (d.thickness_max - d.thickness_min) * frac)
        return np.abs(dist) <= half

    def in_late_phase(self, x: Array, y: Array, z: Array) -> NDArray[np.bool_]:
        """True inside the late low-grade phase (it only exists inside the main stock)."""
        p = self.cfg.late_phase
        u, v = self._stock_uv(x, y, z)
        return (
            self.in_stock(x, y, z)
            & (z <= p.apex_rl)
            & (((u - p.centre_u) / p.a) ** 2 + ((v - p.centre_v) / p.b) ** 2 <= 1.0)
        )

    def in_breccia(self, x: Array, y: Array, z: Array) -> NDArray[np.bool_]:
        """True inside the tapering breccia pipe (limited to the stock)."""
        b = self.cfg.breccia
        u, v = self._stock_uv(x, y, z)
        frac = np.clip((b.top_rl - z) / (b.top_rl - b.base_rl), 0.0, 1.0)
        radius = b.radius * (1.0 - b.taper * frac)
        inside = (u - b.centre_u) ** 2 + (v - b.centre_v) ** 2 <= radius**2
        return inside & (z <= b.top_rl) & (z >= b.base_rl) & self.in_stock(x, y, z)

    def unit(self, x: Array, y: Array, z: Array) -> NDArray[np.int8]:
        """Rock unit code. Order of precedence: dyke, breccia, late phase, stock, host."""
        h = self.cfg.host
        slope = np.tan(np.radians(h.dip_deg))
        contact = h.contact_rl - slope * (
            (x - self.cx) * self._contact_dd[0] + (y - self.cy) * self._contact_dd[1]
        )
        ze = self.stratigraphic_z(x, y, z)
        out = np.where(ze > contact, VCL, AND).astype(np.int8)
        out = np.where(self.in_stock(x, y, z), np.int8(POR), out)
        out = np.where(self.in_late_phase(x, y, z), np.int8(PO2), out)
        out = np.where(self.in_breccia(x, y, z), np.int8(BRX), out)
        return np.where(self.in_dyke(x, y, z), np.int8(DYK), out).astype(np.int8)

    def stock_contact_distance(self, x: Array, y: Array, z: Array) -> Array:
        """Approximate signed distance (m) to the early-stock contact: positive inside the stock.

        Uses the normalised elliptical coordinate ``q`` of the stock outline (1 at the wall) and its
        gradient, and the depth below the apex for the top of the stock. It is exact for a circle
        and good to about 15 % for the elongated outline: sufficient to place the grade step.
        """
        s = self.cfg.stock
        depth = s.apex_rl - z
        grow = 1.0 - np.exp(-np.maximum(depth, 0.0) / s.growth_depth)
        a = s.a_min + (s.a_max - s.a_min) * grow
        b = s.b_min + (s.b_max - s.b_min) * grow
        u, v = self._stock_uv(x, y, z)
        q = np.sqrt((u / a) ** 2 + (v / b) ** 2)
        grad = np.sqrt((u / a**2) ** 2 + (v / b**2) ** 2) / np.maximum(q, 1e-9)
        lateral = np.where(q > 0.05, (1.0 - q) / np.maximum(grad, 1e-9), np.minimum(a, b))
        return np.minimum(lateral, depth)

    def core_factor(self, x: Array, y: Array, z: Array) -> Array:
        """0..1 intensity of the porphyry system at a point; drives weathering thickness."""
        return np.exp(-((self.radius(x, y, z) / 1.3) ** 2))

    def depth_below_surface(self, x: Array, y: Array, z: Array) -> Array:
        """Vertical depth below topography."""
        return self.topography(x, y) - z

    def water_table(self, x: Array, y: Array) -> Array:
        """Paleo-water-table elevation: follows only a fraction of the topographic relief."""
        w, t = self.cfg.weathering, self.cfg.topography
        return (
            t.mean_rl
            - w.water_table_drop_m
            + w.water_table_flatness * (self.topography(x, y) - t.mean_rl)
        )

    def _patchiness(self, x: Array, y: Array) -> Array:
        """0..1 presence of the supergene blanket (smooth, 0 where it is absent)."""
        k = 2 * np.pi / self.cfg.weathering.patch_wavelength
        angles = (0.0, 2.1, 4.2)
        s = np.zeros(np.broadcast(x, y).shape)
        for i, a in enumerate(angles):
            kx, ky = np.cos(a), np.sin(a)
            s = s + np.sin(k * (kx * x + ky * y) + self._patch_phase[i, 0])
        patch = s / 3.0
        return np.clip((patch - self._patch_threshold) / 0.5, 0.0, 1.0)

    def weathering_bases(self, x: Array, y: Array, z: Array) -> tuple[Array, Array, Array]:
        """Depths below ground (m) of the base of the leached, oxide and supergene zones."""
        w = self.cfg.weathering
        g = self.core_factor(x, y, z)
        d_wt = (self.topography(x, y) - self.water_table(x, y)) * (0.6 + 0.4 * g)
        oxide = np.clip(d_wt, 0.0, w.profile_max_m)
        leach = np.minimum(np.clip(d_wt - w.oxide_thickness, 0.0, w.leach_max_m), oxide)
        stripped = np.clip(d_wt / 20.0, 0.0, 1.0)  # valleys: the blanket was eroded away
        blanket = w.supergene_max_m * self._patchiness(x, y) * (0.35 + 0.65 * g) * stripped
        return leach, oxide, oxide + blanket

    def weathering(self, x: Array, y: Array, z: Array) -> NDArray[np.int8]:
        """Weathering zone: leached, oxide, supergene (thin, patchy), hypogene."""
        d = self.depth_below_surface(x, y, z)
        leach, oxide, sup = self.weathering_bases(x, y, z)
        out = np.full(d.shape, HYP, dtype=np.int8)
        out[d < sup] = SUP
        out[d < oxide] = OXD
        out[d < leach] = LCH
        return out

    def alteration(self, x: Array, y: Array, z: Array) -> NDArray[np.int8]:
        """Alteration zoning: potassic core, phyllic shell, argillic fringe and cap, propylitic halo.

        Zones telescope upward: close to the ground the effective radius grows, so a potassic core
        at depth is overprinted by phyllic and argillic alteration near surface.
        """
        d = np.maximum(self.depth_below_surface(x, y, z), 0.0)
        r = self.radius(x, y, z) + 0.45 * np.exp(-d / 90.0)
        out = np.full(r.shape, UNA, dtype=np.int8)
        out[r < 1.9] = PRO
        out[r < 1.2] = ARG
        out[r < 0.9] = PHY
        out[r < 0.5] = POT
        return out


def bool_array(a: object) -> NDArray[np.bool_]:
    """Typed boolean ndarray."""
    return np.asarray(a, dtype=bool)
