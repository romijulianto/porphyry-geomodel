"""Use case: estimation domains, per-domain top-cut, declustering and exploratory statistics.

Composites are re-labelled by estimation domain. Composites shorter than ``min_length_fraction``
of the nominal length (slivers left between two contacts) are excluded from estimation; the rest
enter every statistic with their length as a weight (a 2 m residual counts half a 4 m composite).
The top-cut of each domain and element is chosen from its log-probability plot, decile analysis
and cutting curve (``domain.top_cut``, AC25), not from a fixed percentile.
"""

from collections.abc import Callable
from dataclasses import replace

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import (
    ELEMENTS,
    DomainEda,
    DomainSamples,
    EdaParams,
    EdaResult,
)
from porphyry_geomodel.application.estimation_ports import CompositeLoader, EdaWriter
from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.declustering import DeclusterResult, decluster
from porphyry_geomodel.domain.estimation_domains import (
    ESTIMATION_DOMAINS,
    HALO_PROX,
    WASTE,
    composite_estimation_domain,
)
from porphyry_geomodel.domain.statistics import summarise, weighted_correlation
from porphyry_geomodel.domain.top_cut import TopCutChoice, select_top_cut

Array = NDArray[np.float64]

_RAW = {"cu": "cu_pct", "au": "au_ppm"}


class AnalyseDomains:
    """Group composites into estimation domains, choose the top-cuts, decluster, summarise."""

    def __init__(
        self,
        loader: CompositeLoader,
        params: EdaParams | None = None,
        writer: EdaWriter | None = None,
    ) -> None:
        """Wire the composite source, the parameters and an optional writer."""
        self._loader = loader
        self._params = params or EdaParams()
        self._writer = writer

    def execute(
        self, proximal: Callable[[NDArray[np.float64]], NDArray[np.bool_]] | None = None
    ) -> EdaResult:
        """Return the samples and statistics of every estimation domain with composites.

        ``proximal`` tells which positions lie in the proximal halo (``DefineProximalHalo``):
        their halo composites form ``HALO_PROX`` (spec 004 AC70).
        """
        p = self._params
        composites = [
            replace(c, domain=composite_estimation_domain(c.domain))
            for c in self._loader.load()
            if c.cu_pct is not None and c.au_ppm is not None
        ]
        if proximal is not None:
            halo = [i for i, c in enumerate(composites) if c.domain == "HALO_HYP"]
            if halo:
                xyz = np.array([[composites[i].x, composites[i].y, composites[i].z] for i in halo])
                for i, near in zip(halo, proximal(xyz), strict=True):
                    if near:
                        composites[i] = replace(composites[i], domain=HALO_PROX)
        min_length = p.min_length_fraction * p.composite_length_m
        samples: dict[str, DomainSamples] = {}
        domains: dict[str, DomainEda] = {}
        for name in ESTIMATION_DOMAINS:
            members = [c for c in composites if c.domain == name]
            kept = [c for c in members if c.length >= min_length - 1e-9]
            if not kept:
                continue
            samples[name], domains[name] = _analyse(name, kept, len(members) - len(kept), p)
        result = EdaResult(
            domains,
            samples,
            sum(1 for c in composites if c.domain == WASTE),
            p.top_cut,
            p.composite_length_m,
            min_length,
        )
        if self._writer is not None:
            self._writer.write(result)
        return result


def _analyse(
    name: str, members: list[Composite], n_short: int, p: EdaParams
) -> tuple[DomainSamples, DomainEda]:
    hole_ids = tuple(sorted({c.hole_id for c in members}))
    lookup = {h: i for i, h in enumerate(hole_ids)}
    xyz = np.array([[c.x, c.y, c.z] for c in members])
    lengths = np.array([c.length for c in members])
    raw = {e: np.array([getattr(c, _RAW[e]) for c in members], dtype=float) for e in ELEMENTS}
    choices: dict[str, TopCutChoice] = {
        e: select_top_cut(raw[e], lengths, p.top_cut) for e in ELEMENTS
    }
    values = {e: _capped(raw[e], choices[e].cap) for e in ELEMENTS}
    clusters: dict[str, DeclusterResult] = {
        e: decluster(xyz, values[e], p.decluster_sizes, p.decluster_z_factor, p.decluster_offsets)
        for e in ELEMENTS
    }
    weights = {e: _length_weighted(clusters[e].weights, lengths) for e in ELEMENTS}
    samples = DomainSamples(
        name,
        xyz,
        np.array([lookup[c.hole_id] for c in members], dtype=np.int64),
        hole_ids,
        values,
        raw,
        weights,
        lengths,
        np.array([0.5 * (c.from_m + c.to_m) for c in members]),
    )
    eda = DomainEda(
        domain=name,
        n=len(members),
        n_holes=len(hole_ids),
        cap={e: choices[e].cap for e in ELEMENTS},
        raw={e: summarise(raw[e], lengths) for e in ELEMENTS},
        capped={e: summarise(values[e], lengths) for e in ELEMENTS},
        declustered={e: summarise(values[e], weights[e]) for e in ELEMENTS},
        decluster={
            e: replace(clusters[e], declustered_mean=_mean(values[e], weights[e])) for e in ELEMENTS
        },
        correlation=weighted_correlation(values["cu"], values["au"], weights["cu"]),
        top_cut=choices,
        n_short_excluded=n_short,
        lengths=summarise(lengths),
    )
    return samples, eda


def _capped(values: Array, cap: float | None) -> Array:
    return values if cap is None else np.minimum(values, cap)


def _length_weighted(weights: Array, lengths: Array) -> Array:
    w: Array = weights * lengths
    total = float(w.sum())
    return w * (len(w) / total) if total > 0 else w


def _mean(values: np.ndarray, weights: np.ndarray) -> float:
    ok = ~np.isnan(values)
    return float(np.average(values[ok], weights=weights[ok])) if ok.any() else float("nan")
