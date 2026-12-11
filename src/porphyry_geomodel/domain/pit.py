"""Reasonable prospects for eventual economic extraction: block economics and a pit shell.

Illustrative only (ADR-0010). The net smelter return (NSR) of a block is the payable value of
the copper and gold recovered by the flowsheet of its metallurgical domain; a block is
processed if its NSR pays processing and G&A (the marginal cut-off), otherwise it is mined as
waste. The ultimate pit is the maximum-value closure of the blocks under the slope precedence
(Lerchs and Grossmann 1965), found as a minimum cut (Picard 1976) by an adapter.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]
Arcs = tuple[NDArray[np.int64], NDArray[np.int64]]  # (block, block above it that must go first)
GRAMS_PER_OZ = 31.1034768

#: estimation domain -> metallurgical domain
MET_DOMAIN = {
    "POR_HYP": "hypogene",
    "HALO_PROX": "hypogene",
    "HALO_HYP": "hypogene",
    "SUPERGENE": "supergene",
    "OXIDE": "oxide",
    "LEACHED": "leached",
}


@dataclass(frozen=True)
class MetallurgicalRecovery:
    """Flotation recovery of copper and gold (fractions)."""

    cu: float
    au: float


def _default_recoveries() -> dict[str, MetallurgicalRecovery]:
    return {
        "hypogene": MetallurgicalRecovery(0.88, 0.70),  # chalcopyrite-bornite flotation
        "supergene": MetallurgicalRecovery(0.80, 0.60),  # chalcocite: separate flotation
        "oxide": MetallurgicalRecovery(0.0, 0.0),  # no flotation recovery (no leach route)
        "leached": MetallurgicalRecovery(0.0, 0.0),  # leached cap: no flotation recovery
    }


@dataclass(frozen=True)
class PitEconomics:
    """Illustrative prices, costs, recoveries and slope (not a study; ADR-0010)."""

    cu_usd_per_t: float = 9000.0
    au_usd_per_oz: float = 2300.0
    payable: float = 0.90  # fraction of the metal value left after TC/RC, freight and royalty
    mining_usd_per_t: float = 2.0
    processing_usd_per_t: float = 8.0
    ga_usd_per_t: float = 1.0
    slope_deg: float = 45.0
    recoveries: Mapping[str, MetallurgicalRecovery] = field(default_factory=_default_recoveries)

    @property
    def cutoff_nsr(self) -> float:
        """Marginal NSR cut-off (USD/t): processing plus G&A."""
        return self.processing_usd_per_t + self.ga_usd_per_t


def nsr_per_tonne(
    cu_pct: Array, au_gpt: Array, met_domain: NDArray[np.str_], econ: PitEconomics
) -> Array:
    """Net smelter return per tonne (USD/t); ``0`` where a grade is missing or not recovered."""
    rec_cu = np.zeros(len(cu_pct))
    rec_au = np.zeros(len(cu_pct))
    for name, rec in econ.recoveries.items():
        sel = met_domain == name
        rec_cu[sel], rec_au[sel] = rec.cu, rec.au
    value: Array = (
        np.nan_to_num(cu_pct) / 100.0 * rec_cu * econ.cu_usd_per_t
        + np.nan_to_num(au_gpt) * rec_au * econ.au_usd_per_oz / GRAMS_PER_OZ
    )
    return econ.payable * value


def cu_equivalent_by_domain(
    cu_pct: Array, au_gpt: Array, met_domain: NDArray[np.str_], econ: PitEconomics
) -> Array:
    """CuEq % with the recoveries of each block's domain (``nan`` without copper recovery)."""
    out = np.full(len(cu_pct), np.nan)
    for name, rec in econ.recoveries.items():
        sel = met_domain == name
        if rec.cu <= 0 or not sel.any():
            continue
        factor = (econ.au_usd_per_oz / GRAMS_PER_OZ * rec.au) / (econ.cu_usd_per_t / 100.0 * rec.cu)
        out[sel] = cu_pct[sel] + au_gpt[sel] * factor
    return out


def recoveries_by_domain(met_domain: NDArray[np.str_], econ: PitEconomics) -> tuple[Array, Array]:
    """Copper and gold recovery of each block from its metallurgical domain (``0`` if none)."""
    rec_cu = np.zeros(len(met_domain))
    rec_au = np.zeros(len(met_domain))
    for name, rec in econ.recoveries.items():
        sel = met_domain == name
        rec_cu[sel], rec_au[sel] = rec.cu, rec.au
    return rec_cu, rec_au


def nsr_from_recovery(
    cu_pct: Array, au_gpt: Array, rec_cu: Array, rec_au: Array, econ: PitEconomics
) -> Array:
    """Net smelter return per tonne (USD/t) with a recovery per block."""
    value: Array = (
        np.nan_to_num(cu_pct) / 100.0 * rec_cu * econ.cu_usd_per_t
        + np.nan_to_num(au_gpt) * rec_au * econ.au_usd_per_oz / GRAMS_PER_OZ
    )
    return econ.payable * value


def cu_equivalent_from_recovery(
    cu_pct: Array, au_gpt: Array, rec_cu: Array, rec_au: Array, econ: PitEconomics
) -> Array:
    """CuEq % with a recovery per block (``nan`` where copper is not recovered)."""
    gold = econ.au_usd_per_oz / GRAMS_PER_OZ * rec_au
    copper = econ.cu_usd_per_t / 100.0 * rec_cu
    with np.errstate(divide="ignore", invalid="ignore"):
        out = cu_pct + au_gpt * gold / copper
    return np.where(rec_cu > 0, out, np.nan)


def block_value(tonnes: Array, nsr: Array, econ: PitEconomics) -> Array:
    """Undiscounted value (USD): processed if NSR reaches the marginal cut-off, else waste."""
    ore = (nsr - econ.cutoff_nsr - econ.mining_usd_per_t) * tonnes
    waste = -econ.mining_usd_per_t * tonnes
    return np.where(nsr >= econ.cutoff_nsr, ore, waste)


def precedence_arcs(
    shape: tuple[int, int, int], size: tuple[float, float, float], slope_deg: float
) -> Arcs:
    """Arcs (block, overlying block) of a cone of half-angle ``90 - slope_deg``.

    A block needs the block straight above and, on each bench ``m`` above it, the blocks whose
    horizontal offset first falls inside the cone (``offset <= m dz / tan(slope)``); the rest of
    the cone follows by transitivity. Blocks are indexed ``ix + nx (iy + ny iz)``, z upwards.
    """
    nx, ny, nz = shape
    sx, sy, sz = size
    reach = sz / np.tan(np.radians(slope_deg))
    benches = int(np.ceil(2.0 * max(sx, sy) / reach)) + 1
    offsets: list[tuple[int, int, int]] = [(0, 0, 1)]
    inside_before: set[tuple[int, int]] = {(0, 0)}
    for m in range(1, benches + 1):
        r = m * reach
        ax, ay = int(r // sx), int(r // sy)
        ring = {
            (a, b)
            for a in range(-ax, ax + 1)
            for b in range(-ay, ay + 1)
            if (a * sx) ** 2 + (b * sy) ** 2 <= r * r + 1e-9
        }
        offsets += [(a, b, m) for a, b in sorted(ring - inside_before)]
        inside_before |= ring
    gz, gy, gx = np.meshgrid(np.arange(nz), np.arange(ny), np.arange(nx), indexing="ij")
    ix, iy, iz = gx.ravel(), gy.ravel(), gz.ravel()
    child, parent = [], []
    for a, b, m in offsets:
        jx, jy, jz = ix + a, iy + b, iz + m
        ok = (jx >= 0) & (jx < nx) & (jy >= 0) & (jy < ny) & (jz < nz)
        child.append((ix + nx * (iy + ny * iz))[ok])
        parent.append((jx + nx * (jy + ny * jz))[ok])
    return np.concatenate(child).astype(np.int64), np.concatenate(parent).astype(np.int64)


def is_closed(selected: NDArray[np.bool_], arcs: Arcs) -> bool:
    """Whether every selected block has all its overlying blocks selected."""
    child, parent = arcs
    return bool(np.all(~selected[child] | selected[parent]))


def forbid(values: Array, forbidden: NDArray[np.bool_]) -> Array:
    """Cell values with every forbidden cell priced out of the shell (spec 005 AC85, ADR-0027).

    A cell that may not be mined (outside the permit, in a protection forest, ...) takes a cost
    of twice the value of every positive cell together, plus one. A closure that holds it is then
    worth less than the empty pit, so the maximum closure leaves it out, and with it every cell
    whose slope precedence needs it. The precedence arcs are not touched, so the shell stays a
    closure: the wall stops where the slope from the nearest forbidden cell allows. Twice the
    positive total, not just the total, keeps the margin wide when a solver rounds the values to
    integers.
    """
    out = np.asarray(values, dtype=float).copy()
    if forbidden.any():
        out[forbidden] = -(2.0 * float(out[out > 0].sum()) + 1.0)
    return out


def forbidden_cells(
    plan: NDArray[np.bool_], shape: tuple[int, int, int], ground: NDArray[np.bool_]
) -> NDArray[np.bool_]:
    """The cells below a forbidden plan footprint that hold ground.

    ``plan`` flags plan columns (index ``ix + nx iy``) where the surface may not be disturbed;
    ``ground`` flags the cells (index ``ix + nx (iy + ny iz)``) that hold rock. A surface
    constraint forbids the whole column of rock under it; an air cell above the ground stays free,
    because removing nothing disturbs nothing, so a slope cone that only reaches the footprint in
    the air above it does not lose its cell.
    """
    column = np.tile(np.asarray(plan, dtype=bool), shape[2])
    return np.asarray(column & ground, dtype=bool)
