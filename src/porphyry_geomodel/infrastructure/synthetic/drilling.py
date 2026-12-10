"""Drill programme: pad layout, collars, surveyed trajectories."""

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.desurvey import DesurveyedTrace, desurvey
from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.geology import GeologyModel

Array = NDArray[np.float64]


@dataclass(frozen=True)
class PlannedHole:
    """A hole with its collar and the survey stations of its (deviated) path."""

    hole_id: str
    x: float
    y: float
    z: float
    max_depth: float
    drilled_on: date
    survey_depths: Array
    survey_azimuths: Array
    survey_dips: Array
    hole_type: str = "DD"
    precollar_m: float = 0.0
    plan_azimuth: float = 0.0
    plan_dip: float = -60.0

    def trace(self) -> DesurveyedTrace:
        """Desurveyed path used for every downstream calculation."""
        return desurvey(
            (self.x, self.y, self.z), self.survey_depths, self.survey_azimuths, self.survey_dips
        )


def _pads(
    cfg: SyntheticConfig, geology: GeologyModel, rng: np.random.Generator
) -> list[tuple[float, float, float]]:
    """Jittered pad grid inside an NW-elongated ellipse, sorted by distance from the core."""
    d = cfg.drilling
    az = np.radians(cfg.stock.azimuth_deg)
    major = np.array([np.sin(az), np.cos(az)])
    minor = np.array([np.cos(az), -np.sin(az)])
    n = int(max(d.ellipse_major, d.ellipse_minor) / d.pad_spacing) + 2
    pads: list[tuple[float, float, float]] = []
    for i in range(-n, n + 1):
        for j in range(-n, n + 1):
            p = i * d.pad_spacing * major + j * d.pad_spacing * minor
            p = p + rng.uniform(-0.13, 0.13, size=2) * d.pad_spacing
            r = float(np.hypot(p @ major / d.ellipse_major, p @ minor / d.ellipse_minor))
            if r <= 1.0:
                pads.append((cfg.mine_grid.centre_e + p[0], cfg.mine_grid.centre_n + p[1], r))
    pads.sort(key=lambda t: (t[2], t[0], t[1]))
    return pads


def plan_holes(cfg: SyntheticConfig, geology: GeologyModel) -> list[PlannedHole]:
    """Plan ``n_holes`` diamond holes: two per inner pad, one per outer pad, varied azimuths."""
    d = cfg.drilling
    rng = np.random.default_rng(cfg.seed + 1)
    extra = np.random.default_rng(cfg.seed + 7)  # collar GPS scatter and RC pre-collars
    pads = _pads(cfg, geology, rng)
    start = date.fromisoformat(d.start_date)
    holes: list[PlannedHole] = []
    for px, py, r in pads:
        per_pad = 2 if r < 0.75 else 1
        bearing_to_core = float(
            np.degrees(np.arctan2(cfg.mine_grid.centre_e - px, cfg.mine_grid.centre_n - py))
        )
        for k in range(per_pad):
            if len(holes) >= d.n_holes:
                break
            if k == 0:
                azimuth = bearing_to_core + rng.normal(0.0, 25.0)
                x, y = px, py
            else:
                azimuth = rng.uniform(0.0, 360.0)
                off = rng.uniform(4.0, 8.0)
                x, y = (
                    px + off * np.sin(np.radians(azimuth + 90)),
                    py + off * np.cos(np.radians(azimuth + 90)),
                )
            dip = -rng.uniform(d.dip_min, d.dip_max)
            length = d.depth_min + (d.depth_max - d.depth_min) * np.exp(-((r / 0.8) ** 2))
            length = float(np.clip(length + rng.normal(0.0, 40.0), d.depth_min, d.depth_max))
            max_depth = float(2 * round(length / 2.0))
            depths = np.arange(0.0, max_depth + 1e-9, d.survey_interval)
            az_walk = np.cumsum(rng.normal(0.0, d.azimuth_step_sd, len(depths)))
            az_walk -= az_walk[0]
            az_drift = rng.normal(0.0, 0.15) * np.arange(len(depths))
            dip_walk = np.cumsum(rng.normal(0.0, d.dip_step_sd, len(depths)))
            dip_walk -= dip_walk[0]
            flatten = d.dip_flatten_per_station * np.arange(len(depths))
            azimuths = (azimuth + az_walk + az_drift) % 360.0
            dips = np.clip(dip + dip_walk + flatten, -89.0, -30.0)
            z = float(geology.topography(np.array([x]), np.array([y]))[0])
            z += float(np.clip(extra.normal(0.0, d.collar_gps_sd), -2.5, 2.5))  # DGPS scatter
            is_rc = bool(extra.random() < d.rc_fraction)
            precollar = (
                float(2 * round(extra.uniform(d.rc_precollar_min, d.rc_precollar_max) / 2.0))
                if is_rc
                else 0.0
            )
            hid = f"BH{len(holes) + 1:03d}"
            holes.append(
                PlannedHole(
                    hole_id=hid,
                    x=round(float(x), 2),
                    y=round(float(y), 2),
                    z=round(z, 2),
                    max_depth=max_depth,
                    drilled_on=start + timedelta(days=7 * len(holes)),
                    survey_depths=depths,
                    survey_azimuths=np.round(azimuths, 2),
                    survey_dips=np.round(dips, 2),
                    hole_type="RCD" if is_rc else "DD",
                    precollar_m=precollar,
                    plan_azimuth=round(float(azimuth % 360.0), 1),
                    plan_dip=round(float(dip), 1),
                )
            )
    if len(holes) < d.n_holes:
        raise ValueError(
            f"pad layout gives only {len(holes)} holes for n_holes={d.n_holes}; "
            "increase the drilling ellipse or reduce pad_spacing"
        )
    return holes
