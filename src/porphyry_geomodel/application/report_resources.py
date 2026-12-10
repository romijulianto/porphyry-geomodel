"""Use case: illustrative resource report from the graded block model (AC10)."""

import numpy as np

from porphyry_geomodel.application.estimation_models import ResourceParams, ResourceResult
from porphyry_geomodel.application.estimation_ports import BlockGradeStore, ResourceWriter
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS, WASTE
from porphyry_geomodel.domain.resource import CLASS_NAMES, grade_tonnage_curve, resource_table


class ReportResources:
    """Tonnes, grades and contained metal by domain, class and Cu cut-off."""

    def __init__(
        self,
        store: BlockGradeStore,
        params: ResourceParams | None = None,
        writer: ResourceWriter | None = None,
    ) -> None:
        """Wire the block model store, the parameters and an optional writer."""
        self._store = store
        self._params = params or ResourceParams()
        self._writer = writer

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
        )
        if self._writer is not None:
            self._writer.write(result)
        return result
