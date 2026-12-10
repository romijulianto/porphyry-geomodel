"""Sample intervals, assay values and geotechnical records along the drill traces.

Every 2 m interval of a hole is a potential sample. Core loss in the leached cap leaves some
intervals unsampled (``NS``): the interval stays in the table with empty values, so interval
integrity holds and nothing is interpolated. The generator also produces the per-run core recovery
and RQD, measured density, sequential copper (oxide and supergene only), Mo and S.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.drilling import PlannedHole
from porphyry_geomodel.infrastructure.synthetic.geology import (
    INTRUSIVE_UNITS,
    LCH,
    OXD,
    SUP,
    WEATHERING_CODES,
    GeologyModel,
)
from porphyry_geomodel.infrastructure.synthetic.grade_field import GradeField

Array = NDArray[np.float64]
_SUBPOINTS = (1.0 / 6.0, 0.5, 5.0 / 6.0)
ASSAYED, NOT_SAMPLED = "ASSAYED", "NS"
_RECOVERY_COLUMNS = ["hole_id", "from_m", "to_m", "recovery_pct", "rqd_pct"]


@dataclass(frozen=True)
class SampledHoles:
    """Sample table (one row per interval, including unsampled ones) and geotechnical tables."""

    samples: pd.DataFrame
    recovery: pd.DataFrame
    density: pd.DataFrame


def _runs(cfg: SyntheticConfig, hole: PlannedHole) -> tuple[Array, Array]:
    """Core run limits (from, to) below the RC pre-collar; empty for a fully RC-drilled hole."""
    length = cfg.drilling.run_length
    n = int(np.ceil((hole.max_depth - hole.precollar_m) / length))
    start = hole.precollar_m + np.arange(max(n, 0)) * length
    return start, np.minimum(start + length, hole.max_depth)


def _core_recovery(
    cfg: SyntheticConfig, hole: PlannedHole, geology: GeologyModel, rng: np.random.Generator
) -> pd.DataFrame:
    """Recovery and RQD per run: poor in the leached cap and in the fault zone, high in fresh rock."""
    c = cfg.core
    start, end = _runs(cfg, hole)
    if not len(start):
        return pd.DataFrame(columns=_RECOVERY_COLUMNS)
    xyz = hole.trace().positions_at(0.5 * (start + end))
    x, y, z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
    zone = geology.weathering(x, y, z)
    pick = [zone == LCH, zone == OXD, zone == SUP]
    mean = np.select(pick, [c.recovery_leached_mean, 82.0, 91.0], c.recovery_fresh_mean)
    sd = np.select(pick, [c.recovery_leached_sd, 14.0, 7.0], 2.5)
    rec = np.clip(rng.normal(mean, sd), 0.0, 100.0)
    rqd_mean = np.select(pick, [c.rqd_leached_mean, 55.0, 70.0], c.rqd_fresh_mean)
    rqd = np.clip(rng.normal(rqd_mean, 12.0), 0.0, 100.0)
    fault = np.abs(geology.fault_distance(x, y, z)) < 8.0
    rec = np.where(fault, np.minimum(rec, rng.uniform(40.0, 70.0, rec.shape)), rec)
    rqd = np.where(fault, np.minimum(rqd, rng.uniform(0.0, 25.0, rqd.shape)), rqd)
    rqd = np.minimum(rqd, rec)  # RQD cannot exceed what was recovered
    return pd.DataFrame(
        {"hole_id": hole.hole_id, "from_m": start, "to_m": end, "recovery_pct": rec, "rqd_pct": rqd}
    )


def _density(
    cfg: SyntheticConfig,
    hole: PlannedHole,
    geology: GeologyModel,
    recovery: pd.DataFrame,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Archimedes density of one core piece per ``density_spacing_m``.

    A piece from a porous weathering zone (``core.porous_zones``: leached and oxidised rock) is
    wax-coated before it is weighed; the choice follows the rock, never the measured value.
    """
    c = cfg.core
    cols = ["hole_id", "from_m", "to_m", "density_t_m3", "method"]
    depths = np.arange(
        hole.precollar_m + 1.2, hole.max_depth - 0.2, cfg.drilling.density_spacing_m, dtype=float
    )
    if recovery.empty or not len(depths):
        return pd.DataFrame(columns=cols)
    xyz = hole.trace().positions_at(depths)
    x, y, z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
    zone = geology.weathering(x, y, z)
    unit = geology.unit(x, y, z)
    base = np.select(
        [zone == LCH, zone == OXD, zone == SUP],
        [c.density_leached, c.density_oxide, c.density_supergene],
        c.density_fresh,
    )
    base = base + np.where(np.isin(unit, INTRUSIVE_UNITS), c.density_porphyry_delta, 0.0)
    dens = np.round(rng.normal(base, c.density_sd), 2)
    porous = np.isin(zone, [WEATHERING_CODES.index(w) for w in c.porous_zones])
    # a piece can only be cut where core exists: skip runs with almost no recovery
    run_rec = np.interp(depths, recovery["from_m"], recovery["recovery_pct"])
    keep = run_rec >= c.unsampled_below_pct
    return pd.DataFrame(
        {
            "hole_id": hole.hole_id,
            "from_m": np.round(depths[keep], 2),
            "to_m": np.round(depths[keep] + 0.15, 2),
            "density_t_m3": dens[keep],
            "method": np.where(porous[keep], "ARCH-WAX", "ARCH"),
        }
    )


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
    recoveries: list[pd.DataFrame] = []
    densities: list[pd.DataFrame] = []
    for hole in holes:
        n = round(hole.max_depth / length)
        starts = np.arange(n) * length
        depths = (starts[:, None] + length * np.array(_SUBPOINTS)[None, :]).ravel()
        pts.append(hole.trace().positions_at(depths))
        meta.append((hole.hole_id, starts))
        rec = _core_recovery(cfg, hole, geology, rng)
        recoveries.append(rec)
        densities.append(_density(cfg, hole, geology, rec, rng))
    xyz = np.vstack(pts)
    cu_pt, au_pt = field.at_points(xyz[:, 0], xyz[:, 1], xyz[:, 2])
    cu_s = cu_pt.reshape(-1, 3).mean(axis=1)
    au_s = au_pt.reshape(-1, 3).mean(axis=1)
    cu_s = cu_s * np.exp(rng.normal(0, g.nugget_sd, cu_s.shape) - 0.5 * g.nugget_sd**2)
    au_s = au_s * np.exp(rng.normal(0, g.nugget_sd, au_s.shape) - 0.5 * g.nugget_sd**2)
    cu_r = cu_s * np.exp(rng.normal(0, g.lab_sd, cu_s.shape))
    au_r = au_s * np.exp(rng.normal(0, g.lab_sd, au_s.shape))
    mid = xyz.reshape(-1, 3, 3)[:, 1, :]
    zone = geology.weathering(mid[:, 0], mid[:, 1], mid[:, 2])
    cu_t = np.clip(cu_r, g.cu_dl, g.cu_max)
    cu_as, cu_cn = _sequential_cu(cu_t, zone, rng)

    hole_ids = np.concatenate([np.full(len(s), h) for h, s in meta])
    from_m = np.concatenate([s for _, s in meta])
    to_m = from_m + length
    recovery = pd.concat(recoveries, ignore_index=True)
    status = np.where(
        _unsampled(cfg, hole_ids, from_m, to_m, recovery), NOT_SAMPLED, ASSAYED
    ).astype(object)
    samples = pd.DataFrame(
        {
            "hole_id": hole_ids,
            "from_m": from_m,
            "to_m": to_m,
            "sample_status": status,
            "cu_pct": cu_t,
            "au_ppm": np.clip(au_r, g.au_dl, g.au_max),
            "mo_ppm": _molybdenum(cfg, geology, mid, rng),
            "s_pct": _sulphur(cfg, geology, mid, zone, rng),
            "cu_as_pct": cu_as,
            "cu_cn_pct": cu_cn,
            "zone": zone.astype(int),
        }
    )
    return SampledHoles(
        samples=samples, recovery=recovery, density=pd.concat(densities, ignore_index=True)
    )


def _unsampled(
    cfg: SyntheticConfig,
    hole_ids: NDArray[np.str_],
    from_m: Array,
    to_m: Array,
    recovery: pd.DataFrame,
) -> NDArray[np.bool_]:
    """True where the poorest overlapping core run recovered less than the sampling floor."""
    floor = cfg.core.unsampled_below_pct
    out = np.zeros(len(from_m), dtype=bool)
    for hole, df in recovery.groupby("hole_id"):
        idx = np.flatnonzero(hole_ids == hole)
        rf, rt, rr = df["from_m"].to_numpy(), df["to_m"].to_numpy(), df["recovery_pct"].to_numpy()
        for i in idx:
            overlap = (rf < to_m[i]) & (rt > from_m[i])
            if overlap.any() and rr[overlap].min() < floor:
                out[i] = True
    return out


def _molybdenum(
    cfg: SyntheticConfig, geology: GeologyModel, mid: Array, rng: np.random.Generator
) -> Array:
    """Mo (ppm): a shell around the Cu-Au core, lognormal scatter."""
    c = cfg.chemistry
    r = geology.radius(mid[:, 0], mid[:, 1], mid[:, 2])
    median = c.mo_background_ppm + c.mo_peak_ppm * np.exp(
        -(((r - c.mo_ring_radius) / c.mo_ring_width) ** 2)
    )
    return np.asarray(
        np.maximum(median * np.exp(rng.normal(0.0, c.mo_sigma, r.shape)), 0.5), dtype=float
    )


def _sulphur(
    cfg: SyntheticConfig,
    geology: GeologyModel,
    mid: Array,
    zone: NDArray[np.int8],
    rng: np.random.Generator,
) -> Array:
    """S (%): pyrite-rich phyllic shell; sulphide sulphur is lost in the leached and oxide zones."""
    c = cfg.chemistry
    alt = geology.alteration(mid[:, 0], mid[:, 1], mid[:, 2])
    base = np.select(
        [alt == 0, alt == 1, alt == 2, alt == 3],
        [c.s_potassic_pct, c.s_phyllic_pct, c.s_argillic_pct, c.s_propylitic_pct],
        c.s_unaltered_pct,
    )
    factor = np.select([zone == LCH, zone == OXD, zone == SUP], [0.06, 0.15, 1.25], 1.0)
    return np.asarray(
        np.maximum(base * factor * np.exp(rng.normal(0.0, c.s_sigma, base.shape)), 0.01),
        dtype=float,
    )


def _sequential_cu(
    cu_t: Array, zone: NDArray[np.int8], rng: np.random.Generator
) -> tuple[Array, Array]:
    """Acid-soluble (oxide) and cyanide-soluble (secondary sulphide) Cu, in oxide and supergene."""
    as_frac = np.where(
        zone == OXD,
        np.clip(rng.normal(0.65, 0.12, cu_t.shape), 0.1, 0.95),
        np.clip(rng.normal(0.08, 0.04, cu_t.shape), 0.0, 0.3),
    )
    cn_share = np.where(
        zone == SUP,
        np.clip(rng.normal(0.70, 0.10, cu_t.shape), 0.2, 0.95),
        np.clip(rng.normal(0.15, 0.06, cu_t.shape), 0.0, 0.4),
    )
    cu_as = cu_t * as_frac
    cu_cn = (cu_t - cu_as) * cn_share
    return cu_as, cu_cn
