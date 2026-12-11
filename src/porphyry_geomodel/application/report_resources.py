"""Use case: illustrative resource report from the graded block model (AC10).

The statement is the classified material inside an illustrative pit shell above the marginal NSR
cut-off. The NSR of a block uses its own copper and gold recovery: from its sequential copper
ratios where the plan provides them (spec 004 AC72), otherwise from the recovery of its
weathering zone. The report adds the grade-tonnage curve on that NSR basis (AC76) and the
statement by class and elevation band, with what places each class where it is (AC69).

The shell is solved without constraints and inside the project's GIS constraints (permit,
protection forest, river buffer, neighbouring permit; spec 005 AC85, ADR-0027); the statement is
reported inside the constrained shell.
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import (
    ClassProfile,
    DepthBandRow,
    MetallurgyRow,
    NsrCurve,
    PitSummary,
    ResourceParams,
    ResourceResult,
)
from porphyry_geomodel.application.estimation_ports import (
    BlockGradeStore,
    ClosureSolver,
    ResourceWriter,
)
from porphyry_geomodel.application.pit_constraints import (
    CellTotals,
    PitConstraintSource,
    PitGridGeometry,
    ShellAnalysis,
    analyse_shells,
)
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS, ESTIMATION_DOMAINS, WASTE
from porphyry_geomodel.domain.extrapolation import depth_band
from porphyry_geomodel.domain.metallurgy import (
    copper_class,
    flotation_recovery,
    interpolate_ratios,
)
from porphyry_geomodel.domain.parent_blocks import ParentGrid
from porphyry_geomodel.domain.pit import (
    GRAMS_PER_OZ,
    MET_DOMAIN,
    block_value,
    cu_equivalent_from_recovery,
    nsr_from_recovery,
    precedence_arcs,
    recoveries_by_domain,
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
        constraints: PitConstraintSource | None = None,
    ) -> None:
        """Wire the block model store, the parameters, a writer and the pit solver.

        ``constraints`` are the surface constraints of the shell (spec 005 AC85); without them
        the statement is reported inside the shell of ADR-0010 alone.
        """
        self._store = store
        self._params = params or ResourceParams()
        self._writer = writer
        self._solver = solver
        self._constraints = constraints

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
        st = self._statement(blocks, tonnes_all, estimated, klass, class_names)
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
            statement=tuple(st.rows),
            pit=st.pit,
            metallurgy=st.metallurgy,
            nsr_curve=st.curve,
            depth_bands=st.bands,
            class_profiles=st.profiles,
            below_data_limit_m=p.max_below_data_m,
            shells=st.shells,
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
    ) -> "_Statement":
        """RPEEE statement: classified blocks inside the pit shell above the NSR cut-off."""
        if self._solver is None:
            return _Statement([], None)
        p = self._params
        econ = p.pit
        d = blocks.definition
        cu = blocks.extra["cu_ok"]
        au = blocks.extra["au_ok"]
        dom_idx = np.nan_to_num(blocks.extra["est_domain"], nan=ALL_DOMAINS.index(WASTE)).astype(
            np.int64
        )
        reportable = estimated & (klass >= 1)
        met, rec_cu, rec_au, metallurgy = self._metallurgy(blocks, dom_idx, reportable, tonnes)
        nsr = nsr_from_recovery(cu, au, rec_cu, rec_au, econ)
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
        shells = self._shells(blocks, grid, cell, cell_value, arcs, t, reportable, nsr)
        pit = shells.constrained.cells
        inside = pit[cell] & in_ground
        ore = inside & reportable & (nsr >= econ.cutoff_nsr)
        cueq = cu_equivalent_from_recovery(cu, au, rec_cu, rec_au, econ)
        rows = statement_rows(
            tonnes[ore], cu[ore], au[ore], nsr[ore], cueq[ore], met[ore], class_names[ore]
        )
        summary = PitSummary(
            grid.size, int(pit.sum()), float(t[inside].sum()), float(t[ore].sum()),
            float(cell_value[pit].sum()), econ.slope_deg, econ.cutoff_nsr,
        )  # fmt: skip
        candidates = inside & reportable
        curve = self._nsr_curve(tonnes[candidates], cu[candidates], au[candidates],
                                cueq[candidates], nsr[candidates])  # fmt: skip
        z = d.centroids()[:, 2]
        below = blocks.extra.get("below_data_m", np.full(d.n_blocks, np.nan))
        hole = blocks.extra.get("hole_dist_m", np.full(d.n_blocks, np.nan))
        nearest = blocks.extra.get("nearest_m", np.full(d.n_blocks, np.nan))
        ke = blocks.extra.get("cu_ke", np.full(d.n_blocks, np.nan))
        bands = _depth_bands(
            depth_band(z[ore], p.depth_band_m), class_names[ore], tonnes[ore], cu[ore], au[ore],
            nsr[ore], below[ore],
        )  # fmt: skip
        stock = dom_idx[ore] == ALL_DOMAINS.index("POR_HYP")
        profiles = _profiles(class_names[ore], tonnes[ore], cu[ore], stock, z[ore], below[ore],
                             hole[ore], nearest[ore], ke[ore])  # fmt: skip
        return _Statement(rows, summary, metallurgy, curve, bands, profiles, shells)

    def _shells(
        self,
        blocks: BlockModel,
        grid: ParentGrid,
        cell: NDArray[np.int64],
        cell_value: Array,
        arcs: tuple[NDArray[np.int64], NDArray[np.int64]],
        tonnes: Array,
        reportable: NDArray[np.bool_],
        nsr: Array,
    ) -> ShellAnalysis:
        """The shell without constraints, with each constraint alone and with all (AC85)."""
        assert self._solver is not None
        d, n = blocks.definition, grid.n_parents
        ore = reportable & (nsr >= self._params.pit.cutoff_nsr) & blocks.in_ground
        cu = np.nan_to_num(blocks.extra["cu_ok"])
        au = np.nan_to_num(blocks.extra["au_ok"])
        ore_t = np.where(ore, tonnes, 0.0)

        def per_cell(weights: Array) -> Array:
            return np.bincount(cell, weights=weights, minlength=n)

        totals = CellTotals(
            per_cell(tonnes), per_cell(ore_t), per_cell(ore_t * cu / 100.0),
            per_cell(ore_t * au / GRAMS_PER_OZ), cell_value,
        )  # fmt: skip
        geometry = PitGridGeometry(
            (d.x0, d.y0, d.z0), grid.size, grid.shape,
            per_cell(blocks.in_ground.astype(float)) > 0,
        )  # fmt: skip
        found = self._constraints.constraints(geometry.plan) if self._constraints else ()
        return analyse_shells(self._solver, cell_value, arcs, totals, geometry, found)

    def _metallurgy(
        self,
        blocks: BlockModel,
        dom_idx: NDArray[np.int64],
        reportable: NDArray[np.bool_],
        tonnes: Array,
    ) -> tuple[NDArray[np.str_], Array, Array, tuple[MetallurgyRow, ...]]:
        """Metallurgical class and recovery per block, and where each domain's come from."""
        econ = self._params.pit
        by_zone = np.array([MET_DOMAIN.get(n, "waste") for n in ALL_DOMAINS], dtype="<U32")
        met = by_zone[dom_idx]
        rec_cu, rec_au = recoveries_by_domain(met, econ)
        plan = self._params.sequential
        if plan is None:
            return met, rec_cu, rec_au, ()
        names = np.array(ALL_DOMAINS)[dom_idx]
        centroids = blocks.definition.centroids()
        rows: list[MetallurgyRow] = []
        domains = np.array(plan.samples.domain)
        ratios_all = np.column_stack([plan.samples.f_as, plan.samples.f_cn])
        for name in ESTIMATION_DOMAINS:
            sel = reportable & (names == name)
            if not sel.any():
                continue
            zone = MET_DOMAIN.get(name, "waste")
            own = domains == name
            n_own = int(own.sum())
            if zone == "leached":
                source = "not processed: leached cap, copper depleted"
                rows.append(_met_row(name, source, n_own, sel, 0, tonnes, None, rec_cu, rec_au))
                continue
            stray = zone == "hypogene" and 0 < n_own < plan.min_domain_samples
            if n_own and not stray:
                ratios, interpolated = interpolate_ratios(
                    plan.samples.xyz[own], ratios_all[own], centroids[sel], plan.radius_m,
                    plan.max_samples, plan.min_samples,
                )  # fmt: skip
                source = (
                    f"interpolated (inverse distance, {plan.min_samples} to "
                    f"{plan.max_samples} samples within {plan.radius_m:g} m); domain mean "
                    "beyond"
                )
                n_interp = int(interpolated.sum())
            elif zone == "hypogene":
                ratios = np.zeros((int(sel.sum()), 2))
                source = "no sequential Cu (hypogene not assayed): assumed primary sulphide"
                if stray:
                    source = (
                        f"too few sequential Cu samples ({n_own}, fewer than "
                        f"{plan.min_domain_samples}; logged hypogene at the base of the blanket) "
                        "to characterise the domain: assumed primary sulphide"
                    )
                n_interp = 0
            else:
                source = f"no sequential Cu samples: {zone} recovery"
                rows.append(_met_row(name, source, 0, sel, 0, tonnes, None, rec_cu, rec_au))
                continue
            f_as, f_cn = ratios[:, 0], ratios[:, 1]
            rec_cu[sel], rec_au[sel] = flotation_recovery(f_as, f_cn, plan.recovery)
            met[sel] = copper_class(f_as, f_cn, plan.recovery)
            rows.append(
                _met_row(name, source, n_own, sel, n_interp, tonnes, ratios, rec_cu, rec_au)
            )
        return met, rec_cu, rec_au, tuple(rows)

    def _nsr_curve(self, tonnes: Array, cu: Array, au: Array, cueq: Array, nsr: Array) -> NsrCurve:
        p = self._params
        cutoff = p.pit.cutoff_nsr
        steps = np.arange(0.0, p.nsr_curve_max_usd_t + 1e-9, p.nsr_curve_step_usd_t)
        cutoffs = np.unique(np.append(steps, cutoff))
        out = {k: np.full(len(cutoffs), np.nan) for k in ("t", "cu", "au", "cueq", "nsr")}
        for i, c in enumerate(cutoffs):
            sel = nsr >= c
            w = tonnes[sel]
            out["t"][i] = float(w.sum())
            if w.sum() <= 0:
                continue
            out["cu"][i] = float(np.average(cu[sel], weights=w))
            out["au"][i] = float(np.average(au[sel], weights=w))
            out["nsr"][i] = float(np.average(nsr[sel], weights=w))
            ok = np.isfinite(cueq[sel])
            if ok.any():
                out["cueq"][i] = float(np.average(cueq[sel][ok], weights=w[ok]))
        return NsrCurve(
            cutoffs, out["t"], out["cu"], out["au"], out["cueq"], out["nsr"], float(cutoff)
        )


@dataclass(frozen=True)
class _Statement:
    rows: list[StatementRow]
    pit: PitSummary | None
    metallurgy: tuple[MetallurgyRow, ...] = ()
    curve: NsrCurve | None = None
    bands: tuple[DepthBandRow, ...] = ()
    profiles: tuple[ClassProfile, ...] = ()
    shells: ShellAnalysis | None = None


def _met_row(
    name: str,
    source: str,
    n_samples: int,
    sel: NDArray[np.bool_],
    n_interpolated: int,
    tonnes: Array,
    ratios: Array | None,
    rec_cu: Array,
    rec_au: Array,
) -> MetallurgyRow:
    w = tonnes[sel]
    f_as = float(np.average(ratios[:, 0], weights=w)) if ratios is not None else float("nan")
    f_cn = float(np.average(ratios[:, 1], weights=w)) if ratios is not None else float("nan")
    return MetallurgyRow(
        name, source, n_samples, int(sel.sum()), n_interpolated, f_as, f_cn,
        float(np.average(rec_cu[sel], weights=w)), float(np.average(rec_au[sel], weights=w)),
    )  # fmt: skip


def _wavg(values: Array, weights: Array) -> float:
    ok = np.isfinite(values)
    if not ok.any() or weights[ok].sum() <= 0:
        return float("nan")
    return float(np.average(values[ok], weights=weights[ok]))


def _depth_bands(
    band: NDArray[np.str_],
    klass: NDArray[np.str_],
    tonnes: Array,
    cu: Array,
    au: Array,
    nsr: Array,
    below: Array,
) -> tuple[DepthBandRow, ...]:
    rows = []
    for b in sorted(set(band.tolist()), key=lambda s: -float(s.split()[1].split("-")[0])):
        for c in ("Measured", "Indicated", "Inferred"):
            sel = (band == b) & (klass == c)
            if not sel.any():
                continue
            w = tonnes[sel]
            rows.append(
                DepthBandRow(
                    b,
                    c,
                    float(w.sum()),
                    _wavg(cu[sel], w),
                    _wavg(au[sel], w),
                    _wavg(nsr[sel], w),
                    _wavg(below[sel], w),
                )
            )
    return tuple(rows)


def _profiles(
    klass: NDArray[np.str_],
    tonnes: Array,
    cu: Array,
    stock: NDArray[np.bool_],
    z: Array,
    below: Array,
    hole: Array,
    nearest: Array,
    efficiency: Array,
) -> tuple[ClassProfile, ...]:
    out = []
    for c in ("Measured", "Indicated", "Inferred"):
        sel = klass == c
        if not sel.any():
            continue
        w = tonnes[sel]
        out.append(
            ClassProfile(
                c,
                float(w.sum()),
                _wavg(cu[sel], w),
                float(w[stock[sel]].sum() / w.sum()),
                _wavg(z[sel], w),
                _wavg(below[sel], w),
                _wavg(hole[sel], w),
                _wavg(nearest[sel], w),
                _wavg(efficiency[sel], w),
            )
        )
    return tuple(out)
