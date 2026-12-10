"""Copper species, metallurgical classes and flotation recovery from sequential copper.

Sequential copper splits total copper (CuT) into three species (spec 004 AC72):

- acid-soluble copper (CuAS): oxide copper minerals (malachite, chrysocolla, cuprite), which do
  not float in a sulphide circuit without sulphidisation;
- cyanide-soluble copper (CuCN): secondary sulphides (chalcocite, covellite);
- the residual: primary sulphides (chalcopyrite, bornite).

A block is **oxide copper** when half or more of its copper is acid-soluble: it has no route in
a flotation plant and no leach route is assumed. Otherwise it is **secondary sulphide** when the
cyanide-soluble copper exceeds the residual copper, and **primary sulphide** when it does not.
Its copper recovery is the species-weighted flotation recovery; its gold recovery is that of its
class. Every recovery here is illustrative, not a test result.
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]

PRIMARY = "primary sulphide"
SECONDARY = "secondary sulphide"
SOLUBLE = "oxide copper"
COPPER_CLASSES = (PRIMARY, SECONDARY, SOLUBLE)


@dataclass(frozen=True)
class SpeciesRecovery:
    """Illustrative flotation recovery of each copper species, and of gold per class."""

    primary_cu: float = 0.88  # residual copper (chalcopyrite, bornite)
    secondary_cu: float = 0.80  # cyanide-soluble copper (chalcocite, covellite)
    soluble_cu: float = 0.0  # acid-soluble copper does not float without sulphidisation
    primary_au: float = 0.70
    secondary_au: float = 0.60
    soluble_limit: float = 0.5  # CuAS/CuT from which a block is oxide copper (no route)


def copper_class(f_as: Array, f_cn: Array, rec: SpeciesRecovery) -> NDArray[np.str_]:
    """Class of each block from its CuAS/CuT and CuCN/CuT ratios."""
    residual = 1.0 - f_as - f_cn
    return np.where(
        f_as >= rec.soluble_limit, SOLUBLE, np.where(f_cn > residual, SECONDARY, PRIMARY)
    )


def flotation_recovery(f_as: Array, f_cn: Array, rec: SpeciesRecovery) -> tuple[Array, Array]:
    """Copper and gold recovery per block (fractions); ``0`` for oxide copper."""
    klass = copper_class(f_as, f_cn, rec)
    residual = np.clip(1.0 - f_as - f_cn, 0.0, 1.0)
    cu = f_as * rec.soluble_cu + f_cn * rec.secondary_cu + residual * rec.primary_cu
    cu = np.where(klass == SOLUBLE, 0.0, cu)
    au = np.select(
        [klass == PRIMARY, klass == SECONDARY], [rec.primary_au, rec.secondary_au], default=0.0
    )
    return cu.astype(float), au.astype(float)


def interpolate_ratios(
    sample_xyz: Array,
    ratios: Array,
    targets: Array,
    radius_m: float,
    max_samples: int,
    min_samples: int,
    chunk: int = 5000,
) -> tuple[Array, NDArray[np.bool_]]:
    """Inverse-distance (power 2) ratios at ``targets`` from the nearest samples within radius.

    Targets with fewer than ``min_samples`` samples within ``radius_m`` take the mean of all
    samples. Returns the ratios (one row per target) and whether each was interpolated.
    """
    if len(sample_xyz) == 0:
        raise ValueError("no samples to interpolate the ratios from")
    mean = ratios.mean(axis=0)
    out = np.tile(mean, (len(targets), 1)).astype(float)
    interpolated = np.zeros(len(targets), dtype=bool)
    k = min(max_samples, len(sample_xyz))
    for start in range(0, len(targets), chunk):
        block = targets[start : start + chunk]
        d = np.sqrt(((block[:, None, :] - sample_xyz[None, :, :]) ** 2).sum(axis=2))
        order = np.argsort(d, axis=1, kind="stable")[:, :k]
        near = np.take_along_axis(d, order, axis=1)
        inside = near <= radius_m
        enough = inside.sum(axis=1) >= min_samples
        w = np.where(inside, 1.0 / np.maximum(near, 1.0) ** 2, 0.0)
        w_sum = w.sum(axis=1, keepdims=True)
        est = np.einsum("tk,tkc->tc", w, ratios[order]) / np.where(w_sum > 0, w_sum, 1.0)
        rows = np.arange(start, start + len(block))
        out[rows[enough]] = est[enough]
        interpolated[rows[enough]] = True
    return out, interpolated
