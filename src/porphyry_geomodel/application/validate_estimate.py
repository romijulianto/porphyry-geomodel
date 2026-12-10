"""Use case: validate the estimate (AC9): mean check, swath profiles and error against the truth."""

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import (
    ELEMENTS,
    EdaResult,
    EstimationResult,
    MeanCheck,
    TruthComparison,
    ValidationParams,
    ValidationResult,
)
from porphyry_geomodel.application.estimation_ports import TruthSource, ValidationWriter
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.estimate_validation import (
    ErrorMetrics,
    SwathProfile,
    error_metrics,
    relative_difference,
    swath_profile,
)
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS, MAIN_DOMAINS

Array = NDArray[np.float64]
AXES = ("x", "y", "z")
ALL = "ALL"


class ValidateEstimate:
    """Compare the estimate with the NN declustered mean (ADR-0007) and with the true field."""

    def __init__(
        self,
        truth: TruthSource | None,
        params: ValidationParams | None = None,
        writer: ValidationWriter | None = None,
    ) -> None:
        """The truth source is optional (real data have none)."""
        self._truth = truth
        self._params = params or ValidationParams()
        self._writer = writer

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
            for dom in (ALL, *[d for d in ALL_DOMAINS if d in eda.samples]):
                mask = (
                    sel if dom == ALL else sel & (estimation.domain_index == ALL_DOMAINS.index(dom))
                )
                for e in ELEMENTS:
                    metrics: dict[str, ErrorMetrics] = {
                        m: error_metrics(estimation.estimates[m][e][mask], full[e][mask])
                        for m in ("ok", "nn", "idw")
                    }
                    truth_cmp.append(TruthComparison(dom, e, metrics))
                    if dom == ALL:
                        comparisons[e] = metrics["ok"].rmse < metrics["nn"].rmse
        checks = tuple(self._mean_checks(eda, estimation, full))
        swaths = self._swaths(centroids, eda, estimation, full)
        result = ValidationResult(checks, tuple(truth_cmp), swaths, offset, comparisons, full)
        if self._writer is not None:
            self._writer.write(result, eda, blocks, estimation)
        return result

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

    def _swaths(
        self, centroids: Array, eda: EdaResult, est: EstimationResult, truth: dict[str, Array]
    ) -> dict[tuple[str, str, str], SwathProfile]:
        w = self._params.swath_width_m
        out: dict[tuple[str, str, str], SwathProfile] = {}
        sel_all = est.estimated("cu")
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
                    edges = np.arange(np.floor(lo / w) * w, hi + w, w)
                    series = {
                        "ok": (centroids[mask, axis_i], est.estimates["ok"][e][mask]),
                        "nn": (centroids[mask, axis_i], est.estimates["nn"][e][mask]),
                        "composites": (comp_xyz[:, axis_i], comp_val),
                    }
                    if e in truth:
                        series["truth"] = (centroids[mask, axis_i], truth[e][mask])
                    out[(dom, e, axis)] = swath_profile(series, edges)
        return out
