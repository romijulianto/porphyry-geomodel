"""Use case: estimate Cu and Au block grades domain by domain (ordinary kriging, NN, IDW)."""

from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import (
    ELEMENTS,
    EdaResult,
    EstimationRequest,
    EstimationResult,
    FittedVariogram,
    ResourceParams,
    SearchParams,
    SearchRule,
)
from porphyry_geomodel.application.estimation_ports import GradeEstimator
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS, WASTE, block_domain_index
from porphyry_geomodel.domain.resource import classify_blocks

Array = NDArray[np.float64]
METHODS = ("ok", "nn", "idw")


def _nan(n: int) -> Array:
    return np.full(n, np.nan)


@dataclass(frozen=True)
class EstimationOutcome:
    """The block model with the grade attributes attached, and the raw estimation arrays."""

    blocks: BlockModel
    result: EstimationResult


class EstimateGrades:
    """Estimate every in-ground block of an estimation domain that has samples in range."""

    def __init__(
        self,
        estimators: dict[str, GradeEstimator],
        rule: SearchRule | None = None,
        resource: ResourceParams | None = None,
        low_confidence_holes: frozenset[str] = frozenset(),
    ) -> None:
        """``estimators`` holds the ``ok``, ``nn`` and ``idw`` adapters.

        ``low_confidence_holes`` are holes whose orientation is the plan, not a survey (curation
        flags them); blocks near them are capped in classification.
        """
        missing = set(METHODS) - set(estimators)
        if missing:
            raise ValueError(f"missing estimators: {sorted(missing)}")
        self._estimators = estimators
        self._rule = rule or SearchRule()
        self._resource = resource or ResourceParams()
        self._low_confidence = low_confidence_holes

    def execute(
        self,
        blocks: BlockModel,
        eda: EdaResult,
        fits: dict[tuple[str, str], FittedVariogram],
    ) -> EstimationOutcome:
        """Estimate the blocks and return the model with ``extra`` grade columns."""
        d = blocks.definition
        n = d.n_blocks
        centroids = d.centroids()
        domain_index = block_domain_index(blocks.lithology, blocks.weathering)
        estimates = {m: {e: _nan(n) for e in ELEMENTS} for m in METHODS}
        variance = {e: _nan(n) for e in ELEMENTS}
        slope = {e: _nan(n) for e in ELEMENTS}
        support = {"n_samples": _nan(n), "n_holes": _nan(n), "hole_distance": _nan(n)}
        searches: dict[tuple[str, str], SearchParams] = {}
        negatives: dict[tuple[str, str], int] = {}
        for name, ds in eda.samples.items():
            if name == WASTE:
                continue
            blocks_here = np.flatnonzero(domain_index == ALL_DOMAINS.index(name))
            for element in ELEMENTS:
                fit = fits[(name, element)]
                search = self._rule.params(fit.model)
                searches[(name, element)] = search
                request = EstimationRequest(
                    domain=name,
                    element=element,
                    sample_xyz=ds.xyz,
                    sample_values=ds.values[element],
                    sample_holes=ds.hole_index,
                    centroids=centroids[blocks_here],
                    block_size=(d.dx, d.dy, d.dz),
                    search=search,
                    model=fit.model,
                    discretisation=self._rule.discretisation,
                    idw_power=self._rule.idw_power,
                )
                ok = self._estimators["ok"].estimate(request)
                got = ~np.isnan(ok.estimate)
                idx = blocks_here[got]
                estimates["ok"][element][idx] = ok.estimate[got]
                variance[element][idx] = ok.variance[got]
                slope[element][idx] = ok.slope[got]
                negatives[(name, element)] = ok.n_negative
                if element == "cu":
                    support["n_samples"][idx] = ok.n_samples[got]
                    support["n_holes"][idx] = ok.n_holes[got]
                    support["hole_distance"][idx] = ok.hole_distance[got]
                sub = replace(request, centroids=centroids[idx])
                for method in ("nn", "idw"):
                    out = self._estimators[method].estimate(sub)
                    estimates[method][element][idx] = out.estimate
        estimated = ~np.isnan(estimates["ok"]["cu"])
        rules = self._resource.rules
        klass = classify_blocks(
            np.nan_to_num(support["n_holes"]).astype(np.int64),
            support["hole_distance"],
            slope["cu"],
            estimated,
            rules,
            self._near_low_confidence(centroids, eda, rules.low_confidence_radius_m),
        )
        density = self._resource.density.of_blocks(blocks.lithology, blocks.weathering)
        result = EstimationResult(
            domain_index=domain_index,
            estimates=estimates,
            variance=variance,
            slope=slope,
            n_samples=support["n_samples"],
            n_holes=support["n_holes"],
            hole_distance=support["hole_distance"],
            class_code=klass,
            density=density,
            models=fits,
            searches=searches,
            n_negative=negatives,
        )
        extra = {
            "cu_ok": estimates["ok"]["cu"],
            "au_ok": estimates["ok"]["au"],
            "cu_kvar": variance["cu"],
            "au_kvar": variance["au"],
            "cu_slope": slope["cu"],
            "au_slope": slope["au"],
            "n_samples": support["n_samples"],
            "n_holes": support["n_holes"],
            "hole_dist_m": support["hole_distance"],
            "class_code": klass,
            "est_domain": np.where(domain_index >= 0, domain_index.astype(float), np.nan),
        }
        return EstimationOutcome(replace(blocks, extra={**blocks.extra, **extra}), result)

    def _near_low_confidence(
        self, centroids: Array, eda: EdaResult, radius_m: float
    ) -> NDArray[np.bool_]:
        """Blocks with a composite of a low-confidence hole within ``radius_m``."""
        flagged = np.zeros(len(centroids), dtype=bool)
        if not self._low_confidence:
            return flagged
        points = [
            ds.xyz[[ds.hole_ids[i] in self._low_confidence for i in ds.hole_index]]
            for ds in eda.samples.values()
        ]
        stacked = np.vstack([p for p in points if len(p)]) if any(len(p) for p in points) else None
        if stacked is None:
            return flagged
        for start in range(0, len(centroids), 20000):  # chunked: blocks x composites distances
            chunk = centroids[start : start + 20000]
            d2 = ((chunk[:, None, :] - stacked[None, :, :]) ** 2).sum(axis=2)
            flagged[start : start + 20000] = d2.min(axis=1) <= radius_m**2
        return flagged
