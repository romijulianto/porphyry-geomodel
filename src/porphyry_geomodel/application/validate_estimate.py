"""Use case: validate the estimate (AC9): mean check, swath profiles and error against the truth."""

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import (
    ELEMENTS,
    CrossValidation,
    EdaResult,
    EstimationRequest,
    EstimationResult,
    MeanCheck,
    TruthComparison,
    ValidationParams,
    ValidationResult,
)
from porphyry_geomodel.application.estimation_ports import (
    GradeEstimator,
    TruthSource,
    ValidationWriter,
)
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.estimate_validation import (
    ErrorMetrics,
    SwathProfile,
    error_metrics,
    relative_difference,
    swath_profile,
)
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS, MAIN_DOMAINS, WASTE
from porphyry_geomodel.domain.parent_blocks import ParentGrid
from porphyry_geomodel.domain.resource import CLASS_NAMES, INDICATED, INFERRED

Array = NDArray[np.float64]
AXES = ("x", "y", "z")
ALL = "ALL"
POINT = (0.1, 0.1, 0.1)  # point support for cross-validation


class ValidateEstimate:
    """Compare the estimate with the NN declustered mean (ADR-0007) and with the true field."""

    def __init__(
        self,
        truth: TruthSource | None,
        params: ValidationParams | None = None,
        writer: ValidationWriter | None = None,
        estimator: GradeEstimator | None = None,
    ) -> None:
        """Wire the optional truth (real data have none), the writer and the LOHO estimator.

        ``estimator`` (ordinary kriging) runs the leave-one-hole-out cross-validation.
        """
        self._truth = truth
        self._params = params or ValidationParams()
        self._writer = writer
        self._estimator = estimator

    def execute(
        self, blocks: BlockModel, eda: EdaResult, estimation: EstimationResult
    ) -> ValidationResult:
        """Run the checks; write the figures when a writer is wired."""
        centroids = blocks.definition.centroids()
        truth_cmp: list[TruthComparison] = []
        offset = 0.0
        comparisons: dict[str, bool] = {}
        full: dict[str, Array] = {}
        if self._truth is not None:
            sel = estimation.estimated("cu")
            tcu, tau, offset = self._truth.at(centroids[sel])
            full = {"cu": np.full(len(centroids), np.nan), "au": np.full(len(centroids), np.nan)}
            full["cu"][sel], full["au"][sel] = tcu, tau
            group = self._groups(blocks, estimation)
            for dom in (ALL, *[d for d in ALL_DOMAINS if d in eda.samples]):
                mask = (
                    sel if dom == ALL else sel & (estimation.domain_index == ALL_DOMAINS.index(dom))
                )
                for e in ELEMENTS:
                    truth_mean, first = _group_means(group[mask], full[e][mask])
                    metrics: dict[str, ErrorMetrics] = {
                        m: error_metrics(estimation.estimates[m][e][mask][first], truth_mean)
                        for m in ("ok", "nn", "idw")
                    }
                    truth_cmp.append(TruthComparison(dom, e, metrics, truth_mean=_mean(truth_mean)))
                    if dom == ALL:
                        comparisons[e] = metrics["ok"].rmse < metrics["nn"].rmse
            truth_cmp += self._by_class(sel, group, full, estimation, eda)
        checks = tuple(self._mean_checks(eda, estimation, full))
        swaths = self._swaths(centroids, eda, estimation, full)
        cross = tuple(self._cross_validate(eda, estimation))
        result = ValidationResult(
            checks, tuple(truth_cmp), swaths, offset, comparisons, full, cross
        )
        if self._writer is not None:
            self._writer.write(result, eda, blocks, estimation)
        return result

    @staticmethod
    def _by_class(
        sel: NDArray[np.bool_],
        group: NDArray[np.int64],
        truth: dict[str, Array],
        est: EstimationResult,
        eda: EdaResult,
    ) -> list[TruthComparison]:
        """OK against the truth per class, over all domains and in the stock (spec 004 AC69)."""
        out = []
        klass = np.nan_to_num(est.class_code, nan=-1.0)
        scopes = [ALL] + (["POR_HYP"] if "POR_HYP" in eda.samples else [])
        for dom in scopes:
            base = sel if dom == ALL else sel & (est.domain_index == ALL_DOMAINS.index(dom))
            for code in (INDICATED, INFERRED):
                mask = base & (klass == code)
                if not mask.any():
                    continue
                for e in ELEMENTS:
                    truth_mean, first = _group_means(group[mask], truth[e][mask])
                    metrics = {
                        m: error_metrics(est.estimates[m][e][mask][first], truth_mean)
                        for m in ("ok", "nn", "idw")
                    }
                    out.append(
                        TruthComparison(
                            dom, e, metrics, resource_class=CLASS_NAMES[code],
                            truth_mean=_mean(truth_mean),
                        )
                    )  # fmt: skip
        return out

    def _mean_checks(
        self, eda: EdaResult, est: EstimationResult, truth: dict[str, Array]
    ) -> list[MeanCheck]:
        out: list[MeanCheck] = []
        informed = est.class_code >= 1
        for name, dom in eda.domains.items():
            here = est.domain_index == ALL_DOMAINS.index(name)
            for e in ELEMENTS:
                ok = est.estimates["ok"][e]
                nn = est.estimates["nn"][e]
                sel = here & ~np.isnan(ok)
                if not sel.any():
                    continue
                inf = sel & informed
                dec = dom.decluster[e]
                ref = dec.declustered_mean
                ok_mean = float(ok[sel].mean())
                nn_mean = float(nn[sel].mean())
                inf_ok = float(ok[inf].mean()) if inf.any() else float("nan")
                inf_nn = float(nn[inf].mean()) if inf.any() else float("nan")
                inf_diff = relative_difference(inf_ok, ref)
                vs_nn = relative_difference(ok_mean, nn_mean)
                best = dec.sizes.index(dec.cell_size_m)
                out.append(
                    MeanCheck(
                        domain=name,
                        element=e,
                        n_blocks=int(sel.sum()),
                        ok_mean=ok_mean,
                        nn_mean=nn_mean,
                        declustered_mean=ref,
                        naive_mean=dom.decluster[e].naive_mean,
                        relative_difference=relative_difference(ok_mean, ref),
                        passed=bool(abs(vs_nn) <= self._params.mean_tolerance),
                        n_informed=int(inf.sum()),
                        informed_ok_mean=inf_ok,
                        informed_nn_mean=inf_nn,
                        informed_truth_mean=(
                            float(np.nanmean(truth[e][inf]))
                            if e in truth and inf.any()
                            else float("nan")
                        ),
                        informed_relative_difference=inf_diff,
                        ok_vs_nn=vs_nn,
                        informed_ok_vs_nn=relative_difference(inf_ok, inf_nn),
                        gated=name in MAIN_DOMAINS,
                        cell_size_m=dec.cell_size_m,
                        interior_minimum=0 < best < len(dec.sizes) - 1,
                        truth_mean=float(np.nanmean(truth[e][sel])) if e in truth else float("nan"),
                    )
                )
        return out

    @staticmethod
    def _groups(blocks: BlockModel, est: EstimationResult) -> NDArray[np.int64]:
        """One key per (parent cell, domain): the volume that shares one estimate."""
        d = blocks.definition
        size = est.plan.parent_size if est.plan is not None else (d.dx, d.dy, d.dz)
        parent = ParentGrid.of_size(d, size).parent_index()
        return parent * (len(ALL_DOMAINS) + 1) + est.domain_index.astype(np.int64) + 1

    def _cross_validate(self, eda: EdaResult, est: EstimationResult) -> list[CrossValidation]:
        """Re-estimate the composites of each hole from the other holes (point kriging)."""
        if self._estimator is None:
            return []
        out = []
        for name, ds in eda.samples.items():
            if name == WASTE:
                continue
            for e in ELEMENTS:
                if (name, e) not in est.models or (name, e) not in est.searches:
                    continue
                fit = est.models[(name, e)]
                xyz = fit.frame.unfold(ds.xyz) if fit.frame is not None else ds.xyz
                values = ds.values[e]
                estimate = np.full(ds.n, np.nan)
                for hole in np.unique(ds.hole_index):
                    own = ds.hole_index == hole
                    request = EstimationRequest(
                        name, e, xyz[~own], values[~own], ds.hole_index[~own], xyz[own],
                        POINT, est.searches[(name, e)], fit.model, (1, 1, 1),
                    )  # fmt: skip
                    estimate[own] = self._estimator.estimate(request).estimate
                out.append(
                    CrossValidation(
                        name, e, error_metrics(estimate, values), _slope(estimate, values)
                    )
                )
        return out

    def _swaths(
        self, centroids: Array, eda: EdaResult, est: EstimationResult, truth: dict[str, Array]
    ) -> dict[tuple[str, str, str], SwathProfile]:
        w = self._params.swath_width_m
        out: dict[tuple[str, str, str], SwathProfile] = {}
        sel_all = est.estimated("cu") & (np.nan_to_num(est.class_code) >= 1)  # informed only
        for dom in (ALL, *[d for d in MAIN_DOMAINS if d in eda.samples]):
            mask = sel_all if dom == ALL else sel_all & (est.domain_index == ALL_DOMAINS.index(dom))
            if not mask.any():
                continue
            names = list(eda.samples) if dom == ALL else [dom]
            comp_xyz = np.vstack([eda.samples[n].xyz for n in names])
            for e in ELEMENTS:
                comp_val = np.concatenate([eda.samples[n].values[e] for n in names])
                for axis_i, axis in enumerate(AXES):
                    lo = float(centroids[mask, axis_i].min())
                    hi = float(centroids[mask, axis_i].max())
                    start = np.floor(lo / w) * w
                    # the last edge lies beyond ``hi``: a block on a slice boundary is counted
                    edges = start + w * np.arange(int(np.floor((hi - start) / w)) + 2)
                    series = {
                        "ok": (centroids[mask, axis_i], est.estimates["ok"][e][mask]),
                        "nn": (centroids[mask, axis_i], est.estimates["nn"][e][mask]),
                        "composites": (comp_xyz[:, axis_i], comp_val),
                    }
                    if e in truth:
                        series["truth"] = (centroids[mask, axis_i], truth[e][mask])
                    out[(dom, e, axis)] = swath_profile(series, edges)
        return out


def _group_means(keys: NDArray[np.int64], values: Array) -> tuple[Array, NDArray[np.int64]]:
    """Mean of ``values`` per key and the position of each key's first element."""
    if keys.size == 0:
        return np.zeros(0), np.zeros(0, dtype=np.int64)
    uniq, first, inverse = np.unique(keys, return_index=True, return_inverse=True)
    ok = np.isfinite(values)
    total = np.bincount(inverse[ok], weights=values[ok], minlength=len(uniq))
    count = np.bincount(inverse[ok], minlength=len(uniq))
    return np.where(count > 0, total / np.maximum(count, 1), np.nan), first.astype(np.int64)


def _mean(values: Array) -> float:
    return float(np.nanmean(values)) if np.isfinite(values).any() else float("nan")


def _slope(estimate: Array, truth: Array) -> float:
    """Regression slope of ``truth`` on ``estimate`` (``nan`` without spread)."""
    ok = np.isfinite(estimate) & np.isfinite(truth)
    if ok.sum() < 3 or np.var(estimate[ok]) == 0:
        return float("nan")
    return float(np.cov(estimate[ok], truth[ok])[0, 1] / np.var(estimate[ok], ddof=1))
