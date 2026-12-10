"""Geologist logging of the synthetic holes: lithology, weathering and alteration with errors.

A log is the true geology read at ``log_resolution`` along the hole, then degraded the way real
core logging is: near a true change of code the logger places the contact a little early or late
or labels a short interval with the neighbouring code. The error probability is highest at the
true contact and falls linearly to zero at ``band_m`` from it. Every true log is also returned so
that model-versus-log agreement can be restated against the true geology.
"""

import itertools
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.drilling import PlannedHole
from porphyry_geomodel.infrastructure.synthetic.geology import (
    ALTERATION_CODES,
    UNIT_CODES,
    WEATHERING_CODES,
    GeologyModel,
)

IntArray = NDArray[np.int_]


@dataclass(frozen=True)
class LoggedGeology:
    """Logged (with errors) and true geology of every hole, as tables."""

    lithology: pd.DataFrame  # hole_id, from_m, to_m, lith_code, weathering (logged)
    alteration: pd.DataFrame  # hole_id, from_m, to_m, alt_code (logged)
    true_log: pd.DataFrame  # hole_id, from_m, to_m, lith_code, weathering, alt_code (true)
    error_rate: dict[str, float]  # share of all logging steps whose logged code differs from truth
    contact_error_rate: dict[str, float]  # same, among steps within ``band_m`` of a true contact


def corrupt_log(
    codes: IntArray, step: float, band_m: float, rate: float, rng: np.random.Generator
) -> IntArray:
    """Replace codes near true contacts by the code on the other side of the contact.

    ``rate`` is the replacement probability exactly at a contact; it falls linearly to zero at
    ``band_m``. Boundaries are processed against the true codes, so errors do not compound.
    """
    out = codes.copy()
    if rate <= 0.0 or len(codes) < 2:
        return out
    n_band = max(round(band_m / step), 1)
    for b in np.flatnonzero(np.diff(codes)):
        left, right = codes[b], codes[b + 1]
        for k in range(n_band):
            p = rate * (1.0 - k / n_band)
            i, j = b - k, b + 1 + k  # k steps away from the contact on each side
            if i >= 0 and codes[i] == left and rng.random() < p:
                out[i] = right
            if j < len(codes) and codes[j] == right and rng.random() < p:
                out[j] = left
    return out


def near_contact(codes: IntArray, step: float, band_m: float) -> NDArray[np.bool_]:
    """Steps within ``band_m`` of a true change of code."""
    near = np.zeros(len(codes), dtype=bool)
    n_band = max(round(band_m / step), 1)
    for b in np.flatnonzero(np.diff(codes)):
        near[max(b - n_band + 1, 0) : b + n_band + 1] = True
    return near


def _runs(
    hole_id: str, step: float, columns: dict[str, IntArray], names: dict[str, tuple[str, ...]]
) -> list[tuple[object, ...]]:
    """Merge consecutive steps with identical codes into ``(hole, from, to, *codes)`` rows."""
    n = len(next(iter(columns.values())))
    key = np.zeros(n, dtype=np.int64)
    for arr in columns.values():
        key = key * 16 + arr
    change = np.flatnonzero(np.diff(key)) + 1
    bounds = np.r_[0, change, n]
    rows: list[tuple[object, ...]] = []
    for a, b in itertools.pairwise(bounds):
        codes = tuple(names[c][int(columns[c][a])] for c in columns)
        rows.append((hole_id, round(float(a * step), 4), round(float(b * step), 4), *codes))
    return rows


def log_holes(
    cfg: SyntheticConfig, holes: list[PlannedHole], geology: GeologyModel, rng: np.random.Generator
) -> LoggedGeology:
    """Log every hole at the configured resolution, with and without logging errors."""
    step = cfg.drilling.log_resolution
    lg = cfg.logging
    lith_rows: list[tuple[object, ...]] = []
    alt_rows: list[tuple[object, ...]] = []
    true_rows: list[tuple[object, ...]] = []
    wrong = {"lithology": 0, "weathering": 0, "alteration": 0}
    total = 0
    near_count: dict[str, int] = {}
    near_wrong = {"lithology": 0, "weathering": 0, "alteration": 0}
    for hole in holes:
        n = round(hole.max_depth / step)
        xyz = hole.trace().positions_at((np.arange(n) + 0.5) * step)
        x, y, z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
        true = {
            "lith": geology.unit(x, y, z).astype(int),
            "weath": geology.weathering(x, y, z).astype(int),
            "alt": geology.alteration(x, y, z).astype(int),
        }
        logged = {
            "lith": corrupt_log(true["lith"], step, lg.band_m, lg.lithology_error_rate, rng),
            "weath": corrupt_log(true["weath"], step, lg.band_m, lg.weathering_error_rate, rng),
            "alt": corrupt_log(true["alt"], step, lg.band_m, lg.alteration_error_rate, rng),
        }
        names = {"lith": UNIT_CODES, "weath": WEATHERING_CODES, "alt": ALTERATION_CODES}
        for tag, label in (("lith", "lithology"), ("weath", "weathering"), ("alt", "alteration")):
            differs = logged[tag] != true[tag]
            wrong[label] += int(differs.sum())
            near = near_contact(true[tag], step, lg.band_m)
            near_wrong[label] += int((differs & near).sum())
            near_count[label] = near_count.get(label, 0) + int(near.sum())
        total += n
        lith_rows += _runs(
            hole.hole_id, step, {"lith": logged["lith"], "weath": logged["weath"]}, names
        )
        alt_rows += _runs(hole.hole_id, step, {"alt": logged["alt"]}, names)
        true_rows += _runs(hole.hole_id, step, true, names)
    return LoggedGeology(
        lithology=pd.DataFrame(
            lith_rows, columns=["hole_id", "from_m", "to_m", "lith_code", "weathering"]
        ),
        alteration=pd.DataFrame(alt_rows, columns=["hole_id", "from_m", "to_m", "alt_code"]),
        true_log=pd.DataFrame(
            true_rows, columns=["hole_id", "from_m", "to_m", "lith_code", "weathering", "alt_code"]
        ),
        error_rate={k: v / max(total, 1) for k, v in wrong.items()},
        contact_error_rate={k: near_wrong[k] / max(near_count.get(k, 0), 1) for k in near_wrong},
    )
