"""Use case: illustrative resource report from the graded block model (AC10)."""

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import (
    PitSummary,
    ResourceParams,
    ResourceResult,
)
from porphyry_geomodel.application.estimation_ports import (
    BlockGradeStore,
    ClosureSolver,
    ResourceWriter,
)
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS, WASTE
from porphyry_geomodel.domain.parent_blocks import ParentGrid
from porphyry_geomodel.domain.pit import (
    MET_DOMAIN,
    block_value,
    cu_equivalent_by_domain,
    nsr_per_tonne,
    precedence_arcs,
)
from porphyry_geomodel.domain.resource import (
    CLASS_NAMES,
    StatementRow,
    grade_tonnage_curve,
    resource_table,
    statement_rows,
)

Array = NDArray[np.float64]


class ReportResources:
    """Tonnes, grades and contained metal by domain, class and Cu cut-off."""

    def __init__(
        self,
        store: BlockGradeStore,
        params: ResourceParams | None = None,
        writer: ResourceWriter | None = None,
        solver: ClosureSolver | None = None,
    ) -> None:
        """Wire the block model store, the parameters, a writer and the pit solver."""
        self._store = store
        self._params = params or ResourceParams()
        self._writer = writer
        self._solver = solver

    def execute(self) -> ResourceResult:
        """Tabulate the reported (Inferred or better) blocks; unclassified blocks are excluded."""
        p = self._params
        blocks = self._store.load()
        missing = [
            c for c in ("cu_ok", "au_ok", "class_code", "est_domain") if c not in blocks.extra
        ]
        if missing:
            raise ValueError(f"block model has no estimate columns {missing}; run 'pgm estimate'")
        density = p.density.of_blocks(blocks.lithology, blocks.weathering)
        tonnes_all = blocks.definition.block_volume * density
        cu, au = blocks.extra["cu_ok"], blocks.extra["au_ok"]
        klass = blocks.extra["class_code"]
        dom_idx = blocks.extra["est_domain"]
        waste_idx = ALL_DOMAINS.index(WASTE)
        in_ground = blocks.in_ground
        waste = in_ground & (dom_idx == waste_idx)
        estimated = in_ground & ~np.isnan(cu) & ~np.isnan(au) & ~np.isnan(klass)
        reported = estimated & (klass >= 1)
        names = np.array(ALL_DOMAINS)
        class_names = np.array([CLASS_NAMES.get(int(k), "") if k == k else "" for k in klass])
        sel = reported
        rows = resource_table(
            tonnes_all[sel],
            cu[sel],
            au[sel],
            names[dom_idx[sel].astype(int)],
            class_names[sel],
            p.cutoffs_cu_pct,
            p.prices,
        )
        cutoffs = np.arange(0.0, p.curve_max_cu_pct + 1e-9, p.curve_step_cu_pct)
        t, c, a = grade_tonnage_curve(tonnes_all[sel], cu[sel], au[sel], cutoffs)
        by_class = {
            name: float(tonnes_all[estimated & (klass == code)].sum())
            for code, name in CLASS_NAMES.items()
        }
        statement, pit = self._statement(blocks, tonnes_all, estimated, klass, class_names)
        result = ResourceResult(
            rows=tuple(rows),
            curve_cutoffs=cutoffs,
            curve_tonnes=t,
            curve_cu=c,
            curve_au=a,
            waste_tonnes=float(tonnes_all[waste].sum()),
            unclassified_tonnes=by_class["Unclassified"],
            classification=by_class,
            params=p,
            statement=tuple(statement),
            pit=pit,
        )
        if self._writer is not None:
            self._writer.write(result)
        return result

    def _statement(
        self,
        blocks: BlockModel,
        tonnes: Array,
        estimated: NDArray[np.bool_],
        klass: Array,
        class_names: NDArray[np.str_],
    ) -> tuple[list[StatementRow], PitSummary | None]:
        """RPEEE statement: classified blocks inside the pit shell above the NSR cut-off."""
        if self._solver is None:
            return [], None
        p = self._params
        econ = p.pit
        d = blocks.definition
        cu = blocks.extra["cu_ok"]
        au = blocks.extra["au_ok"]
        dom_idx = np.nan_to_num(blocks.extra["est_domain"], nan=ALL_DOMAINS.index(WASTE))
        met = np.array([MET_DOMAIN.get(n, "waste") for n in ALL_DOMAINS])[dom_idx.astype(int)]
        nsr = nsr_per_tonne(cu, au, met, econ)
        reportable = estimated & (klass >= 1)
        nsr = np.where(reportable, nsr, 0.0)  # unclassified material is waste to the shell
        in_ground = blocks.in_ground
        t = np.where(in_ground, tonnes, 0.0)
        value = block_value(t, nsr, econ)
        try:
            grid = ParentGrid.of_size(d, p.pit_cell_m)
        except ValueError:  # the pit cell must group whole blocks: fall back to the block
            grid = ParentGrid.of_size(d, (d.dx, d.dy, d.dz))
        cell = grid.parent_index()
        cell_value = np.bincount(cell, weights=value, minlength=grid.n_parents)
        arcs = precedence_arcs(grid.shape, grid.size, econ.slope_deg)
        pit = self._solver.solve(cell_value, arcs)
        inside = pit[cell] & in_ground
        ore = inside & reportable & (nsr >= econ.cutoff_nsr)
        cueq = cu_equivalent_by_domain(cu, au, met, econ)
        rows = statement_rows(
            tonnes[ore], cu[ore], au[ore], nsr[ore], cueq[ore], met[ore], class_names[ore]
        )
        summary = PitSummary(
            grid.size, int(pit.sum()), float(t[inside].sum()), float(t[ore].sum()),
            float(cell_value[pit].sum()), econ.slope_deg, econ.cutoff_nsr,
        )  # fmt: skip
        return rows, summary
