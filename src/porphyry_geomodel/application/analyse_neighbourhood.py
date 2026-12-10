"""Use case: kriging neighbourhood analysis (KNA) choosing the parent block and the search.

Sequential sweeps (ADR-0009), each pooled over the main domains:

1. Parent block size, on well-informed test positions: the candidates whose mean slope of
   regression reaches ``min_slope`` compete on mean kriging efficiency; the smallest within
   ``efficiency_tolerance`` of the best wins.
2. Largest neighbourhood (``max_samples``) for that parent block: the smallest within
   ``slope_tolerance`` of the best mean slope.
3. Smallest neighbourhood (``min_samples``) on test positions anywhere in the domain: the
   largest that still estimates ``min_coverage`` of the blocks the most permissive one does.
   Only candidates above ``max_per_hole`` are tried, so two holes inform every block.
4. Discretisation of the parent block: the fewest points whose block variance is within
   ``variance_tolerance`` of the finest candidate, for every domain model.

The parent sweep is repeated on typical positions (median distance to the data) and reported
beside the decision, which stays on the well-informed positions: there the parent size is
limited by the data spacing, not by the extrapolation (spec 004 AC74).
"""

from dataclasses import replace

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import (
    EdaResult,
    EstimationRequest,
    FittedVariogram,
    KnaParams,
    KnaResult,
    KnaRow,
    NeighbourhoodMetrics,
    NeighbourhoodPlan,
    SearchRule,
)
from porphyry_geomodel.application.estimation_ports import KnaWriter, NeighbourhoodProbe
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS, block_domain_index
from porphyry_geomodel.domain.kriging import block_variance, discretisation_offsets
from porphyry_geomodel.domain.parent_blocks import ParentGrid

Array = NDArray[np.float64]
Size = tuple[float, float, float]


class AnalyseNeighbourhood:
    """Choose parent block, neighbourhood and discretisation from kriging metrics."""

    def __init__(
        self,
        probe: NeighbourhoodProbe,
        rule: SearchRule | None = None,
        params: KnaParams | None = None,
        writer: KnaWriter | None = None,
    ) -> None:
        """Wire the kriging probe, the base search rule, the candidates and a writer."""
        self._probe = probe
        self._rule = rule or SearchRule()
        self._p = params or KnaParams()
        self._writer = writer

    def execute(
        self, blocks: BlockModel, eda: EdaResult, fits: dict[tuple[str, str], FittedVariogram]
    ) -> KnaResult:
        """Run the four sweeps and return every candidate with the plan chosen."""
        p, rule = self._p, self._rule
        d = blocks.definition
        domain_index = block_domain_index(blocks.lithology, blocks.weathering)
        domains = [n for n in p.domains if n in eda.samples and (n, p.element) in fits]
        rng = np.random.default_rng(p.seed)
        informed: dict[str, NDArray[np.int64]] = {}
        anywhere: dict[str, NDArray[np.int64]] = {}
        typical: dict[str, NDArray[np.int64]] = {}
        typical_m: list[float] = []
        centroids = d.centroids()
        for name in domains:
            subs = np.flatnonzero(domain_index == ALL_DOMAINS.index(name))
            if subs.size == 0:
                continue
            pool = rng.choice(subs, min(subs.size, 20 * p.n_test), replace=False)
            dist = _nearest(centroids[pool], eda.samples[name].xyz)
            near = pool[dist <= p.informed_m]
            informed[name] = rng.choice(near, min(near.size, p.n_test), replace=False)
            anywhere[name] = pool[: p.n_test]
            median = float(np.median(dist))
            order = np.argsort(np.abs(dist - median), kind="stable")[: p.n_test]
            typical[name] = pool[order]
            typical_m += [median, float(dist[order].min()), float(dist[order].max())]
        reasons: list[str] = []
        minima = tuple(m for m in p.min_samples if m > rule.max_per_hole)
        skipped = [m for m in p.min_samples if m <= rule.max_per_hole]
        if skipped:
            reasons.append(
                f"min samples {', '.join(map(str, skipped))} skipped: not above max_per_hole "
                f"{rule.max_per_hole}, so one hole could inform a block alone"
            )
        if not minima:
            minima = (rule.min_samples,)
        n_inf = sum(len(v) for v in informed.values())
        n_any = sum(len(v) for v in anywhere.values())
        n_typ = sum(len(v) for v in typical.values())
        medians = typical_m[0::3]
        labels = (
            (
                "parent size",
                f"{n_inf} well-informed positions (sub-blocks within {p.informed_m:g} m "
                "of a composite)",
            ),
            (
                "parent size (typical)",
                f"{n_typ} typical positions (median distance to the nearest composite, "
                f"{_span(medians)} m by domain)",
            ),
            ("max samples", f"{n_inf} well-informed positions (within {p.informed_m:g} m)"),
            ("min samples", f"{n_any} positions anywhere in the domain"),
        )
        grids: dict[Size, ParentGrid] = {}
        for size in p.parent_sizes:
            try:
                grids[size] = ParentGrid.of_size(d, size)
            except ValueError:
                reasons.append(
                    f"parent {_fmt(size)} m skipped: not a multiple of the "
                    f"{_fmt((d.dx, d.dy, d.dz))} m sub-block"
                )
        if not grids:
            grids[(d.dx, d.dy, d.dz)] = ParentGrid.of_size(d, (d.dx, d.dy, d.dz))
        rows: list[KnaRow] = []

        def run(
            stage: str, size: Size, max_s: int, min_s: int, tests: dict[str, NDArray[np.int64]]
        ) -> KnaRow:
            metrics = []
            grid = grids[size]
            parent = grid.parent_index()
            parent_centroids = grid.centroids()
            for name, positions in tests.items():
                fit = fits[(name, p.element)]
                ds = eda.samples[name]
                cen = parent_centroids[np.unique(parent[positions])]
                xyz = ds.xyz
                if fit.frame is not None:
                    xyz, cen = fit.frame.unfold(xyz), fit.frame.unfold(cen)
                search = replace(rule.params(fit.model), max_samples=max_s, min_samples=min_s)
                metrics.append(
                    self._probe.evaluate(
                        EstimationRequest(
                            name,
                            p.element,
                            xyz,
                            ds.values[p.element],
                            ds.hole_index,
                            cen,
                            size,
                            search,
                            fit.model,
                            rule.discretisation,
                        )
                    )
                )
            row = _pooled(stage, size, rule.discretisation, min_s, max_s, metrics)
            rows.append(row)
            return row

        # 1. parent block size
        stage1 = [
            run("parent size", s, rule.max_samples, rule.min_samples, informed) for s in grids
        ]
        eligible = [r for r in stage1 if r.slope_mean >= p.min_slope] or stage1
        best = max(r.efficiency_mean for r in eligible)
        size_row = min(
            (r for r in eligible if r.efficiency_mean >= best - p.efficiency_tolerance),
            key=lambda r: float(np.prod(r.parent_size)),
        )
        size = size_row.parent_size
        reasons.append(
            f"parent {_fmt(size)} m: kriging efficiency {size_row.efficiency_mean:.3f} within "
            f"{p.efficiency_tolerance} of the best {best:.3f} (slope {size_row.slope_mean:.3f}); "
            "the smallest such candidate"
        )
        # 1b. the same sweep at typical positions, reported beside the decision
        stage1b = [
            run("parent size (typical)", s, rule.max_samples, rule.min_samples, typical)
            for s in grids
        ]
        if stage1b:
            pick = [r for r in stage1b if r.slope_mean >= p.min_slope] or stage1b
            top = max(r.efficiency_mean for r in pick)
            alt = min(
                (r for r in pick if r.efficiency_mean >= top - p.efficiency_tolerance),
                key=lambda r: float(np.prod(r.parent_size)),
            )
            here = next(r for r in stage1b if r.parent_size == size)
            reasons.append(
                f"at typical positions (median distance {_span(medians)} m) the parent "
                f"{_fmt(size)} m has efficiency {here.efficiency_mean:.3f} and slope "
                f"{here.slope_mean:.3f}; the same rule there would choose {_fmt(alt.parent_size)} m"
            )
        # 2. largest neighbourhood
        stage2 = [run("max samples", size, m, rule.min_samples, informed) for m in p.max_samples]
        best = max(r.slope_mean for r in stage2)
        max_row = min(
            (r for r in stage2 if r.slope_mean >= best - p.slope_tolerance),
            key=lambda r: r.max_samples,
        )
        reasons.append(
            f"max samples {max_row.max_samples}: slope {max_row.slope_mean:.3f} within "
            f"{p.slope_tolerance} of the best {best:.3f}; the fewest samples that do"
        )
        # 3. smallest neighbourhood
        stage3 = [run("min samples", size, max_row.max_samples, m, anywhere) for m in minima]
        most = max(r.n_estimated for r in stage3)
        covering = [r for r in stage3 if r.n_estimated >= p.min_coverage * most]
        min_row = max(covering, key=lambda r: r.min_samples)
        reasons.append(
            f"min samples {min_row.min_samples}: estimates {min_row.n_estimated} of the "
            f"{most} test blocks the most permissive minimum estimates "
            f"(>= {100 * p.min_coverage:.0f} %)"
        )
        # 4. discretisation
        disc_rows = self._discretisation(size, [fits[(n, p.element)] for n in informed])
        disc_row = min(
            (r for r in disc_rows if abs(r.block_variance_change) <= p.variance_tolerance),
            key=lambda r: int(np.prod(r.discretisation)),
        )
        reasons.append(
            f"discretisation {'x'.join(map(str, disc_row.discretisation))}: block variance "
            f"within {100 * p.variance_tolerance:.0f} % of the finest candidate in every domain"
        )
        chosen = {id(size_row), id(max_row), id(min_row), id(disc_row)}
        rows = [replace(r, chosen=id(r) in chosen) for r in [*rows, *disc_rows]]
        plan = NeighbourhoodPlan(
            size, disc_row.discretisation, min_row.min_samples, max_row.max_samples
        )
        result = KnaResult(tuple(rows), plan, tuple(reasons), p, labels)
        if self._writer is not None:
            self._writer.write(result)
        return result

    def _discretisation(self, size: Size, fits: list[FittedVariogram]) -> list[KnaRow]:
        p = self._p
        finest = max(p.discretisations, key=lambda n: int(np.prod(n)))
        reference = [block_variance(f.model, discretisation_offsets(size, finest)) for f in fits]
        out = []
        nan = float("nan")
        for disc in p.discretisations:
            change = max(
                (
                    abs(block_variance(f.model, discretisation_offsets(size, disc)) / ref - 1.0)
                    for f, ref in zip(fits, reference, strict=True)
                    if ref > 0
                ),
                default=0.0,
            )
            out.append(
                KnaRow("discretisation", size, disc, 0, 0, 0, 0, nan, nan, nan, nan, nan, change)
            )
        return out


def _pooled(
    stage: str,
    size: Size,
    disc: tuple[int, int, int],
    min_s: int,
    max_s: int,
    metrics: list[NeighbourhoodMetrics],
) -> KnaRow:
    def cat(name: str) -> Array:
        return np.concatenate([getattr(m, name) for m in metrics]) if metrics else np.zeros(0)

    slope = cat("slope")
    ok = np.isfinite(slope)

    def mean(values: Array) -> float:
        return float(np.mean(values[ok])) if ok.any() else float("nan")

    return KnaRow(
        stage, size, disc, min_s, max_s, int(slope.size), int(ok.sum()), mean(slope),
        float(np.median(slope[ok])) if ok.any() else float("nan"), mean(cat("efficiency")),
        mean(cat("mean_weight")), mean(cat("negative_weight")),
    )  # fmt: skip


def _nearest(points: Array, samples: Array, chunk: int = 1000) -> Array:
    """Distance from each point to the nearest sample (brute force in chunks)."""
    out = np.full(len(points), np.inf)
    if len(samples) == 0:
        return out
    s2 = (samples**2).sum(axis=1)
    for start in range(0, len(points), chunk):
        block = points[start : start + chunk]
        d2 = (block**2).sum(axis=1)[:, None] + s2[None, :] - 2.0 * block @ samples.T
        out[start : start + chunk] = np.sqrt(np.maximum(d2.min(axis=1), 0.0))
    return out


def _span(values: list[float]) -> str:
    """``a`` or ``a-b`` (rounded metres) for a list of distances."""
    if not values:
        return "n/a"
    lo, hi = round(min(values)), round(max(values))
    return f"{lo}" if lo == hi else f"{lo}-{hi}"


def _fmt(size: tuple[float, ...]) -> str:
    return " x ".join(f"{v:g}" for v in size)
