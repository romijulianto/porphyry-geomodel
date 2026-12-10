"""Sample intervals, assay values and lithology logs along the drill traces."""

import itertools
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.drilling import PlannedHole
from porphyry_geomodel.infrastructure.synthetic.geology import (
    UNIT_CODES,
    WEATHERING_CODES,
    GeologyModel,
)
from porphyry_geomodel.infrastructure.synthetic.grade_field import GradeField

Array = NDArray[np.float64]
_SUBPOINTS = (1.0 / 6.0, 0.5, 5.0 / 6.0)


@dataclass(frozen=True)
class SampledHoles:
    """True and reported grades for every drill sample plus the lithology log."""

    samples: pd.DataFrame  # sample_id, hole_id, from_m, to_m, cu_pct, au_ppm, batch_id (floats)
    lithology: pd.DataFrame


def sample_holes(
    cfg: SyntheticConfig,
    holes: list[PlannedHole],
    geology: GeologyModel,
    field: GradeField,
    rng: np.random.Generator,
) -> SampledHoles:
    """Assay every 2 m interval (true grade averaged over three points, nugget, lab error)."""
    length = cfg.drilling.sample_length
    g = cfg.grade
    pts: list[Array] = []
    meta: list[tuple[str, Array]] = []
    for hole in holes:
        n = round(hole.max_depth / length)
        starts = np.arange(n) * length
        depths = (starts[:, None] + length * np.array(_SUBPOINTS)[None, :]).ravel()
        pts.append(hole.trace().positions_at(depths))
        meta.append((hole.hole_id, starts))
    xyz = np.vstack(pts)
    cu_pt, au_pt = field.at_points(xyz[:, 0], xyz[:, 1], xyz[:, 2])
    cu_s = cu_pt.reshape(-1, 3).mean(axis=1)
    au_s = au_pt.reshape(-1, 3).mean(axis=1)
    cu_s = cu_s * np.exp(rng.normal(0, g.nugget_sd, cu_s.shape) - 0.5 * g.nugget_sd**2)
    au_s = au_s * np.exp(rng.normal(0, g.nugget_sd, au_s.shape) - 0.5 * g.nugget_sd**2)
    cu_r = cu_s * np.exp(rng.normal(0, g.lab_sd, cu_s.shape))
    au_r = au_s * np.exp(rng.normal(0, g.lab_sd, au_s.shape))
    hole_ids = np.concatenate([np.full(len(s), h) for h, s in meta])
    from_m = np.concatenate([s for _, s in meta])
    samples = pd.DataFrame(
        {
            "sample_id": [f"S{i + 1:06d}" for i in range(len(from_m))],
            "hole_id": hole_ids,
            "from_m": from_m,
            "to_m": from_m + length,
            "cu_pct": np.clip(cu_r, g.cu_dl, g.cu_max),
            "au_ppm": np.clip(au_r, g.au_dl, g.au_max),
        }
    )
    return SampledHoles(samples=samples, lithology=_log_lithology(cfg, holes, geology))


def _log_lithology(
    cfg: SyntheticConfig, holes: list[PlannedHole], geology: GeologyModel
) -> pd.DataFrame:
    step = cfg.drilling.log_resolution
    rows: list[tuple[str, float, float, str, str]] = []
    for hole in holes:
        n = round(hole.max_depth / step)
        mids = (np.arange(n) + 0.5) * step
        xyz = hole.trace().positions_at(mids)
        unit = geology.unit(xyz[:, 0], xyz[:, 1], xyz[:, 2])
        weath = geology.weathering(xyz[:, 0], xyz[:, 1], xyz[:, 2])
        key = unit.astype(int) * 10 + weath.astype(int)
        change = np.flatnonzero(np.diff(key)) + 1
        bounds = np.r_[0, change, n]
        for a, b in itertools.pairwise(bounds):
            rows.append(
                (
                    hole.hole_id,
                    float(a * step),
                    float(b * step),
                    UNIT_CODES[unit[a]],
                    WEATHERING_CODES[weath[a]],
                )
            )
    return pd.DataFrame(rows, columns=["hole_id", "from_m", "to_m", "lith_code", "weathering"])
