"""Seeded synthetic surface geochemistry and ground magnetics, consistent with the deposit.

Responses are built from the same stock geometry as the drillhole generator (the normalised
radius from the stock axis at its apex level), so soil, rock-chip and magnetic anomalies sit over
the stock: Cu-Au-Mo above the core, an As-Pb-Zn halo further out, Cu depleted over the leached
cap, a magnetic high over the potassic core with a low ring over the phyllic zone. This is a
deliberately simple forward model, not a geochemical dispersion simulation.
"""

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from scipy.interpolate import RegularGridInterpolator

from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.magnetics import forward_induced_tmi
from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.geology import UNIT_CODES, GeologyModel
from porphyry_geomodel.infrastructure.synthetic.surface_config import (
    ElementResponse,
    SurfaceSurveyConfig,
)

Array = NDArray[np.float64]

ELEMENT_COLUMNS = ("cu_ppm", "au_ppb", "mo_ppm", "as_ppm", "pb_ppm", "zn_ppm")
WEATHERING_SURFACE = "LCH"


@dataclass
class SurfaceDataset:
    """Generated surface tables in mine-grid coordinates."""

    soil: pd.DataFrame
    rockchip: pd.DataFrame
    mag: pd.DataFrame


def _response(spec: ElementResponse, r: Array, cap: Array) -> Array:
    """Median concentration at stock radius ``r``; ``cap`` is 1 at the middle of the leached cap."""
    if spec.halo_centre > 0.0:
        anomaly = spec.amplitude * np.exp(-(((r - spec.halo_centre) / spec.width) ** 2))
    else:
        anomaly = spec.amplitude * np.exp(-((r / spec.width) ** 2))
        anomaly = anomaly * (1.0 - spec.cap_depletion * cap)
    return spec.background + anomaly


class SurfaceSurveyGenerator:
    """Generates soil, rock-chip and magnetic data for the Bukit Hijau prospect."""

    def __init__(self, synth: SyntheticConfig, surface: SurfaceSurveyConfig) -> None:
        """Share the deposit geometry with the drillhole generator."""
        self.synth = synth
        self.cfg = surface
        self.geology = GeologyModel(synth)
        self._seed = synth.seed + surface.seed_offset

    def _radius(self, x: Array, y: Array) -> Array:
        return self.geology.radius(x, y, np.full_like(x, self.synth.stock.apex_rl))

    def _cap(self, r: Array) -> Array:
        """1 at the centre of the leached cap, falling to 0 outside (thick cap over the core)."""
        return np.exp(-((r / self.cfg.cu.cap_width) ** 2))

    def _elements(self, r: Array, rng: np.random.Generator, sigma: float, scale: float) -> Array:
        c = self.cfg
        cap = self._cap(r)
        medians = np.column_stack(
            [
                _response(c.cu, r, cap),
                _response(c.au, r, cap),
                _response(c.mo, r, cap),
                _response(c.arsenic, r, cap),
                _response(c.lead, r, cap),
                _response(c.zinc, r, cap),
            ]
        )
        bg = np.array(
            [
                c.cu.background,
                c.au.background,
                c.mo.background,
                c.arsenic.background,
                c.lead.background,
                c.zinc.background,
            ]
        )
        enriched = bg + (medians - bg) * scale
        return enriched * np.exp(rng.normal(0.0, sigma, size=medians.shape))

    def soil(self) -> pd.DataFrame:
        """Regular soil grid with lognormal noise."""
        s, g = self.cfg.soil, self.synth.mine_grid
        rng = np.random.default_rng(self._seed + 1)
        coords = np.arange(-s.half_width, s.half_width + 1e-9, s.spacing)
        gx, gy = np.meshgrid(coords + g.centre_e, coords + g.centre_n, indexing="ij")
        x, y = gx.ravel(), gy.ravel()
        values = self._elements(self._radius(x, y), rng, s.noise_sigma, 1.0)
        z = self.geology.topography(x, y)
        start = date.fromisoformat(self.cfg.survey_date)
        table = pd.DataFrame(
            {
                "sample_id": [f"SS{i + 1:05d}" for i in range(len(x))],
                "sample_type": "SOIL",
                "collected_on": [
                    (start + timedelta(days=int(i // 40))).isoformat() for i in range(len(x))
                ],
                "x_mine": x,
                "y_mine": y,
                "z_rl": z,
            }
        )
        for k, name in enumerate(ELEMENT_COLUMNS):
            table[name] = values[:, k]
        return table

    def rockchip(self) -> pd.DataFrame:
        """Rock-chip samples at random outcrop locations with logged lithology and alteration."""
        r_cfg, g = self.cfg.rock, self.synth.mine_grid
        rng = np.random.default_rng(self._seed + 2)
        n = r_cfg.n_samples
        x = g.centre_e + rng.uniform(-r_cfg.half_width, r_cfg.half_width, n)
        y = g.centre_n + rng.uniform(-r_cfg.half_width, r_cfg.half_width, n)
        r = self._radius(x, y)
        values = self._elements(r, rng, r_cfg.noise_sigma, r_cfg.enrichment)
        z = self.geology.topography(x, y)
        unit = self.geology.unit(x, y, z - 1.0)
        alteration = np.select([r < 0.6, r < 1.3, r < 2.4], ["POT", "PHY", "PRO"], default="UNA")
        start = date.fromisoformat(self.cfg.survey_date) + timedelta(days=60)
        table = pd.DataFrame(
            {
                "sample_id": [f"RC{i + 1:05d}" for i in range(n)],
                "sample_type": "ROCK_CHIP",
                "collected_on": [
                    (start + timedelta(days=int(i // 8))).isoformat() for i in range(n)
                ],
                "x_mine": x,
                "y_mine": y,
                "z_rl": z,
                "lith_code": [UNIT_CODES[int(u)] for u in unit],
                "alteration": alteration,
                "weathering": WEATHERING_SURFACE,
            }
        )
        for k, name in enumerate(ELEMENT_COLUMNS):
            table[name] = values[:, k]
        return table

    def _frame(self) -> MineGridTransform:
        """Mine grid <-> north-up model frame with the same origin (rotation only)."""
        g = self.synth.mine_grid
        return MineGridTransform(
            g.centre_e, g.centre_n, g.centre_e, g.centre_n, g.rotation_deg_to_utm
        )

    def _core(self, e: Array, n: Array) -> Array:
        """Core response (1 at the stock axis) at north-up offsets from the prospect centre."""
        g = self.synth.mine_grid
        x, y = self._frame().from_utm(g.centre_e + e, g.centre_n + n)
        return np.exp(-((self._radius(x, y) / self.cfg.mag.core_width) ** 2))

    def _susceptibility(self, e: Array, n: Array) -> Array:
        """Susceptibility proxy at north-up offsets, in nT at the pole.

        Positive over the magnetite-bearing core, negative over the magnetite-destructive ring,
        positive along the dyke.
        """
        m, g, d = self.cfg.mag, self.synth.mine_grid, self.synth.dyke
        x, y = self._frame().from_utm(g.centre_e + e, g.centre_n + n)
        r = self._radius(x, y)
        strike = np.radians(d.strike_deg)
        nx, ny = np.cos(strike), -np.sin(strike)  # horizontal normal to the dyke strike
        dist = (x - (g.centre_e + d.offset_e)) * nx + (y - (g.centre_n + d.offset_n)) * ny
        return np.asarray(
            m.core_amplitude_nt * self._core(e, n)
            + m.halo_amplitude_nt * np.exp(-(((r - m.halo_centre) / m.halo_width) ** 2))
            + m.dyke_amplitude_nt * np.exp(-((dist / m.dyke_width_m) ** 2)),
            dtype=float,
        )

    def _forward_total_field(self, e: Array, n: Array) -> Array:
        """Induced total-field anomaly (nT) at north-up offsets from the prospect centre.

        The gain makes the core alone, at the pole, peak at ``core_amplitude_nt``; the same gain
        then applies at the configured field direction.
        """
        m = self.cfg.mag
        reach = float(np.hypot(e, n).max()) + 100.0
        axis = np.arange(-reach, reach + m.model_cell_m, m.model_cell_m)
        ee, nn = np.meshgrid(axis, axis[::-1])  # rows run north to south
        pole = forward_induced_tmi(
            m.core_amplitude_nt * self._core(ee, nn), m.model_cell_m, m.source_depth_m, 90.0, 0.0
        )
        gain = m.core_amplitude_nt / float(pole.max())
        field = gain * forward_induced_tmi(
            self._susceptibility(ee, nn),
            m.model_cell_m,
            m.source_depth_m,
            m.inclination_deg,
            m.declination_deg,
        )
        interp = RegularGridInterpolator(
            (axis, axis), field[::-1], bounds_error=False, fill_value=0.0
        )
        return np.asarray(interp(np.column_stack([n, e])), dtype=float)

    def magnetics(self) -> pd.DataFrame:
        """Ground magnetic readings along N-S lines (synthetic residual TMI, nT).

        Forward-modelled induced anomaly at the configured (illustrative) field inclination: a
        dipole at low magnetic latitude. It is not reduced to the pole (unstable here); the
        analytic signal is computed from it downstream.
        """
        m, g = self.cfg.mag, self.synth.mine_grid
        rng = np.random.default_rng(self._seed + 3)
        line_x = np.arange(-m.half_width, m.half_width + 1e-9, m.line_spacing)
        stations = np.arange(-m.half_width, m.half_width + 1e-9, m.station_spacing)
        rows_x, rows_y, line_id, station_id, level = [], [], [], [], []
        for i, lx in enumerate(line_x):
            offset = rng.normal(0.0, m.line_level_sd_nt)
            rows_x.append(np.full(len(stations), lx + g.centre_e))
            rows_y.append(stations + g.centre_n)
            line_id.extend([f"L{i + 1:03d}"] * len(stations))
            station_id.extend([f"L{i + 1:03d}-{j + 1:04d}" for j in range(len(stations))])
            level.append(np.full(len(stations), offset))
        x, y, lvl = np.concatenate(rows_x), np.concatenate(rows_y), np.concatenate(level)
        e, n = self._frame().to_utm(x, y)
        tmi = (
            self._forward_total_field(e - g.centre_e, n - g.centre_n)
            + lvl
            + rng.normal(0.0, m.noise_sd_nt, len(x))
        )
        return pd.DataFrame(
            {
                "line_id": line_id,
                "station_id": station_id,
                "x_mine": x,
                "y_mine": y,
                "z_rl": self.geology.topography(x, y),
                "tmi_nt": tmi,
            }
        )

    def generate(self) -> SurfaceDataset:
        """All three tables."""
        return SurfaceDataset(self.soil(), self.rockchip(), self.magnetics())
