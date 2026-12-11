"""The RPEEE pit shell with and without the project's GIS constraints (spec 005 AC85, ADR-0027).

The ultimate pit of ADR-0010 is the maximum-value closure of the pit cells. A surface constraint
(outside the permit, a protection forest where open-pit mining is prohibited, the river buffer,
a neighbouring permit) marks plan columns that may not be disturbed. Every cell of rock under such
a column is priced out of the closure (``domain.pit.forbid``), so the shell leaves it out together
with every cell whose slope precedence needs it: the wall stops where the slope from the
constraint allows, and the shell stays a closure.

The constraints are applied one at a time, to see what each costs alone, and cumulatively in the
stated order, to see what each adds to the ones before it. The statement is reported inside the
shell with every constraint applied.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_ports import ClosureSolver
from porphyry_geomodel.domain.pit import Arcs, forbid, forbidden_cells

Array = NDArray[np.float64]
Mask = NDArray[np.bool_]
UNCONSTRAINED = "UNCONSTRAINED"
CONSTRAINED = "CONSTRAINED"


@dataclass(frozen=True)
class PlanCells:
    """The plan of the pit grid: ``nx`` x ``ny`` columns of ``dx`` x ``dy`` m from ``(x0, y0)``.

    Mine-grid metres; column index ``ix + nx iy``, the order of the pit cells on one bench.
    """

    x0: float
    y0: float
    dx: float
    dy: float
    nx: int
    ny: int

    @property
    def n(self) -> int:
        """Number of plan columns."""
        return self.nx * self.ny

    def bounds(self) -> tuple[Array, Array, Array, Array]:
        """``(xmin, xmax, ymin, ymax)`` of every column."""
        ix = np.tile(np.arange(self.nx), self.ny)
        iy = np.repeat(np.arange(self.ny), self.nx)
        xmin = self.x0 + ix * self.dx
        ymin = self.y0 + iy * self.dy
        return (
            np.asarray(xmin, dtype=np.float64),
            np.asarray(xmin + self.dx, dtype=np.float64),
            np.asarray(ymin, dtype=np.float64),
            np.asarray(ymin + self.dy, dtype=np.float64),
        )


@dataclass(frozen=True)
class PitConstraint:
    """One surface constraint on the plan of the pit grid.

    ``plan`` is ``True`` on every column the shell may not disturb; ``basis`` says why, in words
    (the regulation where the repository has verified one, "illustrative" where it has not).
    """

    key: str
    label: str
    basis: str
    plan: Mask


Ring = Sequence[tuple[float, float]]


@dataclass(frozen=True)
class ConstraintZone:
    """A surface constraint as polygons on the project UTM grid (technology-free).

    ``mode`` ``inside``: a column that overlaps any of ``rings`` may not be mined (protection
    forest, river buffer, neighbouring permit); ``outside``: a column not wholly inside the union
    of ``rings`` may not be mined (the permit).
    """

    key: str
    label: str
    basis: str
    mode: str
    rings: tuple[Ring, ...]

    def __post_init__(self) -> None:
        """Only the two modes are known."""
        if self.mode not in ("inside", "outside"):
            raise ValueError(f"constraint {self.key}: mode {self.mode!r} is not inside/outside")


class PitConstraintSource(Protocol):
    """The surface constraints of the project, rasterised on the plan of a pit grid."""

    def constraints(self, cells: PlanCells) -> Sequence[PitConstraint]:
        """The constraints in the order they are applied; empty when there are none."""
        ...


@dataclass(frozen=True)
class CellTotals:
    """Per pit cell: in-ground tonnes, reported tonnes and their metal, and the cell value."""

    total_t: Array
    ore_t: Array
    cu_t: Array
    au_oz: Array
    value_usd: Array


@dataclass(frozen=True)
class PitGridGeometry:
    """Where the pit cells are: origin and size in the mine grid (RL), shape, cells with rock."""

    origin: tuple[float, float, float]
    size: tuple[float, float, float]
    shape: tuple[int, int, int]
    ground: Mask

    @property
    def plan(self) -> PlanCells:
        """The plan columns of the grid."""
        return PlanCells(
            self.origin[0], self.origin[1], self.size[0], self.size[1], self.shape[0], self.shape[1]
        )


@dataclass(frozen=True)
class PitShell:
    """One maximum-value closure and what it holds."""

    shell_id: str
    label: str
    applied: tuple[str, ...]  # keys of the constraints applied, in order
    cells: Mask  # pit cells, air included (index ``ix + nx (iy + ny iz)``)
    n_ground_cells: int
    columns: int  # plan columns with rock in the shell (its footprint)
    total_tonnes: float  # in-ground tonnes inside the shell
    ore_tonnes: float  # reported: classified, at or above the NSR cut-off
    cu_t: float  # contained copper of the reported material, tonnes
    au_oz: float  # contained gold of the reported material, troy ounces
    value_usd: float  # undiscounted, illustrative

    @property
    def strip_ratio(self) -> float:
        """Waste tonnes per reported tonne."""
        if not self.ore_tonnes:
            return float("nan")
        return (self.total_tonnes - self.ore_tonnes) / self.ore_tonnes


@dataclass(frozen=True)
class ConstraintLoss:
    """What a constraint removes from the shell: alone, or on top of the ones before it."""

    key: str
    label: str
    basis: str
    step: str  # "alone" (against the unconstrained shell) or "cumulative" (against the previous)
    columns: int  # plan columns with rock that the constraint forbids
    total_tonnes: float
    ore_tonnes: float
    cu_t: float
    au_oz: float
    value_usd: float


@dataclass(frozen=True)
class ShellAnalysis:
    """The unconstrained shell, each constraint alone, the cumulative steps and the losses."""

    grid: PitGridGeometry
    shells: tuple[PitShell, ...]
    losses: tuple[ConstraintLoss, ...]
    order: tuple[str, ...]  # constraint keys in the order they are applied

    def shell(self, shell_id: str) -> PitShell:
        """The shell of that id."""
        return next(s for s in self.shells if s.shell_id == shell_id)

    @property
    def unconstrained(self) -> PitShell:
        """The shell of ADR-0010, without any constraint."""
        return self.shell(UNCONSTRAINED)

    @property
    def constrained(self) -> PitShell:
        """The shell with every constraint applied (the unconstrained one if there are none)."""
        return self.shell(CONSTRAINED) if self.order else self.unconstrained

    def loss(self, key: str, step: str) -> ConstraintLoss:
        """The loss of one constraint, ``alone`` or ``cumulative``."""
        return next(x for x in self.losses if x.key == key and x.step == step)


def _shell(
    shell_id: str,
    label: str,
    applied: tuple[str, ...],
    pit: Mask,
    totals: CellTotals,
    grid: PitGridGeometry,
) -> PitShell:
    rock = pit & grid.ground
    nx, ny, _ = grid.shape
    columns = int(np.unique(np.flatnonzero(rock) % (nx * ny)).size)
    return PitShell(
        shell_id, label, applied, pit, int(rock.sum()), columns,
        float(totals.total_t[pit].sum()), float(totals.ore_t[pit].sum()),
        float(totals.cu_t[pit].sum()), float(totals.au_oz[pit].sum()),
        float(totals.value_usd[pit].sum()),
    )  # fmt: skip


def _loss(
    constraint: PitConstraint, step: str, columns: int, before: PitShell, after: PitShell
) -> ConstraintLoss:
    return ConstraintLoss(
        constraint.key, constraint.label, constraint.basis, step, columns,
        before.total_tonnes - after.total_tonnes, before.ore_tonnes - after.ore_tonnes,
        before.cu_t - after.cu_t, before.au_oz - after.au_oz, before.value_usd - after.value_usd,
    )  # fmt: skip


def analyse_shells(
    solver: ClosureSolver,
    values: Array,
    arcs: Arcs,
    totals: CellTotals,
    grid: PitGridGeometry,
    constraints: Sequence[PitConstraint],
) -> ShellAnalysis:
    """Solve the shell without constraints, with each alone and cumulatively in the given order.

    Shell ids: ``UNCONSTRAINED``; ``ONLY_<KEY>`` for each constraint alone; ``UPTO_<KEY>`` for
    each intermediate cumulative step; ``CONSTRAINED`` with all of them (the statement shell).
    """
    plan_n = grid.shape[0] * grid.shape[1]
    for c in constraints:
        if c.plan.shape != (plan_n,):
            raise ValueError(f"constraint {c.key}: plan mask of {c.plan.shape}, not ({plan_n},)")
    free = _shell(UNCONSTRAINED, "Unconstrained (ADR-0010)", (), solver.solve(values, arcs),
                  totals, grid)  # fmt: skip
    shells = [free]
    losses: list[ConstraintLoss] = []
    cells = {c.key: forbidden_cells(c.plan, grid.shape, grid.ground) for c in constraints}

    def columns(mask: Mask) -> int:
        return int(np.unique(np.flatnonzero(mask) % plan_n).size)

    for c in constraints:
        alone = _shell(
            f"ONLY_{c.key.upper()}", f"{c.label} only", (c.key,),
            solver.solve(forbid(values, cells[c.key]), arcs), totals, grid,
        )  # fmt: skip
        shells.append(alone)
        losses.append(_loss(c, "alone", columns(cells[c.key]), free, alone))
    previous, union = free, np.zeros_like(grid.ground)
    for k, c in enumerate(constraints):
        newly = cells[c.key] & ~union  # what this constraint adds to the ones before it
        union = union | cells[c.key]
        last = k == len(constraints) - 1
        applied = tuple(x.key for x in constraints[: k + 1])
        if last:
            shell_id, label = CONSTRAINED, "Constrained: " + ", ".join(x.label for x in constraints)
        else:
            shell_id, label = f"UPTO_{c.key.upper()}", f"Constraints up to: {c.label}"
        # the first cumulative step is the first constraint alone: reuse that solve
        pit = shells[1].cells if k == 0 else solver.solve(forbid(values, union), arcs)
        step = _shell(shell_id, label, applied, pit, totals, grid)
        if k > 0 or last:
            shells.append(step)
        losses.append(_loss(c, "cumulative", columns(newly), previous, step))
        previous = step
    return ShellAnalysis(grid, tuple(shells), tuple(losses), tuple(c.key for c in constraints))
