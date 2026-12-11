"""Files and report section of the unconstrained and constrained pit shells (spec 005 AC85).

- ``pit_shells.csv``: one row per shell (unconstrained, each constraint alone, the cumulative
  steps, constrained);
- ``pit_constraint_losses.csv``: what each constraint costs, alone and in the stated order;
- ``pit_shells.npz``: the pit grid and the cell masks of the unconstrained and constrained
  shells, read by ``pgm gis`` for the shell outlines (AC86).
"""

import csv
from pathlib import Path

import numpy as np

from porphyry_geomodel.application.pit_constraints import (
    CONSTRAINED,
    UNCONSTRAINED,
    PitShell,
    ShellAnalysis,
)
from porphyry_geomodel.infrastructure.formatting import significant as _sig

SHELLS_CSV = "pit_shells.csv"
LOSSES_CSV = "pit_constraint_losses.csv"
SHELLS_NPZ = "pit_shells.npz"


def write_pit_shells(directory: Path, shells: ShellAnalysis) -> None:
    """Write the shell table, the loss table and the shell masks below ``directory``."""
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / SHELLS_CSV).open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(
            ["shell_id", "label", "applied", "columns", "ground_cells", "total_tonnes",
             "ore_tonnes", "strip_ratio", "cu_t", "au_oz", "value_usd"]
        )  # fmt: skip
        for s in shells.shells:
            w.writerow(
                [s.shell_id, s.label, ";".join(s.applied), s.columns, s.n_ground_cells,
                 f"{s.total_tonnes:.0f}", f"{s.ore_tonnes:.0f}", f"{s.strip_ratio:.4f}",
                 f"{s.cu_t:.1f}", f"{s.au_oz:.1f}", f"{s.value_usd:.0f}"]
            )  # fmt: skip
    with (directory / LOSSES_CSV).open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(
            ["step", "order", "constraint", "label", "basis", "forbidden_columns",
             "total_tonnes", "ore_tonnes", "cu_t", "au_oz", "value_usd"]
        )  # fmt: skip
        for loss in sorted(shells.losses, key=lambda x: x.step != "alone"):
            w.writerow(
                [loss.step, shells.order.index(loss.key) + 1, loss.key, loss.label, loss.basis,
                 loss.columns, f"{loss.total_tonnes:.0f}", f"{loss.ore_tonnes:.0f}",
                 f"{loss.cu_t:.1f}", f"{loss.au_oz:.1f}", f"{loss.value_usd:.0f}"]
            )  # fmt: skip
    g = shells.grid
    np.savez_compressed(
        directory / SHELLS_NPZ,
        origin=np.asarray(g.origin, dtype=np.float64),
        size=np.asarray(g.size, dtype=np.float64),
        shape=np.asarray(g.shape, dtype=np.int64),
        ground=g.ground,
        order=np.asarray(shells.order, dtype=np.str_),
        **{UNCONSTRAINED: shells.unconstrained.cells, CONSTRAINED: shells.constrained.cells},
    )


def _name(s: PitShell, labels: dict[str, str]) -> str:
    if s.shell_id == UNCONSTRAINED:
        return "Unconstrained"
    if s.shell_id == CONSTRAINED:
        return "Constrained"
    if s.shell_id.startswith("ONLY_"):
        return f"{labels[s.applied[0]]} only"
    return f"Up to {labels[s.applied[-1]]}"


def _m(t: float) -> str:
    return _sig(t / 1e6, 2)


def pit_shell_section(shells: ShellAnalysis) -> list[str]:
    """``### 1.3``: the shells side by side and the tonnes and metal lost to each constraint."""
    lines = ["### 1.3 Pit shells: unconstrained and constrained", ""]
    if not shells.order:
        return [
            *lines,
            "No surface constraint is configured (`estimation.resource.pit.constraints` is "
            "empty): the statement is reported inside the unconstrained shell of ADR-0010.",
            "",
        ]
    labels = {x.key: x.label for x in shells.losses}
    basis = {x.key: x.basis for x in shells.losses}
    order = ", ".join(labels[k] for k in shells.order)
    lines += [
        "The statement above is reported inside the constrained shell (ADR-0027). A constraint "
        "is a surface layer the project already holds; the shell may not take a pit cell of "
        "rock under it, nor any cell whose slope cone needs one, so a forbidden column also "
        f"removes the material it would have uncovered. The constraints are applied in this "
        f"order: {order}. Every layer is synthetic and fictional.",
        "",
        "| Constraint | Basis |",
        "|---|---|",
        *(f"| {labels[k]} | {basis[k]} |" for k in shells.order),
        "",
        "| Shell | Plan columns | In-ground (Mt) | Reported (Mt) | Strip ratio | Cu (kt) "
        "| Au (koz) | Value (US$ M) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for s in shells.shells:
        lines.append(
            f"| {_name(s, labels)} | {s.columns} | {_m(s.total_tonnes)} | {_m(s.ore_tonnes)} | "
            f"{_sig(s.strip_ratio, 2)} | {_sig(s.cu_t / 1e3, 2)} | {_sig(s.au_oz / 1e3, 2)} | "
            f"{_sig(s.value_usd / 1e6, 2)} |"
        )
    free, held = shells.unconstrained, shells.constrained
    lines += [
        "",
        "Tonnes and metal lost: *alone* against the unconstrained shell; *cumulative* against "
        "the shell with the constraints before it in the order, so the cumulative rows add up "
        "to the total. Forbidden columns are plan columns of rock under the constraint "
        "(cumulative: not already forbidden by an earlier one).",
        "",
        "| Constraint | Step | Forbidden columns | In-ground (Mt) | Reported (Mt) | Cu (kt) "
        "| Au (koz) | Value (US$ M) |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for loss in sorted(shells.losses, key=lambda x: x.step != "alone"):
        lines.append(
            f"| {loss.label} | {loss.step} | {loss.columns} | {_m(loss.total_tonnes)} | "
            f"{_m(loss.ore_tonnes)} | {_sig(loss.cu_t / 1e3, 2)} | {_sig(loss.au_oz / 1e3, 2)} "
            f"| {_sig(loss.value_usd / 1e6, 2)} |"
        )
    lines += [
        f"| All constraints | total | | {_m(free.total_tonnes - held.total_tonnes)} | "
        f"{_m(free.ore_tonnes - held.ore_tonnes)} | {_sig((free.cu_t - held.cu_t) / 1e3, 2)} | "
        f"{_sig((free.au_oz - held.au_oz) / 1e3, 2)} | "
        f"{_sig((free.value_usd - held.value_usd) / 1e6, 2)} |",
        "",
        "Unrounded values: `pit_shells.csv`, `pit_constraint_losses.csv`. The losses are a "
        "screening of where the surface constraints bite, not a mine plan: no pit design, ramp, "
        "haul road, waste dump or setback beyond the layers themselves, and no legal opinion on "
        "whether a constraint could be lifted.",
        "",
    ]
    return lines
